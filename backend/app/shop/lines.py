"""주문 줄 하나를 바꾸고 되돌린다. 바꿀 때마다 번호(version)를 1 올리고 바꾸기 전 값을 남긴다."""

from collections.abc import Iterable  # 차례로 꺼낼 수 있는 것
from datetime import date  # 날짜
from typing import Literal  # 정해 둔 값만 받게 하는 타입
from uuid import UUID  # 겹치지 않는 무작위 번호

from fastapi import APIRouter  # 주소 묶음
from fastapi.encoders import jsonable_encoder  # 날짜 같은 값을 JSON에 넣을 수 있게 바꾼다
from pydantic import BaseModel  # 요청 내용의 모양
from sqlalchemy.orm import Session  # DB 작업 단위

from app import clock  # 지금 시각
from app.auth.session import LoginUser, Me  # 로그인한 사람
from app.clock import seoul_today  # 한국 날짜로 오늘
from app.db import DB  # 요청마다 빌리는 DB 작업 단위
from app.errors import AppError  # 업무 오류
from app.idempotency import RunOnce  # 한 번만 처리하기
from app.models import OrderLineEvent, Product, PurchaseOrder, PurchaseOrderLine, Suggestion  # 표
from app.shop.facts import received_by_line  # 온 수량
from app.shop.fields import OrderQty, Price, check_due, invalid  # 칸의 조건
from app.shop.holds import end_holds, start_holds  # 보류
from app.shop.learn import forget_order, remember_again  # 배운 값 돌리기와 되살리기
from app.shop.order_views import alive_events, changed_elsewhere, order_view  # 발주서 보여 주기
from app.shop.set_rules import check_same_unit, unit_moved  # 단위를 바꾼 뒤의 옛 주문 막기
from app.shop.suggestions import close_open, reopen  # 제안의 상태
from app.tenant import get_owned, scoped  # 우리 사업장 것만 찾기

router = APIRouter(prefix="/api/order-lines")  # 모두 /api/order-lines로 시작한다

KEPT = ("status", "qty", "unit_price", "due_on", "due_state", "due_answered_on")  # 되돌릴 칸
UNDOABLE = ("cancel", "close", "supplier_out")  # "실행 취소"를 할 수 있는 변경


class Version(BaseModel):
    """화면에서 본 번호. 다르면 다른 기기에서 먼저 바꾼 것이다."""

    version: int


class LineChange(Version):
    """고칠 칸만 보낸다."""

    qty: OrderQty | None = None  # 주문 수량
    unit_price: Price | None = None  # 단가
    due_on: date | None = None  # "아직이요"의 새 예정일
    due_state: Literal["estimated", "confirmed", "unknown"] | None = None  # "언제 올지 몰라요"


class SupplierOut(Version):
    """거래처에 물건이 없대요."""

    until_on: date | None = None  # 다시 들어오는 날. 모르면 7일 뒤에 묻는다


def add_event(
    db: Session,
    me: LoginUser,
    line: PurchaseOrderLine,
    action: str,
    before: dict,
    batch_id: UUID | None = None,
    reverses: int | None = None,
) -> None:
    """바뀐 이력을 하나 더한다."""
    db.add(
        OrderLineEvent(
            workspace_id=me.workspace_id,
            line_id=line.id,
            version=line.version,
            action=action,
            before=before,
            batch_id=batch_id,
            reverses_version=reverses,
            created_by=me.user_id,
        )
    )


def add_lines(db: Session, me: LoginUser, action: str, lines: list[PurchaseOrderLine]) -> None:
    """새 줄을 넣고 첫 이력을 적는다."""
    for line in lines:
        line.version = 1
    db.add_all(lines)
    db.flush()  # 줄 번호를 받는다
    for line in lines:
        add_event(db, me, line, action, {})  # 처음이라 바꾸기 전 값이 없다


