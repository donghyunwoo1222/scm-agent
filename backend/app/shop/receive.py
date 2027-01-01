"""도착 적기와 되돌리기. 01 문서 6-7절.

재고 숫자를 고치지 않고 이력만 더한다. 재고와 오는 중은 facts.py가 이력에서 구한다.
"""

from datetime import date  # 날짜
from typing import Annotated, Self  # 타입에 조건을 덧붙이는 도구, 자기 자신 타입
from uuid import UUID, uuid4  # 겹치지 않는 무작위 번호

from fastapi import APIRouter  # 주소 묶음
from pydantic import BaseModel, Field, model_validator  # 요청 내용의 모양과 조건
from sqlalchemy.orm import Session  # DB 작업 단위

from app.auth.session import LoginUser, Me  # 로그인한 사람
from app.clock import seoul_today  # 한국 날짜로 오늘
from app.db import DB  # 요청마다 빌리는 DB 작업 단위
from app.errors import AppError  # 업무 오류
from app.idempotency import RunOnce, lock_workspace  # 한 번만 처리하기, 사업장 잠그기
from app.message import receipt_letter  # 거래처에 보낼 글
from app.models import (  # 주문과 도착에 쓰는 표
    PurchaseOrder,  # 주문
    PurchaseOrderLine,  # 주문의 상품 줄
    Receipt,  # 끝낸 도착
    ReceiptDraft,  # 세는 중인 도착
    StockEvent,  # 재고 이력
    Workspace,  # 가게 이름
)
from app.shop.counts import views  # 상품을 다시 읽어 보여 주기
from app.shop.facts import live_receipts, read_shop, received_by_line, remaining_by_line
from app.shop.fields import Amount, Id, LineRef, Name, OrderQty, Rows, invalid  # 칸의 조건
from app.shop.learn import forget, forget_sales, sales_answers  # 배운 값 돌리기
from app.shop.lines import change_line, restore_line  # 줄 바꾸기와 되돌리기
from app.shop.order_views import alive_events, can_undo, full_name, order_view  # 발주서 보기
from app.shop.orders import check_seen  # 화면에서 본 줄과 같은지
from app.shop.set_rules import check_same_unit  # 단위를 바꾼 뒤의 옛 도착 막기
from app.tenant import get_owned, scoped  # 우리 사업장 것만 찾기

router = APIRouter(prefix="/api")  # 모든 주소가 /api로 시작한다


class InCount(BaseModel):
    """ "지금 센 재고 50개에 들어 있나요?"의 답."""

    in_count: bool | None = None  # 아직 답하지 않았으면 None
    count_id: Id | None = None  # 어느 센 기록을 보고 답했는지. 그 사이 다시 셌으면 또 묻는다


class ArrivedLine(LineRef, InCount):
    """주문한 상품 한 줄에서 온 수량."""

    arrived_qty: Amount  # 불량을 포함해 온 수량
    rejected_qty: Amount = 0  # 그 가운데 불량
    checked: bool = False  # 세어 본 줄인지. 다시 열 때 화면이 쓴다

    @model_validator(mode="after")
    def check_rejected(self) -> Self:
        """불량은 온 수량을 넘을 수 없다."""
        if self.rejected_qty > self.arrived_qty:
            raise ValueError("불량은 온 수량보다 많을 수 없어요")
        return self


class Extra(InCount):
    """주문하지 않았는데 온 상품."""

    product_id: Id | None = None  # 등록한 상품이면 그 번호
    name: Name | None = None  # 등록하지 않은 상품의 이름. 돌려보낼 때만 쓴다
    qty: OrderQty
    keep: bool  # True면 팔게요, False면 돌려보낼게요

    @model_validator(mode="after")
    def check_which(self) -> Self:
        """팔 것은 어느 상품인지, 돌려보낼 것은 이름이라도 알아야 한다."""
        if self.product_id is None and (self.keep or self.name is None):
            raise ValueError("어느 상품인지 골라 주세요")
        return self


class Arrival(BaseModel):
    """도착 화면에 적은 것 모두. 임시 저장과 '끝내기'가 함께 쓴다."""

    arrived_on: date | None  # 온 날. 모르면 null을 보낸다
    lines: Rows[ArrivedLine]
    extras: Annotated[list[Extra], Field(max_length=100)] = []

    @model_validator(mode="after")
    def check_extras(self) -> Self:
        """같은 상품을 두 번 적으면 막는다."""
        ids = [extra.product_id for extra in self.extras if extra.product_id]
        if len(ids) != len(set(ids)):
            raise ValueError("같은 것이 두 번 있어요")
        return self


