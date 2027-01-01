"""답한 값이 실제와 다르면 한 번 묻고, "네"면 바꾼다. 01 문서 8-1절.

질문은 저장하지 않는다. 볼 때마다 이력에서 다시 구하고 답만 남긴다. 규칙은 calc/learn.py에 있다.
"""

from collections import defaultdict  # 없는 칸을 처음 값으로 채우는 이름표
from collections.abc import Collection  # 여러 개를 담은 것
from datetime import date, timedelta  # 날짜와 날수
from fractions import Fraction  # 소수 오차가 없는 분수
from typing import Annotated, Literal, NamedTuple, Self  # 타입 도구, 이름 붙은 묶음

from fastapi import APIRouter  # 주소 묶음
from pydantic import BaseModel, StringConstraints, model_validator  # 요청 내용의 모양과 조건
from sqlalchemy import Select, or_, select  # 찾는 문장과 조건 묶기
from sqlalchemy.orm import Session  # DB 작업 단위

from app import clock  # 지금 시각
from app.auth.session import LoginUser, Me  # 로그인한 사람
from app.calc.learn import (  # 무엇을 물을지 정하는 규칙
    SALES_AFTER_DAYS,
    Ask,
    Trip,
    is_month,
    may_ask,
    ran_out,
    sales_ask,
    span_ask,
    trip_asks,
)
from app.clock import SEOUL, seoul_today  # 한국 시간대, 한국 날짜로 오늘
from app.db import DB  # 요청마다 빌리는 DB 작업 단위
from app.errors import AppError  # 업무 오류
from app.idempotency import RunOnce  # 한 번만 처리하기
from app.models import (  # 표
    LearnedAnswer,
    MallItem,
    Product,
    PurchaseOrder,
    PurchaseOrderLine,
    StockEvent,
    Suggestion,
    Supplier,
    Workspace,
)
from app.shop.facts import SPAN_DAYS, delivery_rule, first, live_receipts, still_used
from app.shop.fields import Id  # 번호 칸의 조건
from app.shop.set_rules import read_rules, rule_on  # 세트 답과 세는 단위를 바꾼 기록
from app.shop.views import daily_text  # "하루 10개"
from app.tenant import get_owned, scoped  # 우리 사업장 것만 찾기

router = APIRouter(prefix="/api")  # 모든 주소가 /api로 시작한다

type Target = Supplier | Product  # 배운 값을 적는 줄


class Seen(NamedTuple):
    """배울 수 있는 일 하나와, 그때 물을 만한 것."""

    evidence: str  # 무엇을 보고 물었는지. 답과 함께 저장한다
    asks: tuple[Ask, ...]  # 앞에 있을수록 먼저 묻는다


class Question(NamedTuple):
    """지금 물을 것 하나."""

    ask: Ask
    evidence: str
    evidence_before: str | None  # "연속 두 번"이면 앞의 것
    target: Target  # "네"면 바꿀 거래처나 상품
    used: dict  # 지금 계산에 쓰는 값. 비어 있던 칸도 사업장 값으로 채워 둔다
    more: dict  # 문장에 필요한 나머지


class Answer(BaseModel):
    """화면에서 본 질문과 그 답."""

    kind: Literal["late", "early", "weekend", "span", "sales"]
    order_id: Id | None = None  # 주문을 보고 물었으면 그 번호
    product_id: Id | None = None  # 센 재고를 보고 물었으면 그 상품
    evidence: Annotated[str, StringConstraints(max_length=100)]
    to: Id | tuple[Id, Id]  # 화면에서 본 새 값. 날수이거나 판매량 [개수, 기간]
    yes: bool

    @model_validator(mode="after")
    def check_which(self) -> Self:
        """주문과 상품 가운데 하나만 받는다."""
        if (self.order_id is None) == (self.product_id is None):
            raise ValueError("주문이나 상품 가운데 하나만 보내 주세요")
        return self