def change_line(
    db: Session,
    me: LoginUser,
    line: PurchaseOrderLine,
    action: str,
    batch_id: UUID | None = None,
    reverses: int | None = None,
    **values,
) -> None:
    """줄을 바꾸는 유일한 길. 도착도 이 함수를 쓴다."""
    # 바꾸기 전 값. 되돌릴 칸 말고도 이번에 바꾸는 칸(옮긴 줄의 발주서 번호)을 함께 남긴다
    before = jsonable_encoder({name: getattr(line, name) for name in {*KEPT, *values}})
    for name, value in values.items():
        setattr(line, name, value)
    line.version += 1  # 되돌릴 때도 1 커진다
    add_event(db, me, line, action, before, batch_id, reverses)
    db.flush()  # 주문 전 줄은 상품마다 하나라서, 다음 줄을 넣기 전에 먼저 보낸다


def last_change(
    db: Session, line: PurchaseOrderLine, action: str | None = None
) -> OrderLineEvent | None:
    """아직 되돌리지 않은 마지막 변경. action을 주면 그 종류에서만 찾는다."""
    events = alive_events(db, line.workspace_id, [line.id])
    return next((e for e in events if action in (None, e.action)), None)


def restore_line(
    db: Session, me: LoginUser, line: PurchaseOrderLine, event: OrderLineEvent, **keep
) -> None:
    """그 변경 전의 값으로 돌린다. 이력은 지우지 않고 되돌렸다는 이력을 더한다.

    keep은 되돌리지 않고 이 값으로 둘 칸이다.
    """
    values = {
        name: date.fromisoformat(value)
        if value and name in ("due_on", "due_answered_on")
        else value
        for name, value in event.before.items()
    }  # 글자로 남긴 날짜를 다시 날짜로
    change_line(db, me, line, "undo", event.batch_id, event.version, **(values | keep))


def make_room(db: Session, me: LoginUser, lines: Iterable[PurchaseOrderLine]) -> None:
    """줄을 주문 전으로 돌리기 전에, 그만 팔거나 이미 승인한 상품이 있는지 본다."""
    ids = {line.product_id for line in lines}  # 되살릴 상품들
    stopped = scoped(me.workspace_id, Product).where(
        Product.id.in_(ids), Product.status == "stopped"
    )
    if db.scalar(stopped.limit(1)):  # 안 팔 상품이 보낼 글에 다시 들어가지 않게 한다
        message = "이제 안 파는 상품이 있어요. 상품 화면에서 다시 팔기를 누른 뒤 되돌려 주세요"
        raise AppError(409, "PRODUCT_STOPPED", message)
    others = db.scalars(
        scoped(me.workspace_id, PurchaseOrderLine).where(
            PurchaseOrderLine.status == "approved", PurchaseOrderLine.product_id.in_(ids)
        )
    ).all()
    if others:
        raise already_approved(others)
    close_open(db, me.workspace_id, ids, "replaced")  # 승인이 되살아나니 새 제안은 닫는다
    end_holds(db, me.workspace_id, ids, ["later", "skip_once"])  # 승인할 때처럼 미룬 것도 끝낸다


def already_approved(lines: Iterable[PurchaseOrderLine]) -> AppError:
    """주문 전 발주서는 상품마다 하나만 둔다."""
    details = [{"product_id": line.product_id, "order_id": line.order_id} for line in lines]
    return AppError(409, "ALREADY_APPROVED", "이미 만들어 둔 발주서가 있어요", details)


def below_received(received: int, what: str = "그보다 줄일", unit: str | None = None) -> AppError:
    """이미 받은 것보다 적게 줄일 수 없다. what은 하려던 일이다(취소할, 되돌릴)."""
    message = f"이미 {received:,}{'세트' if unit == 'set' else '개'}를 받아서 {what} 수 없어요"
    return AppError(409, "BELOW_RECEIVED", message, {"received": received})


def cancel_line(db: Session, me: LoginUser, line: PurchaseOrderLine) -> None:
    """줄을 취소한다. 주문 전이었으면 제안은 다시 대기가 된다."""
    not_ordered = line.status == "approved"
    change_line(db, me, line, "cancel", status="cancelled")
    if not_ordered and line.suggestion_id:
        reopen(db, db.get_one(Suggestion, line.suggestion_id))