class DraftIn(BaseModel):
    """세던 수량."""

    draft: Arrival


def order_lines(db: Session, me: LoginUser, order: PurchaseOrder) -> list[PurchaseOrderLine]:
    """발주서의 상품 줄 모두."""
    query = scoped(me.workspace_id, PurchaseOrderLine).where(PurchaseOrderLine.order_id == order.id)
    return list(db.scalars(query.order_by(PurchaseOrderLine.id)))


def open_lines(
    db: Session, me: LoginUser, order_id: int, body: Arrival
) -> tuple[PurchaseOrder, list[PurchaseOrderLine]]:
    """발주서와 오는 중인 줄. 화면을 연 뒤에 하나라도 바뀌었으면 멈춘다."""
    order = get_owned(me.workspace_id, db, PurchaseOrder, order_id)
    if body.arrived_on and body.arrived_on > seoul_today():
        raise invalid("arrived_on", "온 날은 오늘까지 적을 수 있어요")
    if body.arrived_on and order.ordered_on and body.arrived_on < order.ordered_on:
        # 그대로 두면 이미 센 재고에 들어 있던 물건으로 보고, 온 수량이 조용히 사라진다
        raise invalid("arrived_on", "온 날이 주문한 날보다 앞이에요. 다시 골라 주세요")
    every = order_lines(db, me, order)
    check_received(db, me, order, every, body.lines)
    lines = [line for line in every if line.status == "ordered"]
    check_seen(db, me, order, lines, body.lines)
    if len(body.lines) > len(lines):  # 빠진 줄은 위에서 막았으니 남는 것은 끝난 줄이다
        raise invalid("lines", "오는 중인 상품만 적을 수 있어요")
    return order, lines


def check_received(
    db: Session,
    me: LoginUser,
    order: PurchaseOrder,
    lines: list[PurchaseOrderLine],
    seen: list[ArrivedLine],
) -> None:
    """화면을 연 뒤에 다른 기기에서 도착을 적었으면, 먼저 적은 수량을 알려 준다."""
    ids = [line.id for line in lines]
    versions = {ref.id: ref.version for ref in seen}  # 화면에서 본 번호
    batches = {  # 그 뒤에 적었고 되돌리지 않은 도착
        event.batch_id
        for event in alive_events(db, me.workspace_id, ids)
        if event.action == "receive"
        and event.line_id in versions
        and event.version > versions[event.line_id]
    }
    if not batches:
        return
    total = received_by_line(db, me.workspace_id, ids)
    just = received_by_line(db, me.workspace_id, ids, batches)
    details = {
        "lines": [
            {
                "id": i,
                "received_qty": total[i].total,
                "just_received_qty": just[i].total,  # 불량도 넣은 수량
                "just_rejected_qty": just[i].rejected,
            }
            for i in ids
        ],
        "order": order_view(db, me.workspace_id, order),
    }
    message = "이미 적었어요. 먼저 적은 수량을 확인해 주세요"
    raise AppError(409, "ALREADY_RECEIVED", message, details)


def find_draft(db: Session, me: LoginUser, order_id: int) -> ReceiptDraft | None:
    """이 발주서를 세던 것. 발주서마다 하나다."""
    query = scoped(me.workspace_id, ReceiptDraft).where(ReceiptDraft.order_id == order_id)
    return db.scalar(query)


@router.get("/orders/{order_id}/receiving")
def read_receiving(order_id: int, me: Me, db: DB) -> dict:
    """도착 화면. 세던 것이 있으면 이어서 센다."""
    order = get_owned(me.workspace_id, db, PurchaseOrder, order_id)
    row = find_draft(db, me, order.id)
    draft = row and row.content
    now = {line.id: line.version for line in order_lines(db, me, order) if line.status == "ordered"}
    if draft and {line["id"]: line["version"] for line in draft["lines"]} != now:
        draft = None  # 세던 사이 주문이 바뀌었으면 낡은 것이다
    return {"order": order_view(db, me.workspace_id, order), "draft": draft}


@router.put("/orders/{order_id}/receiving")
def save_receiving(order_id: int, body: DraftIn, me: Me, db: DB) -> dict:
    """세던 수량을 임시로 저장한다. 재고는 그대로다. 몇 번을 보내도 같아 요청 번호가 필요 없다."""
    lock_workspace(db, me.workspace_id)  # '끝내기'와 겹치지 않게 한 줄로 선다
    order, _ = open_lines(db, me, order_id, body.draft)
    row = find_draft(db, me, order.id) or ReceiptDraft(
        workspace_id=me.workspace_id, order_id=order.id
    )
    row.content = body.draft.model_dump(mode="json")
    db.add(row)
    db.commit()
    return {"ok": True}