def choose(
    db: Session, target: Target, used: dict, seen: list[Seen]
) -> tuple[Ask, str, str | None] | None:
    """가장 최근 일에서 물을 것 하나를 고른다. 거절한 횟수를 보고, 하루에 하나만 묻는다."""
    rows = db.scalars(scoped(target.workspace_id, LearnedAnswer).order_by(LearnedAnswer.id)).all()
    today = seoul_today()
    if any(r.answer != "undone" and r.created_at.astimezone(SEOUL).date() == today for r in rows):
        return None  # 오늘 이미 하나 답했다
    places = {row.evidence: n for n, row in enumerate(seen)}  # 몇 번째 일인지
    evidence, asks = seen[-1]
    for ask in asks:
        mine = [
            row
            for row in rows
            if row.kind == ask.kind and target.id in (row.supplier_id, row.product_id)
        ]
        if any(row.evidence == evidence for row in mine):  # 이 일로는 이미 답했다
            continue
        # 거절한 뒤에 값이 바뀌었거나 그 도착을 되돌렸으면 그 거절은 세지 않는다
        refused = [
            places[row.evidence]
            for row in mine
            if row.answer == "no" and row.before == used and row.evidence in places
        ]
        after = seen[max(refused, default=-1) + 1 :]  # 마지막으로 거절한 뒤의 일들
        matched = sum(ask.kind in [other.kind for other in row.asks] for row in after)
        if may_ask(matched, len(refused)):
            # 빨라진 날과 며칠치는 바로 앞의 것까지 두 번을 보고 묻는다
            twice = ask.kind in ("early", "span")
            return ask, evidence, seen[-2].evidence if twice else None
    return None


def sent_orders(db: Session, supplier: Supplier) -> dict[int, list[PurchaseOrderLine]]:
    """이 거래처에 보낸 주문마다 취소하지 않은 줄. 주문한 날 순서다."""
    found = defaultdict(list)
    for line in db.scalars(
        scoped(supplier.workspace_id, PurchaseOrderLine)
        .join(PurchaseOrder, PurchaseOrder.id == PurchaseOrderLine.order_id)
        .where(
            PurchaseOrder.supplier_id == supplier.id,
            PurchaseOrder.ordered_on.is_not(None),
            PurchaseOrderLine.status != "cancelled",
        )
        .order_by(PurchaseOrder.ordered_on, PurchaseOrder.id, PurchaseOrderLine.id)
    ):
        found[line.order_id].append(line)
    return found


def whole_trips(
    db: Session, workspace_id: int, orders: dict[int, list[PurchaseOrderLine]]
) -> dict[int, tuple[str, date]]:
    """한 번에 다 온 주문의 (도착 묶음, 온 날). 도착을 적은 순서다."""
    order_of = {line.id: line.order_id for lines in orders.values() for line in lines}
    arrived = defaultdict(list)  # 주문마다 되돌리지 않은 도착
    receipts = live_receipts(workspace_id).where(StockEvent.order_line_id.in_(order_of))
    for row in db.scalars(receipts.order_by(StockEvent.id)):
        arrived[order_of[row.order_line_id]].append(row)
    return {
        order_id: (f"batch:{rows[0].batch_id}", rows[0].happened_on)
        for order_id, rows in arrived.items()
        # 나눠 왔거나, 아직 더 올 것이 있거나, 온 날을 모르면 배우지 않는다
        if len({row.batch_id for row in rows}) == 1
        and all(line.status != "ordered" for line in orders[order_id])
        and all(row.date_known for row in rows)
    }


def order_question(db: Session, me: LoginUser, order: PurchaseOrder) -> Question | None:
    """이 주문을 보고 물을 것. 도착을 적었으면 걸린 날과 주말, 아니면 며칠치다."""
    if order.supplier_id is None or order.ordered_on is None:
        return None
    supplier = get_owned(me.workspace_id, db, Supplier, order.supplier_id)
    workspace = db.get_one(Workspace, me.workspace_id)
    orders = sent_orders(db, supplier)
    ids = [line.id for line in orders.get(order.id, ())]
    came = live_receipts(me.workspace_id).where(StockEvent.order_line_id.in_(ids)).limit(1)
    if db.scalar(came) is None:
        return span_question(db, workspace, supplier, order, orders)
    rule = delivery_rule(workspace, supplier)
    trips = whole_trips(db, me.workspace_id, orders)
    if rule is None or order.id != next(reversed(trips), None):  # 가장 최근에 온 주문만 묻는다
        return None
    dates = dict(
        db.execute(
            select(PurchaseOrder.id, PurchaseOrder.ordered_on).where(
                PurchaseOrder.workspace_id == me.workspace_id, PurchaseOrder.id.in_(trips)
            )
        ).all()
    )  # 주문한 날
    seen, before = [], None
    for order_id, (evidence, arrived_on) in trips.items():
        now = Trip(dates[order_id], arrived_on)
        seen.append(Seen(evidence, trip_asks(before, now, rule)))
        before = now
    used = {
        "lead_days": rule.lead_days,
        "count_weekends": rule.counts_weekends,
        "delivers_weekend": rule.delivers_weekend,
    }
    more = {
        "from": rule.lead_days,
        "arrived_on": before.arrived,  # "토요일에 왔네요"
        "skips_weekends": not (rule.counts_weekends or rule.delivers_weekend),  # "주말 빼고 8일"
    }
    picked = choose(db, supplier, used, seen)
    return picked and Question(*picked, supplier, used, more)