def edit_line(
    db: Session, me: LoginUser, order: PurchaseOrder, line: PurchaseOrderLine, action: str, **values
) -> None:
    """수량, 단가, 예정일을 고친다. 고친 단가는 다음 제안부터 쓴다."""
    old = [(line.product_id, line.created_at)]  # 이 줄을 적은 때
    if any(values.get(name) not in (None, getattr(line, name)) for name in ("qty", "unit_price")):
        check_same_unit(db, me.workspace_id, old, "이 주문의 수량과 가격을 고칠")
    if "qty" in values:  # 날짜만 고칠 때는 받은 수량과 견줄 일이 없다
        received = received_by_line(db, me.workspace_id, [line.id])[line.id].total  # 불량 포함
        if values["qty"] < received:
            raise below_received(received, unit=line.stock_unit)
        if received and values["qty"] == received:  # 남은 것이 없으면 다 받은 것이다
            values["status"] = "received"
    product = get_owned(me.workspace_id, db, Product, line.product_id)
    if not unit_moved(db, me.workspace_id, old):  # 옛 단위의 가격은 기억하지 않는다
        remember(product, order.supplier_id, values.get("unit_price"))
    change_line(db, me, line, action, **values)


def remember(
    product: Product, supplier_id: int | None, unit_price: int | None, box_size: int | None = None
) -> None:
    """단가와 박스를 기억한다. 이번만 다른 곳에서 산 값은 기억하지 않는다."""
    if product.supplier_id not in (None, supplier_id):
        return
    if unit_price is not None:  # 안 보냈으면 알던 값을 그대로 둔다
        product.unit_price = unit_price
    if box_size is not None:
        product.box_size = box_size


def find_line(
    db: Session, me: LoginUser, line_id: int, version: int, alive: bool = True
) -> tuple[PurchaseOrderLine, PurchaseOrder]:
    """줄과 발주서를 찾고, 화면에서 본 것과 같은지 확인한다."""
    line = get_owned(me.workspace_id, db, PurchaseOrderLine, line_id)
    order = get_owned(me.workspace_id, db, PurchaseOrder, line.order_id)
    if line.version != version:
        raise changed_elsewhere(db, me.workspace_id, order)
    if alive and line.status not in ("approved", "ordered"):  # 도착, 마감, 취소
        raise AppError(409, "LINE_DONE", "이미 끝난 주문이라 바꿀 수 없어요")
    return line, order


@router.patch("/{line_id}")
def change(line_id: int, body: LineChange, me: Me, db: DB, once: RunOnce) -> dict:
    """수량, 단가, 도착 예정일을 고친다."""

    def work() -> dict:
        today = seoul_today()
        line, order = find_line(db, me, line_id, body.version)
        values = body.model_dump(include={"qty", "unit_price"}, exclude_none=True)
        if body.due_on or body.due_state:  # "아직 안 왔나요?"의 답이거나 예정일을 고친 것
            if line.status != "ordered":
                raise invalid("due_on", "도착 예정일은 주문한 뒤에 적을 수 있어요")
            check_due(body.due_on, today)
            state = body.due_state or "confirmed"  # 날짜만 보냈으면 거래처에 확인한 날이다
            known = body.due_on or line.due_on  # 상태만 보냈으면 날짜는 그대로 둔다
            values["due_on"] = None if state == "unknown" else known
            values["due_state"] = state
            values["due_answered_on"] = today  # "몰라요"면 내일 다시 묻는다
        if values:
            edit_line(db, me, order, line, "edit", **values)
        return order_view(db, me.workspace_id, order)

    return once(body, work)


@router.post("/{line_id}/cancel")
def cancel(line_id: int, body: Version, me: Me, db: DB, once: RunOnce) -> dict:
    """상품 하나만 취소한다. 받은 것이 있으면 막는다."""

    def work() -> dict:
        line, order = find_line(db, me, line_id, body.version)
        received = received_by_line(db, me.workspace_id, [line.id])[line.id].total
        if received:
            raise below_received(received, "취소할", line.stock_unit)
        cancel_line(db, me, line)
        return order_view(db, me.workspace_id, order) | forget_order(db, order)

    return once(body, work)