def in_stock_already(
    count: StockEvent | None, order: PurchaseOrder, arrived_on: date | None
) -> bool | None:
    """온 물건이 마지막으로 센 재고에 들어 있는지. 날짜로 알 수 없으면 None이고, 사용자에게 묻는다."""
    if count is None:  # 센 적이 없으면 들어 있을 곳이 없다
        return False
    if arrived_on is None:  # 온 날을 모르면 주문한 날로 본다
        return False if order.ordered_on > count.happened_on else None
    if arrived_on == count.happened_on:  # 같은 날이면 무엇이 먼저인지 모른다
        return None
    return arrived_on < count.happened_on


@router.post("/orders/{order_id}/receive")
def receive(order_id: int, body: Arrival, me: Me, db: DB, once: RunOnce) -> dict:
    """끝내기. 여기에서만 재고가 바뀐다."""

    def work() -> dict:
        today = seoul_today()
        order, lines = open_lines(db, me, order_id, body)
        sent = {row.id: row for row in body.lines}
        named = {extra.product_id for extra in body.extras if extra.product_id}
        products = {line.product_id for line in lines} | named
        shop = read_shop(db, me.workspace_id, today, products)  # 남의 상품이 있으면 404
        batch_id = uuid4()  # 함께 되돌릴 묶음
        # (상품, 주문 줄, 팔 수 있는 수량, 불량, 화면의 답). 주문하지 않은 상품은 줄이 없다
        rows = [
            (line.product_id, line.id, row.arrived_qty - row.rejected_qty, row.rejected_qty, row)
            for line in lines
            if (row := sent[line.id]).arrived_qty
        ]
        rows += [(e.product_id, None, e.qty, 0, e) for e in body.extras if e.keep]
        asked = []  # 센 재고에 들어 있는지 물어야 할 것
        for product_id, line_id, good, bad, answer in rows:
            count = shop[product_id].count  # 이 상품을 마지막으로 센 기록
            inside = in_stock_already(count, order, body.arrived_on)
            if inside is None and good:  # 모두 불량이면 재고가 그대로라 묻지 않는다
                if answer.in_count is None or answer.count_id != count.id:
                    asked.append(
                        {
                            "line_id": line_id,
                            "product_id": product_id,
                            "counted": count.quantity,
                            **(  # 세트 상품만 센 수량의 단위를 함께 준다
                                {"stock_unit": shop[product_id].stock_unit}
                                if shop[product_id].stock_unit
                                else {}
                            ),
                            "count_id": count.id,
                        }
                    )
                inside = answer.in_count
            db.add(
                StockEvent(
                    workspace_id=me.workspace_id,
                    product_id=product_id,
                    kind="receipt",
                    quantity=good,
                    rejected_qty=bad,
                    order_line_id=line_id,
                    in_count_event_id=count.id if inside else None,
                    happened_on=body.arrived_on or today,
                    date_known=body.arrived_on is not None,
                    batch_id=batch_id,
                    created_by=me.user_id,
                )
            )
        if asked:  # 하나라도 물을 것이 있으면 아무것도 저장하지 않는다
            message = f"지금 센 재고 {asked[0]['counted']:,}{shop[asked[0]['product_id']].unit_label}에 들어 있나요?"
            raise AppError(409, "ASK_IN_COUNT", message, asked)
        db.flush()  # 방금 온 것까지 합쳐 센다
        remaining = remaining_by_line(db, me.workspace_id, lines)  # 지금 세는 단위
        short = []  # 덜 온 상품과 수량
        for line in lines:  # 0개 온 줄도 번호를 올려, 다른 기기의 옛 화면을 알아낸다
            left = remaining[line.id]  # 주문 줄의 옛 단위로 빼지 않는다
            values = {"status": "received"}
            if left > 0:  # 나머지가 언제 오는지는 끝낸 뒤에 묻는다. 답이 없으면 내일 다시 묻는다
                short.append((line.product_id, left))
                values = {"due_on": None, "due_state": "unknown", "due_answered_on": today}
            change_line(db, me, line, "receive", batch_id, **values)

        def name(product_id: int) -> str:
            """글에 적을 이름과 옵션."""
            return full_name(shop[product_id].name, shop[product_id].product.shown_option)

        message = receipt_letter(
            shop_name=db.get_one(Workspace, me.workspace_id).name,  # 로그인한 가게 이름만 쓴다
            arrived_on=body.arrived_on,  # 받은 날을 모르면 그대로 비운다
            units={name(i): facts.unit_label for i, facts in shop.items()},  # 화면과 같은 단위로 적는다
            short=[(name(product_id), left) for product_id, left in short],
            rejected=[(name(product_id), bad) for product_id, _, _, bad, _ in rows if bad],
            returned=[
                (name(e.product_id) if e.product_id else e.name, e.qty)
                for e in body.extras
                if not e.keep
            ],
        )
        db.add(
            Receipt(
                workspace_id=me.workspace_id,
                order_id=order.id,
                batch_id=batch_id,
                message=message,
                arrival=body.model_dump(mode="json"),  # 온 날과 돌려보낼 상품은 여기에만 있다
            )
        )
        if draft := find_draft(db, me, order.id):  # 세던 것은 이제 필요 없다
            db.delete(draft)
        changed = {line.product_id for line in lines} | {row[0] for row in rows}
        return {
            "batch_id": batch_id,
            **views(db, me, today, changed),
            "order": order_view(db, me.workspace_id, order),
            "message": message,
        }

    return once(body, work)