def order_spans(
    db: Session, workspace_id: int, orders: dict[int, list[PurchaseOrderLine]]
) -> dict[int, list[Fraction | None]]:
    """주문마다 상품별로 며칠치를 샀는지. 제안을 보고 한 주문만 센다."""
    suggestions = {
        row.id: row
        for row in db.scalars(
            scoped(workspace_id, Suggestion).where(
                Suggestion.id.in_({ln.suggestion_id for many in orders.values() for ln in many})
            )
        )
    }

    def span(line: PurchaseOrderLine) -> Fraction | None:
        """이 줄이 며칠치인지. 제안한 며칠치에 더 산 만큼을 더한다."""
        row = suggestions.get(line.suggestion_id)
        daily = row and Fraction(row.inputs["daily"])
        if not daily:  # 제안 없이 적었거나 안 팔리는 상품이다
            return None
        return row.inputs["span_days"] + (line.qty - row.suggested_qty) / daily

    asked = dict(  # 가격을 물은 발주서가 승인된 시각. 나뉜 발주서끼리는 이 시각이 같다
        db.execute(
            select(PurchaseOrder.id, PurchaseOrder.approved_at).where(
                PurchaseOrder.workspace_id == workspace_id,
                PurchaseOrder.id.in_(orders),
                PurchaseOrder.asks_price,
            )
        ).all()
    )
    first_of, together = {}, defaultdict(list)
    for order_id, lines in orders.items():  # 나눠 샀어도 정한 것은 한 번이라 처음 주문에 합친다
        together[first_of.setdefault(asked.get(order_id, order_id), order_id)] += lines
    return {
        order_id: [span(line) for line in lines]
        for order_id, lines in together.items()
        if any(line.suggestion_id in suggestions for line in lines)
    }


def span_question(
    db: Session,
    workspace: Workspace,
    supplier: Supplier,
    order: PurchaseOrder,
    orders: dict[int, list[PurchaseOrderLine]],
) -> Question | None:
    """연속 두 번 한 달치쯤 주문했으면 묻는다."""
    spans = order_spans(db, workspace.id, orders)
    if order.id != next(reversed(spans), None):  # 가장 최근에 보낸 주문만 묻는다
        return None
    used = {"span_days": first(supplier.span_days, workspace.span_days, SPAN_DAYS)}
    seen, before = [], None
    for order_id, now in spans.items():
        ask = span_ask(before, now, used["span_days"])
        seen.append(Seen(f"order:{order_id}", (ask,) if ask else ()))
        before = now
    picked = choose(db, supplier, used, seen)
    return picked and Question(*picked, supplier, used, {"from": used["span_days"]})


def came_between(
    rows: list[StockEvent], first_count: StockEvent, last: StockEvent
) -> dict[date, int] | None:
    """두 번 센 사이에 날마다 온 수량. 온 날을 몰라 어느 쪽인지 알 수 없으면 None."""
    total = defaultdict(int)
    start, end = ((row.happened_on, row.id) for row in (first_count, last))
    for row in rows:
        inside = row.in_count_event_id  # 이 도착이 들어 있다고 답한 센 기록
        if inside is None:
            if not start < (row.happened_on, row.id) < end:
                continue
            unsure = not row.date_known
        else:  # 앞에 센 재고에 들어 있던 것은 빼고, 그 뒤에 센 재고에 들어 있던 것은 더한다
            if not first_count.id < inside <= last.id or row.happened_on < first_count.happened_on:
                continue
            # 앞에 센 날에 왔으면 세기 전인지 뒤인지 모른다
            unsure = not row.date_known or row.happened_on == first_count.happened_on
        if unsure:
            return None
        total[row.happened_on] += row.quantity
    return total


