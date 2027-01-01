"""발주서 보기, 취소, "주문했어요"와 되돌리기. 01 문서 6절의 표."""

from datetime import date, timedelta  # 날짜와 날수
from typing import Literal  # 정해 둔 값만 받게 하는 타입

from fastapi import APIRouter  # 주소 묶음
from pydantic import BaseModel  # 요청 내용의 모양
from sqlalchemy import null  # DB의 빈 칸
from sqlalchemy.orm import Session  # DB 작업 단위

from app.auth.session import LoginUser, Me  # 로그인한 사람
from app.calc.delivery import arrival_date  # 도착일 계산
from app.clock import seoul_today  # 한국 날짜로 오늘
from app.db import DB  # 요청마다 빌리는 DB 작업 단위
from app.errors import AppError  # 업무 오류
from app.idempotency import RunOnce  # 한 번만 처리하기
from app.message import letter, letter_text  # 거래처에 보낼 글
from app.models import (  # 표
    OrderLineEvent,
    ProductHold,
    PurchaseOrder,
    PurchaseOrderLine,
    Supplier,
    Workspace,
)
from app.shop.facts import delivery_rule, received_by_line  # 도착 규칙, 온 수량
from app.shop.fields import (  # 칸의 조건
    DUE_LIMIT_DAYS,
    Id,
    LineRef,
    OrderQty,
    Price,
    Rows,
    check_due,
    invalid,
)
from app.shop.holds import start_holds  # 보류
from app.shop.learn import forget_order  # 배운 값 돌리기
from app.shop.lines import (  # 줄 바꾸기
    below_received,
    cancel_line,
    change_line,
    edit_line,
    last_change,
    make_room,
)
from app.shop.order_views import (  # 발주서 보기와 이력
    alive_events,
    approved_on,
    changed_elsewhere,
    order_summaries,
    order_view,
    read_lines,
)
from app.shop.suggestions import close_open  # 열린 제안에 답 적기
from app.tenant import get_owned, scoped  # 우리 사업장 것만 찾기

router = APIRouter(prefix="/api/orders")  # 모두 /api/orders로 시작한다


class SeenLines(BaseModel):
    """화면에서 본 발주서의 줄들. 보냈어요와 취소가 함께 쓴다."""

    lines: Rows[LineRef]


class ConfirmLine(LineRef):
    """도착일과 합계를 확인하며 고친 줄."""

    qty: OrderQty | None = None
    unit_price: Price | None = None


class SentLine(ConfirmLine):
    """상품마다 어떻게 됐는지. 가격을 물은 주문이면 꼭 답해야 한다."""

    answer: Literal["bought", "later", "skip"] | None = None  # 샀어요, 아직이에요, 안 샀어요


class Sent(BaseModel):
    """보냈어요. 가격을 물은 주문은 "어떻게 됐나요?"의 답이다."""

    lines: Rows[SentLine]
    ordered_on: date | None = None  # 보낸 날. 비우면 오늘이다
    due_on: date | None = None  # 거래처에 들은 도착일. 비우면 규칙으로 센다


class LetterLine(BaseModel):
    """글에 넣을 상품. 아직 저장하지 않은 수량과 가격이다."""

    id: Id
    qty: OrderQty | None = None
    unit_price: Price | None = None


class LetterLines(BaseModel):
    """주문 글에 넣을 상품들."""

    lines: Rows[LetterLine]


class Confirm(BaseModel):
    """둘 다 맞아요, 또는 아직 답을 못 받았어요."""

    due_on: date | None = None  # 비우면 채워 둔 날짜를 그대로 쓴다
    due_state: Literal["confirmed", "estimated"]
    lines: Rows[ConfirmLine]


def rule_to_keep(db: Session, me: LoginUser, supplier: Supplier) -> dict:
    """주문할 때의 거래처 이름과 날짜 규칙. 나중에 바뀌어도 "늦게 왔는지"를 알 수 있다."""
    rule = delivery_rule(db.get_one(Workspace, me.workspace_id), supplier)
    return {
        "supplier_name": supplier.name,
        "lead_days": rule and rule.lead_days,
        "count_weekends": rule and rule.counts_weekends,
        "delivers_weekend": rule and rule.delivers_weekend,
    }


def expected_due(db: Session, me: LoginUser, supplier: Supplier, ordered_on: date) -> dict:
    """규칙으로 센 도착 예정일. 걸리는 날을 모르면 날짜도 모른다."""
    rule = delivery_rule(db.get_one(Workspace, me.workspace_id), supplier)
    if rule is None:
        return {"due_on": None, "due_state": "unknown"}
    due = arrival_date(ordered_on, rule)
    if due > seoul_today() + timedelta(days=DUE_LIMIT_DAYS):  # 계산이 다루지 못하는 먼 날이다
        return {"due_on": None, "due_state": "unknown"}
    return {"due_on": due, "due_state": "estimated"}