@router.post("/receipts/{batch_id}/undo")
def undo_receipt(batch_id: UUID, me: Me, db: DB, once: RunOnce) -> dict:
    """도착을 되돌린다. 기록을 지우지 않고 정정 기록을 더한다."""

    def work() -> dict:
        today = seoul_today()
        receipt = db.scalar(scoped(me.workspace_id, Receipt).where(Receipt.batch_id == batch_id))
        if receipt is None:
            raise AppError(404, "NOT_FOUND", "찾을 수 없어요")
        order = get_owned(me.workspace_id, db, PurchaseOrder, receipt.order_id)
        lines = {line.id: line for line in order_lines(db, me, order)}
        events = alive_events(db, me.workspace_id, lines)
        mine = [event for event in events if event.batch_id == batch_id]  # 이 도착으로 바뀐 줄
        if not mine:
            raise AppError(409, "CANNOT_UNDO", "이미 되돌린 도착이에요")
        arrivals = db.scalars(
            live_receipts(me.workspace_id).where(StockEvent.batch_id == batch_id)
        ).all()
        check_same_unit(  # 옛 단위로 받은 것을 새 단위의 재고와 남은 수량에서 빼지 않는다
            db, me.workspace_id, [(row.product_id, row.created_at) for row in arrivals], "이 도착을 되돌릴"
        )
        if not can_undo(events, batch_id):
            message = "도착을 적은 뒤에 한 일이 있어요. 그것부터 되돌려 주세요"
            raise AppError(409, "UNDO_LATER_FIRST", message)
        products = {lines[event.line_id].product_id for event in mine}
        products |= {row.product_id for row in arrivals}  # 주문하지 않은 상품의 도착도 들어 있다
        before = sales_answers(db, me.workspace_id, products)  # 되돌리기 전에 어림한 판매량
        for row in arrivals:
            db.add(
                StockEvent(
                    workspace_id=me.workspace_id,
                    product_id=row.product_id,  # 되돌리는 도착과 늘 같은 상품, 같은 줄이다
                    order_line_id=row.order_line_id,
                    kind="void",
                    quantity=0,
                    reverses_id=row.id,
                    happened_on=today,
                    batch_id=batch_id,
                    created_by=me.user_id,
                )
            )
        db.flush()  # 되돌린 것을 빼고 다시 센다
        remaining = remaining_by_line(db, me.workspace_id, lines.values())  # 현재 단위로 다시 센다
        for event in mine:
            line = lines[event.line_id]
            # 도착 뒤에 고친 수량과 단가는 그대로 둔다. 그 수량만큼 이미 다 받은 줄이면 도착이다
            done = remaining[line.id] <= 0  # 다시 열 주문 줄인지 본다
            keep = {"qty": line.qty, "unit_price": line.unit_price}
            status = "received" if done else "ordered"
            restore_line(db, me, line, event, status=status, **keep)
        view = order_view(db, me.workspace_id, order)
        # 이 도착을 보고 배운 걸린 날과, 이 도착을 넣어 어림한 판매량
        learned = [
            forget(db, me.workspace_id, f"batch:{batch_id}"),
            forget_sales(db, before),
        ]
        unlearned = any(one["unlearned"] for one in learned)
        return {"order": view, **views(db, me, today, products), "unlearned": unlearned}

    return once(None, work)