def sales_seen(db: Session, product: Product, daily: Fraction) -> list[Seen]:
    """센 날마다, 하루 daily개로 알고 있을 때 물을 만한 것."""
    since = read_rules(db, product.workspace_id, [product.id])[product.id].since  # 50세트와 100개를 견주지 않는다
    counts = db.scalars(
        scoped(product.workspace_id, StockEvent)
        .where(StockEvent.product_id == product.id, StockEvent.kind == "count", StockEvent.id >= since)
        .order_by(StockEvent.happened_on, StockEvent.id)
    ).all()
    known = {row.id for row in counts}  # 센 기록의 번호
    # 하루에 여러 번 셌으면 마지막 것만 본다
    counts = list({row.happened_on: row for row in counts}.values())
    receipts = live_receipts(product.workspace_id).where(StockEvent.product_id == product.id)
    rows = list(db.scalars(receipts))
    # 쇼핑몰 이름을 옮기기 전에 센 재고는 옮긴 뒤의 것과 견주지 않는다. 다른 상품이 섞여 있었다
    moved = scoped(product.workspace_id, StockEvent).where(
        StockEvent.product_id == product.id, StockEvent.kind == "void"
    )
    undone = set(db.scalars(moved.with_only_columns(StockEvent.reverses_id)))
    parts = [max((i for i in undone if i < row.id and i in known), default=0) for row in counts]
    seen = []
    for n, last in enumerate(counts):
        until = last.happened_on - timedelta(days=SALES_AFTER_DAYS)
        before = (c for c in reversed(counts[:n]) if c.id > parts[n])
        old = next((c for c in before if c.happened_on <= until), None)
        used = old and last.id not in undone  # 못 쓰게 된 재고로는 묻지 않는다
        came = came_between(rows, old, last) if used else None
        ask = None
        if came is not None:  # 견줄 만큼 앞서 센 기록이 있고 온 수량도 안다
            days = (last.happened_on - old.happened_on).days
            empty = ran_out(old.quantity, old.happened_on, daily, came)
            ask = sales_ask(old.quantity, sum(came.values()), last.quantity, days, daily, empty)
        # 센 기록의 번호를 쓰면, 거절한 날에 다시 셌을 때 그 거절을 잃는다
        seen.append(Seen(f"count:{product.id}:{last.happened_on}", (ask,) if ask else ()))
    return seen


def product_question(db: Session, me: LoginUser, product: Product) -> Question | None:
    """다시 센 재고를 보고 물을 것."""
    if product.sales_answer_qty is None:
        return None
    linked = scoped(me.workspace_id, MallItem).where(MallItem.product_id == product.id)
    if db.scalar(linked.limit(1)):  # 판매 기록이 있으면 센 재고로 판매량을 짐작하지 않는다
        return None
    daily = Fraction(product.sales_answer_qty, product.sales_answer_days)
    seen = sales_seen(db, product, daily)
    if not seen:  # 한 번도 안 셌다
        return None
    used = {
        "sales_answer_qty": product.sales_answer_qty,
        "sales_answer_days": product.sales_answer_days,
    }
    picked = choose(db, product, used, seen)
    if picked is None:
        return None
    to = picked[0].to
    rule = rule_on(read_rules(db, me.workspace_id, [product.id])[product.id].now, seoul_today())  # 세트 상품의 답
    unit = "세트" if rule and rule.unit == "set" else "개"  # 재고를 세는 단위로 묻는다
    more = {
        "from": list(used.values()),
        "from_text": daily_text(daily, unit),
        "to_text": to and daily_text(Fraction(*to), unit),  # 도착을 안 적은 것 같으면 새 값이 없다
    }
    return Question(*picked, product, used, more)


def new_values(question: Question) -> dict:
    """ "네"면 바꿀 칸과 값. 세는 방법을 함께 적어, 날수만 보고 다시 짐작하지 않게 한다(N87)."""
    (kind, to), used = question.ask, question.used
    if kind == "sales":
        return {"sales_answer_qty": to[0], "sales_answer_days": to[1]}
    if kind == "span":
        return {"span_days": to}
    if kind != "weekend":
        return {"lead_days": to, "count_weekends": used["count_weekends"]}
    # 날수까지 바뀌면 실제로 기다린 달력 날수이므로 주말도 넣어 센 것이다 [임시]
    longer = {"lead_days": to, "count_weekends": True} if to != used["lead_days"] else {}
    return {"delivers_weekend": True, **longer}


def question_view(question: Question | None) -> dict:
    """화면에 줄 모양."""
    if question is None:
        return {"question": None}
    kind, to = question.ask
    return {"question": {"kind": kind, "evidence": question.evidence, "to": to, **question.more}}