@router.get("")
def list_orders(me: Me, db: DB) -> dict:
    """지난 주문. 최근 것이 먼저다."""
    return {"orders": order_summaries(db, me.workspace_id)}


@router.get("/{order_id}")
def read_order(order_id: int, me: Me, db: DB) -> dict:
    """발주서 한 장."""
    return order_view(db, me.workspace_id, get_owned(me.workspace_id, db, PurchaseOrder, order_id))


@router.get("/{order_id}/print")  # 인쇄 전용 자료를 읽는다
def print_order(order_id: int, me: Me, db: DB) -> dict:  # 사업장은 로그인 정보만 쓴다
    """승인한 주문의 가게, 날짜, 상품, 옵션, 수량만 준다. 금액은 없다."""
    order = get_owned(me.workspace_id, db, PurchaseOrder, order_id)  # 남의 주문은 먼저 막는다
    rows = [  # 취소한 줄은 발주서에 넣지 않는다
        row for row in read_lines(db, me.workspace_id, [order.id])[order.id]
        if row.line.status != "cancelled"  # 일부 취소도 똑같이 뺀다
    ]
    if order.approved_at is None or not rows:  # 직접 적었거나 모두 취소한 주문은 만들지 않는다
        raise AppError(409, "PRINT_NOT_ALLOWED", "승인한 주문만 발주서로 만들 수 있어요")  # 화면에도 이유를 알린다
    return {  # 인쇄에 허용한 값만 골라서 준다
        "shop_name": db.get_one(Workspace, me.workspace_id).name,  # 로그인한 가게
        "date": order.ordered_on or approved_on(order),  # 주문 전에는 승인일을 쓴다 [임시]
        "lines": [  # 이름과 옵션은 기존 글의 표시 이름을 쓴다
            {"name": row.name, "option": row.product.shown_option, "qty": row.line.qty}
            | ({"stock_unit": row.line.stock_unit} if row.line.stock_unit else {})  # 세트로 주문한 줄만 단위를 적는다
            for row in rows
        ],
    }


def lines_of(
    db: Session, me: LoginUser, order_id: int, status: str
) -> tuple[PurchaseOrder, list[PurchaseOrderLine]]:
    """발주서와, 그 상태인 줄들. 그런 줄이 없으면 다른 곳에서 먼저 바꾼 것이다."""
    order = get_owned(me.workspace_id, db, PurchaseOrder, order_id)
    lines = db.scalars(
        scoped(me.workspace_id, PurchaseOrderLine)
        .where(PurchaseOrderLine.order_id == order.id, PurchaseOrderLine.status == status)
        .order_by(PurchaseOrderLine.id)
    ).all()
    if not lines:
        raise changed_elsewhere(db, me.workspace_id, order)
    return order, lines


def check_seen(
    db: Session, me: LoginUser, order: PurchaseOrder, lines: list[PurchaseOrderLine], seen: list
) -> None:
    """화면에서 본 줄과 지금 줄이 같은지 확인한다."""
    every = scoped(me.workspace_id, PurchaseOrderLine).where(PurchaseOrderLine.order_id == order.id)
    versions = {line.id: line.version for line in db.scalars(every)}  # 이 발주서의 지금 번호
    asked = {ref.id: ref.version for ref in seen}  # 화면에서 본 번호
    if gone := asked.keys() - versions.keys():  # 이 발주서의 줄이 아니다
        moved = scoped(me.workspace_id, OrderLineEvent).where(
            OrderLineEvent.line_id.in_(gone), OrderLineEvent.action == "move"
        )
        if db.scalar(moved.limit(1)):  # "아직이에요"로 다른 발주서에 옮긴 상품이다
            raise changed_elsewhere(db, me.workspace_id, order)
        details = [{"field": "lines", "reason": "not_found"}]
        raise AppError(404, "NOT_FOUND", "찾을 수 없어요", details)
    if any(versions[line_id] != version for line_id, version in asked.items()):
        raise changed_elsewhere(db, me.workspace_id, order)
    if not {line.id for line in lines} <= asked.keys():
        raise invalid("lines", "발주서의 상품을 모두 보내 주세요")