@router.post("/{line_id}/close")
def close(line_id: int, body: Version, me: Me, db: DB, once: RunOnce) -> dict:
    """안 와요. 남은 수량만 '오는 중'에서 뺀다. 받은 것은 그대로 남는다."""

    def work() -> dict:
        line, order = find_line(db, me, line_id, body.version)
        if line.status != "ordered":
            raise invalid("line_id", "아직 주문하지 않은 상품이에요. 취소해 주세요")
        change_line(db, me, line, "close", status="closed")
        return order_view(db, me.workspace_id, order)

    return once(body, work)


@router.post("/{line_id}/supplier-out")
def supplier_out(line_id: int, body: SupplierOut, me: Me, db: DB, once: RunOnce) -> dict:
    """거래처에 물건이 없대요. 남은 수량만 빼고 그 상품을 보류한다."""

    def work() -> dict:
        line, order = find_line(db, me, line_id, body.version)
        received = received_by_line(db, me.workspace_id, [line.id])[line.id].total
        # 일부를 받았으면 취소가 아니라 마감이다. 받은 것은 그대로 남는다
        change_line(db, me, line, "supplier_out", status="closed" if received else "cancelled")
        if line.suggestion_id:
            db.get_one(Suggestion, line.suggestion_id).status = "held"
        products = [line.product_id]
        start_holds(db, me.workspace_id, products, "supplier_out", seoul_today(), body.until_on)
        return order_view(db, me.workspace_id, order) | forget_order(db, order)

    return once(body, work)


@router.post("/{line_id}/undo")
def undo(line_id: int, body: Version, me: Me, db: DB, once: RunOnce) -> dict:
    """그 줄의 마지막 취소나 마감을 되돌린다."""

    def work() -> dict:
        line, order = find_line(db, me, line_id, body.version, alive=False)
        event = last_change(db, line)
        if event and event.action == "receive":
            raise AppError(409, "USE_RECEIPT_UNDO", "도착은 도착 기록에서 되돌려 주세요")
        if event is None or event.action not in UNDOABLE:
            raise AppError(409, "CANNOT_UNDO", "되돌릴 것이 없어요")
        check_same_unit(db, me.workspace_id, [(line.product_id, line.created_at)], "되돌릴")
        # 그 사이 발주서를 보냈거나 보낸 것을 되돌렸으면, 줄만 옛 상태로 살아나 발주서와 어긋난다.
        # 보낸 발주서에 주문 전 상품이 끼면 보낼 글에 이미 주문한 것까지 들어가 두 번 주문하게 된다
        if (event.before["status"] == "ordered") != (order.ordered_on is not None):
            raise AppError(409, "CANNOT_UNDO", "그 사이 주문이 바뀌었어요. 새로 주문해 주세요")
        if event.before["status"] == "approved":
            make_room(db, me, [line])
        if event.action == "supplier_out":  # 보류도 함께 그만둔다
            end_holds(db, me.workspace_id, [line.product_id], ["supplier_out"])
        suggestion = line.suggestion_id and db.get_one(Suggestion, line.suggestion_id)
        used = scoped(me.workspace_id, PurchaseOrderLine).where(
            PurchaseOrderLine.suggestion_id == line.suggestion_id,
            PurchaseOrderLine.status != "cancelled",
            PurchaseOrderLine.id != line.id,
        )  # 취소한 사이에 같은 제안을 다시 승인한 줄
        if suggestion and db.scalar(used):
            line.suggestion_id = None  # 제안은 새 줄의 것으로 둔다
        elif suggestion and suggestion.status != "approved":
            # 취소하면서 바뀐 제안도 승인으로 돌린다. "안 와요"는 제안을 바꾸지 않아 그대로 둔다
            suggestion.status = "approved"
            suggestion.final_qty = line.qty
            suggestion.responded_at = suggestion.responded_at or clock.now()
        restore_line(db, me, line, event)
        remember_again(db, order)
        return order_view(db, me.workspace_id, order)

    return once(body, work)