@router.get("/orders/{order_id}/question")
def read_order_question(order_id: int, me: Me, db: DB) -> dict:
    """이 주문을 보내거나 받은 뒤에 물을 것. 없으면 null."""
    order = get_owned(me.workspace_id, db, PurchaseOrder, order_id)
    return question_view(order_question(db, me, order))


@router.get("/products/{product_id}/question")
def read_product_question(product_id: int, me: Me, db: DB) -> dict:
    """재고를 다시 센 뒤에 물을 것. 없으면 null."""
    product = get_owned(me.workspace_id, db, Product, product_id)
    return question_view(product_question(db, me, product))


@router.post("/questions/answer")
def answer(body: Answer, me: Me, db: DB, once: RunOnce) -> dict:
    """답을 저장한다. "네"면 거래처나 상품의 값을 바꾼다. 이미 보낸 주문은 그대로 둔다."""

    def work() -> dict:
        if body.order_id is not None:
            order = get_owned(me.workspace_id, db, PurchaseOrder, body.order_id)
            now = order_question(db, me, order)
        else:
            product = get_owned(me.workspace_id, db, Product, body.product_id)
            now = product_question(db, me, product)
        # 잠근 뒤에 다시 계산한 질문이 화면에서 본 것과 같을 때만 받는다
        if now is None or (now.ask, now.evidence) != ((body.kind, body.to), body.evidence):
            raise AppError(409, "QUESTION_CHANGED", "그 사이 값이 바뀌었어요")
        after = new_values(now)
        row = LearnedAnswer(
            workspace_id=me.workspace_id,
            kind=body.kind,
            evidence=body.evidence,
            evidence_before=now.evidence_before,
            before={name: getattr(now.target, name) for name in after} if body.yes else now.used,
            after=after,
            answer="yes" if body.yes else "no",
            created_by=me.user_id,
            created_at=clock.now(),  # "오늘 이미 답했는지"를 앱의 오늘과 견준다
        )
        setattr(row, "supplier_id" if body.order_id else "product_id", now.target.id)
        if body.yes:
            settle(db, now.target, after, body.evidence)
            for name, value in after.items():
                setattr(now.target, name, value)
        db.add(row)
        db.flush()  # 답의 번호를 받는다
        return {"id": row.id, "answer": row.answer}

    return once(body, work)


def settle(
    db: Session, target: Target, names: Collection[str], evidence: str | None = None
) -> None:
    """이 칸들을 새로 저장하면 전에 배운 답은 굳는다. 값이 같아도 더는 되돌리지 않는다.

    evidence는 새 "네"의 근거다. 같은 도착을 보고 한 답은 함께 돌아가야 해서 굳히지 않는다.
    """
    column = LearnedAnswer.supplier_id if isinstance(target, Supplier) else LearnedAnswer.product_id
    for row in db.scalars(
        scoped(target.workspace_id, LearnedAnswer).where(
            column == target.id, LearnedAnswer.answer.in_(("yes", "cancelled"))
        )
    ):
        if row.evidence != evidence and not row.after.keys().isdisjoint(names):
            row.answer = "kept" if row.answer == "yes" else "undone"  # 취소로 돌아간 답도 끝난다


def target_of(db: Session, row: LearnedAnswer) -> Target:
    """배운 값을 적은 거래처나 상품."""
    model, target_id = (Supplier, row.supplier_id) if row.supplier_id else (Product, row.product_id)
    return get_owned(row.workspace_id, db, model, target_id)


def give_back(db: Session, row: LearnedAnswer, answer: str = "undone") -> bool:
    """배운 값을 전 값으로 돌린다. 그 뒤에 값이 또 바뀌었으면 건드리지 않고 False."""
    target = target_of(db, row)
    if row.answer != "yes" or not still_used(row, target):
        return False
    for name, value in row.before.items():  # 사업장 값을 쓰던 칸은 다시 비운다
        setattr(target, name, value)
    row.answer = answer
    return True


@router.post("/questions/{answer_id}/undo")
def undo(answer_id: int, me: Me, db: DB, once: RunOnce) -> dict:
    """ "네"를 되돌린다."""

    def work() -> dict:
        if not give_back(db, get_owned(me.workspace_id, db, LearnedAnswer, answer_id)):
            raise AppError(409, "CANNOT_UNDO", "그 사이 값이 바뀌어서 되돌릴 수 없어요")
        return {"ok": True}

    return once(None, work)