@router.post("/{order_id}/cancel")
def cancel(order_id: int, body: SeenLines, me: Me, db: DB, once: RunOnce) -> dict:
    """발주서를 통째로 취소한다. 주문한 뒤에는 하나도 받지 않았을 때만 된다."""

    def work() -> dict:
        order = get_owned(me.workspace_id, db, PurchaseOrder, order_id)
        lines = db.scalars(
            scoped(me.workspace_id, PurchaseOrderLine)
            .where(PurchaseOrderLine.order_id == order.id)
            .order_by(PurchaseOrderLine.id)
        ).all()
        got = received_by_line(db, me.workspace_id, [line.id for line in lines])
        received = sum(got[line.id].total for line in lines)  # 이 발주서로 받은 수량
        if received:
            raise below_received(received, "취소할")
        alive = [line for line in lines if line.status in ("approved", "ordered")]
        if not alive:  # 이미 취소했다
            raise changed_elsewhere(db, me.workspace_id, order)
        # 옛 화면에서 누른 취소로, 다른 기기에서 이미 보낸 주문이 사라지지 않게 한다
        check_seen(db, me, order, alive, body.lines)
        for line in alive:
            cancel_line(db, me, line)
        return order_view(db, me.workspace_id, order) | forget_order(db, order)

    return once(body, work)


@router.post("/{order_id}/letter")
def preview_letter(order_id: int, body: LetterLines, me: Me, db: DB) -> dict:
    """고친 수량과 가격으로 주문 글을 만들어 보여 준다. 저장하지 않는다."""
    order = get_owned(me.workspace_id, db, PurchaseOrder, order_id)
    asked = {row.id: row for row in body.lines}  # 넣을 상품
    rows = read_lines(db, me.workspace_id, [order.id])[order.id]  # 미리 볼 발주서의 줄
    made = letter(
        (
            (
                row.line.id,
                row.name,
                row.product.shown_option,
                asked[row.line.id].qty or row.line.qty,
                row.line.unit_price
                if asked[row.line.id].unit_price is None
                else asked[row.line.id].unit_price,
            )
            for row in rows  # 읽어 둔 줄로 글을 만든다
            if row.line.id in asked and row.line.status == "approved"
        ),
        db.get_one(Workspace, me.workspace_id).name,
        units={row.line.id: row.line.stock_unit for row in rows},  # 복사하는 글과 단위를 맞춘다
    )
    return {"message": letter_text(made)}


def skip_lines(db: Session, me: LoginUser, lines: list[PurchaseOrderLine], today: date) -> None:
    """안 샀어요. "이번만 빼기"와 같다. 취소만 하면 같은 제안이 바로 다시 뜬다."""
    for line in lines:
        cancel_line(db, me, line)  # 제안이 다시 대기가 된다
    ids = [line.product_id for line in lines]
    close_open(db, me.workspace_id, ids, "held")  # 그 제안에 미뤘다고 답을 적는다
    # 원래 거래처에 물건이 없어 다른 곳에 물은 상품이면, 다시 들어오는 날을 지우지 않는다
    held = db.scalars(
        scoped(me.workspace_id, ProductHold).where(
            ProductHold.product_id.in_(ids),
            ProductHold.ended_at.is_(None),
            ProductHold.until_on > today,  # 그날이 됐으면 이미 끝난 보류다
        )
    )
    left = set(ids) - {hold.product_id for hold in held}
    start_holds(db, me.workspace_id, sorted(left), "skip_once", today, None)


def new_order_for(db: Session, order: PurchaseOrder) -> PurchaseOrder:
    """아직 안 산 상품을 옮길 새 발주서. 주문한 날이 다를 것이라 따로 둔다."""
    made = PurchaseOrder(
        workspace_id=order.workspace_id,
        supplier_id=order.supplier_id,
        approved_at=order.approved_at,  # 승인은 그때 한 번 했다. 나뉜 발주서끼리의 짝 표시도 된다
        asks_price=order.asks_price,
    )
    db.add(made)
    db.flush()  # 발주서 번호를 받는다
    return made


@router.post("/{order_id}/ordered")
def ordered(order_id: int, body: Sent, me: Me, db: DB, once: RunOnce) -> dict:
    """주문했어요(보냈어요). 산 상품만 여기서부터 '오는 중'이다."""

    def work() -> dict:
        today = seoul_today()
        order, lines = lines_of(db, me, order_id, "approved")
        check_seen(db, me, order, lines, body.lines)
        sent_on = body.ordered_on or today  # 어제 보내고 오늘 눌렀으면 어제다
        if not approved_on(order) <= sent_on <= today:
            raise invalid("ordered_on", "보낸 날은 글을 만든 날부터 오늘까지 고를 수 있어요")
        check_due(body.due_on, today)
        sent = {row.id: row for row in body.lines}
        picked = {"bought": [], "later": [], "skip": []}  # 답마다 상품을 모은다
        for line in lines:
            answer = sent[line.id].answer
            if answer is None and order.asks_price:  # 옛 화면이 안 산 것까지 '오는 중'에 넣지 않게
                raise invalid("lines", "상품마다 어떻게 됐는지 골라 주세요")
            picked[answer or "bought"].append(line)

        def typed(line: PurchaseOrderLine) -> dict:
            """이 줄에서 고친 수량과 가격."""
            return sent[line.id].model_dump(include={"qty", "unit_price"}, exclude_none=True)

        if picked["skip"]:
            skip_lines(db, me, picked["skip"], today)
        # 산 것이 있을 때만 나눈다. 모두 옮기면 상품이 없는 발주서가 남는다
        apart = new_order_for(db, order) if picked["bought"] and picked["later"] else None
        for line in picked["later"]:
            if apart:
                edit_line(db, me, order, line, "move", order_id=apart.id, **typed(line))
            elif typed(line):  # 가격만 듣고 아직 안 샀다
                edit_line(db, me, order, line, "edit", **typed(line))
        if picked["bought"]:
            supplier = get_owned(me.workspace_id, db, Supplier, order.supplier_id)
            order.ordered_on = sent_on
            order.rule = rule_to_keep(db, me, supplier)
            due = expected_due(db, me, supplier, sent_on)
            if body.due_on:  # 들은 날짜가 있으면 그것을 쓴다
                due = {"due_on": body.due_on, "due_state": "confirmed", "due_answered_on": today}
            for line in picked["bought"]:
                edit_line(db, me, order, line, "order", status="ordered", **due, **typed(line))
        return order_view(db, me.workspace_id, order)

    return once(body, work)


@router.post("/{order_id}/confirm")
def confirm(order_id: int, body: Confirm, me: Me, db: DB, once: RunOnce) -> dict:
    """보낸 뒤 도착일과 합계를 한 번에 확인한다."""

    def work() -> dict:
        today = seoul_today()
        check_due(body.due_on, today)
        order, lines = lines_of(db, me, order_id, "ordered")
        check_seen(db, me, order, lines, body.lines)
        sent = {row.id: row for row in body.lines}
        for line in lines:
            values = sent[line.id].model_dump(include={"qty", "unit_price"}, exclude_none=True)
            values["due_on"] = body.due_on or line.due_on
            values["due_state"] = body.due_state
            if body.due_state == "confirmed":  # 거래처가 답한 날을 남긴다
                values["due_answered_on"] = today
            edit_line(db, me, order, line, "confirm", **values)
        return order_view(db, me.workspace_id, order)

    return once(body, work)


@router.post("/{order_id}/undo-ordered")
def undo_ordered(order_id: int, me: Me, db: DB, once: RunOnce) -> dict:
    """주문했어요를 되돌린다. '오는 중'에서도 함께 빠진다."""

    def work() -> dict:
        order, lines = lines_of(db, me, order_id, "ordered")
        if order.approved_at is None:  # 승인한 적이 없어 돌아갈 곳이 없다
            raise AppError(409, "USE_CANCEL", "직접 적은 주문은 취소해 주세요")
        every = scoped(me.workspace_id, PurchaseOrderLine).where(
            PurchaseOrderLine.order_id == order.id
        )
        rows = {line.id: line for line in db.scalars(every)}  # 이 발주서의 줄 모두
        received = sum(row.total for row in received_by_line(db, me.workspace_id, rows).values())
        if received:  # 하나라도 받았으면 주문한 것이 맞다
            raise below_received(received, "되돌릴")
        events = alive_events(db, me.workspace_id, rows)  # 줄마다 최근 것이 먼저다
        if any(event.action == "receive" for event in events):
            # "0개 왔어요"도 도착 기록이다. 남겨 두면 나중에 그것만 되돌려 주문일 없는 '오는 중'이 생긴다
            raise AppError(409, "USE_RECEIPT_UNDO", "도착 기록을 먼저 되돌려 주세요")
        last = {}  # 줄마다 마지막에 한 일
        for event in events:
            last.setdefault(event.line_id, event)
        make_room(db, me, lines)
        order.ordered_on = None  # 주문한 적이 없는 것으로 돌아간다
        order.rule = null()  # None을 넣으면 빈 칸이 아니라 "null"이라는 JSON 값이 저장된다
        empty = {"due_on": None, "due_state": None, "due_answered_on": None}
        for line in lines:  # 그 사이 고친 수량과 단가는 그대로 둔다
            sent = last_change(db, line, "order")  # "주문했어요"를 누른 이력
            change_line(db, me, line, "undo", None, sent.version, status="approved", **empty)
        for line_id, event in last.items():
            # 보낸 뒤에 빼거나 "안 와요"라고 한 상품은 다시 보낼 글에도 넣지 않는다.
            # 이력을 하나 더해, 옛 화면의 "되돌리기"로 보내지 않은 상품이 오는 중이 되는 것을 막는다
            ended = rows[line_id].status in ("cancelled", "closed")
            if ended and event.before["status"] == "ordered":
                change_line(db, me, rows[line_id], "edit", status="cancelled")
        return order_view(db, me.workspace_id, order) | forget_order(db, order)

    return once(None, work)