def seen_in(workspace_id: int, evidence: str, answer: str) -> Select[tuple[LearnedAnswer]]:
    """이 일을 보고 한 답. 연속 두 번이면 어느 쪽이어도 찾는다. 나중에 바꾼 것이 먼저다."""
    return (
        scoped(workspace_id, LearnedAnswer)
        .where(
            or_(LearnedAnswer.evidence == evidence, LearnedAnswer.evidence_before == evidence),
            LearnedAnswer.answer == answer,
        )
        .order_by(LearnedAnswer.id.desc())  # 나중에 바꾼 것부터 돌려야 처음 값이 남는다
    )


def forget(db: Session, workspace_id: int, evidence: str) -> dict:
    """보고 배운 일이 없던 일이 되면 배운 값도 전 값으로 돌린다. 돌렸는지를 화면에 알린다."""
    rows = db.scalars(seen_in(workspace_id, evidence, "yes")).all()
    done = [give_back(db, row) for row in rows]
    return {"unlearned": any(done)}


def sales_answers(
    db: Session, workspace_id: int, product_ids: Collection[int]
) -> list[tuple[LearnedAnswer, tuple[Ask, ...]]]:
    """이 상품들의 판매량 "네"와, 지금 기록으로 다시 어림한 질문. 나중에 바꾼 것이 먼저다."""
    rows = scoped(workspace_id, LearnedAnswer).where(
        LearnedAnswer.product_id.in_(product_ids), LearnedAnswer.answer == "yes"
    )
    found = db.scalars(rows.order_by(LearnedAnswer.id.desc())).all()
    return [(row, sales_asks(db, row)) for row in found]


def sales_asks(db: Session, row: LearnedAnswer) -> tuple[Ask, ...]:
    """그때 센 날을 지금 남은 기록으로 다시 어림하면 무엇을 묻게 되는지."""
    daily = Fraction(row.before["sales_answer_qty"], row.before["sales_answer_days"])
    seen = sales_seen(db, target_of(db, row), daily)
    return next((one.asks for one in seen if one.evidence == row.evidence), ())


def forget_sales(db: Session, before: list[tuple[LearnedAnswer, tuple[Ask, ...]]]) -> dict:
    """도착을 되돌려서 어림한 값이 달라졌으면 배운 판매량을 전 값으로 돌린다.

    before는 되돌리기 전의 sales_answers다. 어림에 안 쓴 도착이면 앞뒤가 같아서 그대로 둔다.
    """
    done = []
    for row, old in before:
        now = sales_asks(db, row)
        learned = Ask("sales", (row.after["sales_answer_qty"], row.after["sales_answer_days"]))
        if now != old and learned not in now:
            done.append(give_back(db, row))
    return {"unlearned": any(done)}


def month_holds(db: Session, row: LearnedAnswer) -> bool:
    """취소하고 남은 상품만 봐도 두 주문이 모두 한 달치쯤인지."""
    spans = order_spans(db, row.workspace_id, sent_orders(db, target_of(db, row)))
    both = (spans.get(int(e.removeprefix("order:"))) for e in (row.evidence, row.evidence_before))
    return all(one is not None and is_month(one) for one in both)


def forget_order(db: Session, order: PurchaseOrder) -> dict:
    """취소하고 남은 것이 더는 한 달치가 아니면, 그 주문을 보고 배운 며칠치를 돌린다."""
    # 취소한 것이면 그 취소를 되돌릴 때 함께 되살린다
    answer = "undone" if order.ordered_on is None else "cancelled"
    rows = db.scalars(seen_in(order.workspace_id, f"order:{order.id}", "yes")).all()
    done = [give_back(db, row, answer) for row in rows if not month_holds(db, row)]
    return {"unlearned": any(done)}


def remember_again(db: Session, order: PurchaseOrder) -> None:
    """취소를 되돌렸으면 그 취소로 돌아간 답도 되살린다. 그 사이 값이 바뀌었으면 그대로 둔다."""
    for row in db.scalars(seen_in(order.workspace_id, f"order:{order.id}", "cancelled")).all():
        target = target_of(db, row)
        if not month_holds(db, row):
            continue  # 다른 주문이나 상품은 아직 취소된 채다
        if all(getattr(target, name) == value for name, value in row.before.items()):
            for name, value in row.after.items():
                setattr(target, name, value)
            row.answer = "yes"
