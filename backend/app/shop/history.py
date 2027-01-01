"""재고 내역. 통장처럼 날짜순으로 보여 준다. 판매 줄은 저장하지 않고 읽을 때 계산한다."""

from collections import defaultdict  # 없는 칸을 처음 값으로 채우는 이름표
from collections.abc import Iterable  # 차례로 꺼낼 수 있는 것
from dataclasses import replace  # 일부 칸만 바꾼 사본
from datetime import date, timedelta  # 날짜와 날수
from fractions import Fraction  # 소수 오차가 없는 분수
from math import floor  # 내림
from typing import Literal  # 정해 둔 값만 받게 하는 타입
from uuid import UUID  # 겹치지 않는 무작위 번호

from fastapi import APIRouter  # 주소 묶음
from sqlalchemy.orm import Session  # DB 작업 단위

from app.auth.session import Me  # 로그인한 사람
from app.calc.stock import expected_stock  # 예상 재고
from app.clock import seoul_today  # 한국 날짜로 오늘
from app.db import DB  # 요청마다 빌리는 DB 작업 단위
from app.models import Receipt, StockEvent  # 표
from app.shop.facts import Facts, read_shop  # 상품에 대해 읽고 계산한 것
from app.shop.fields import Id  # 칸의 조건
from app.shop.set_rules import SetHistory  # 세트 상품의 단위
from app.shop.views import item_key  # 상품을 알아보는 칸들
from app.tenant import scoped  # 우리 사업장 것만 찾는 시작점

router = APIRouter(prefix="/api")  # 모든 주소가 /api로 시작한다

KINDS = {  # 화면에서 고르는 종류마다 보여 줄 줄. 정정은 바로잡은 줄과 함께 본다
    "sale": ("sale_estimate", "sale"),
    "receipt": ("receipt", "void"),
    "return": ("return", "exchange", "return_void"),
    "count": ("count", "count_void"),
}
KINDS["all"] = tuple(kind for kinds in KINDS.values() for kind in kinds)
WORD = {"receipt": "도착", "return": "반품", "exchange": "교환"}  # 되돌린 줄을 부르는 말


def note_of(event: StockEvent, events: dict[int, StockEvent], unit: str) -> str | None:
    """줄에 덧붙일 말. unit은 그때 세던 단위다(개, 세트)."""
    if event.kind == "count":
        if not event.unshipped_qty:
            return None
        return f"선반 {event.shelf_qty:,}{unit}, 안 보낸 주문 {event.unshipped_qty:,}{unit}"
    if event.kind == "void":
        old = events[event.reverses_id]  # 되돌린 줄
        if old.kind == "count":
            return None
        on = f"{old.happened_on.month}월 {old.happened_on.day}일에 " if old.date_known else ""
        qty = old.quantity + (old.rejected_qty if old.kind != "receipt" else 0)  # 답한 수 모두
        return f"{on}적은 {WORD[old.kind]} {qty:,}{unit}를 되돌렸어요"
    if event.in_count_event_id and event.kind != "receipt":
        return "센 재고에 들어 있던 물건"
    if event.kind == "exchange":
        return f"{event.sent_qty:,}{unit} 보내고 {event.quantity:,}{unit} 돌아왔어요"
    if event.kind == "return":
        return f"못 파는 것 {event.rejected_qty:,}{unit}" if event.rejected_qty else None
    notes = [
        event.rejected_qty and f"불량 {event.rejected_qty:,}{unit}",
        event.in_count_event_id and "센 재고에 들어 있던 물건",
        event.order_line_id is None and "주문하지 않은 상품",
        not event.date_known and "온 날 모름",
    ]
    return ", ".join(filter(None, notes)) or None


def in_old_unit(facts: Facts, turn: int) -> Facts:
    """세는 단위를 turn번째로 바꾸기 전의 모습. 그때 센 재고와 그때의 답으로 판매를 센다."""
    change, rules = facts.sets.past[turn]  # 단위를 바꾼 답과 그 전까지의 답
    old = SetHistory(rules, facts.sets.past[:turn])  # 그 앞에 바꾼 기록은 남긴다
    counts = [row for row in facts.counts if row.event.id < change.count_event_id]  # 새 단위로 센 것은 뺀다
    scale = 1 / facts.sets.today_unit(change.count_event_id - 1, 1)  # 지금 답 10개는 그때 5세트다
    return replace(facts, sets=old, counts=counts, speed=None, answer_scale=scale)  # 속도 답은 지금 단위의 것이다


def ledger(facts: Facts, events: list[StockEvent], orders: dict[UUID, int]) -> list[dict]:
    """상품 하나의 내역(옛것부터). 마지막 줄의 재고는 상품 화면의 예상 재고와 같다."""
    rows: list[dict] = []
    by_id = {event.id: event for event in events}
    base: StockEvent | None = None  # 지금까지 가운데 마지막으로 센 기록
    # 지금 줄까지의 재고. 세기 전에는 모른다. 교환으로 더 보냈으면 그날이 끝날 때까지 0보다 작을 수 있다
    stock: Fraction | None = None
    day = facts.today  # 어림한 판매까지 빼 둔 날
    eras = [in_old_unit(facts, turn) for turn in range(len(facts.sets.past))] + [facts]  # 세는 단위가 같은 구간마다
    turns = [change.count_event_id for change, _ in facts.sets.past]  # 단위를 바꾸며 센 기록
    era = eras[0]  # 지금 줄의 구간

    def written(event: StockEvent) -> int:
        """그 줄을 적을 때의 구간 번호. 날짜를 지난날로 적었으면 지금 줄의 구간보다 뒤다."""
        return sum(turn <= event.id for turn in turns)

    def moved(event: StockEvent) -> Fraction:
        """늘거나 준 수를 지금 줄의 단위로 바꾼다. 예) 낱개로 적은 4개는 세트로 세던 날에 2세트다."""
        at = eras.index(era)  # 지금 줄의 구간 번호
        if written(event) == at:
            return Fraction(event.change)
        here = facts.sets.today_unit(turns[at] - 1, 1) if at < len(turns) else Fraction(1)  # 이 구간의 하나
        return facts.sets.today_unit(event.id, event.change) / here

    sales = era.sales  # 파는 곳마다의 판매
    unsold = False  # day의 실제 판매를 아직 안 뺐는지
    arrived: dict[int, StockEvent] = {}  # 센 뒤에 더한 도착, 반품, 교환. 되돌리면 뺀다
    after = {row.event.id: row.sold_after for row in facts.counts}  # 센 날, 센 뒤에 더 팔린 수

    def shown() -> int | None:
        """화면에 보일 재고."""
        return None if stock is None else max(floor(stock), 0)

    def add(kind: str, on: date, change: int | None, event: StockEvent | None = None) -> None:
        """내역 한 줄."""
        rows.append(
            {
                "on": on,
                "kind": kind,
                **item_key(era),  # 그때 세던 단위를 함께 준다
                "change": None if change is None else floor(change),
                "stock_after": shown(),
                "order_id": event and orders.get(event.batch_id),
                "note": event and note_of(event, by_id, eras[written(by_id.get(event.reverses_id, event))].unit_label),
            }
        )

    def sell(kind: str, qty: Fraction | int) -> None:
        """그날 판 것을 뺀다. 있는 것보다 많이 팔렸으면 0개로 둔다."""
        nonlocal stock
        before, stock = shown(), max(stock - qty, Fraction(0))
        if shown() != before:  # 줄지 않은 날은 적지 않는다
            add(kind, day, shown() - before)

    def guess() -> Fraction:
        """자료가 없는 곳에서 그날 팔렸을 것으로 어림한 수."""
        return sum((place.daily for place in sales if day not in place.sold), Fraction(0))

    def end_day() -> None:
        """실제 판매는 그날 온 물건에서도 팔렸으므로 하루의 맨 끝에 뺀다."""
        nonlocal unsold
        if unsold:  # 센 날이면 센 뒤에 팔린 것만 뺀다
            counted_today = day == base.happened_on
            sold = after.get(base.id, 0) if counted_today else sum(p.sold.get(day, 0) for p in sales)
            sell("sale", sold)
        unsold = False

    def sell_until(until: date) -> None:
        """그날까지 하루씩 판매를 뺀다. 마지막 날의 실제 판매는 그날 온 것을 더한 뒤로 미룬다."""
        nonlocal day, unsold
        while stock is not None and day < until:
            end_day()
            day += timedelta(days=1)
            sell("sale_estimate", guess())
            unsold = True

    for event in events:
        sell_until(event.happened_on)
        before = shown()
        if event.id in turns:  # 여기부터 새 단위다. 50세트와 100개를 빼서 "50개 늘었다"고 하지 않는다
            era = eras[turns.index(event.id) + 1]
            before, sales = None, era.sales
        if event.kind == "count":  # 센 수량부터 다시 시작한다
            base, stock, day, arrived = event, Fraction(event.quantity), event.happened_on, {}
            unsold = True  # 센 뒤에 더 팔린 것만 하루의 끝에 뺀다
            change = None if before is None else shown() - before
        elif event.kind == "void" and by_id[event.reverses_id].kind == "count":
            end_day()
            change, stock, arrived = None, None, {}  # 다시 셀 때까지 재고를 모른다
        elif event.kind != "void":
            # 이미 센 재고에 들어 있던 것은 더하지 않는다. 세기 전에 온 날의 줄이면 그날 늘어난 것이다
            inside = by_id.get(event.in_count_event_id)  # 이 물건이 들어 있던 센 기록
            counted = (
                base is not None
                and inside is not None
                and (inside.happened_on, inside.id) <= (base.happened_on, base.id)
            )
            change = 0 if counted else moved(event)
            if stock is not None and not counted:
                stock += change
                arrived[event.id] = event
                change = shown() - before
        elif stock is None:  # 세기 전의 줄을 되돌렸다
            change = -moved(by_id[event.reverses_id])
        else:  # 정정. 다시 세기 전의 줄이면 재고가 그대로다
            if arrived.pop(event.reverses_id, None):  # 그 줄이 없었다고 보고 센 날부터 다시 센다
                received = defaultdict(int)
                for row in arrived.values():
                    received[row.happened_on] += moved(row)
                stock = Fraction(base.quantity)
                if day > base.happened_on:  # 어제 저녁까지 다시 세고 오늘 어림한 판매를 뺀다
                    eve = day - timedelta(days=1)
                    sold_after = after.get(base.id, 0)
                    past = expected_stock(
                        base.quantity, base.happened_on, eve, sales, received, sold_after
                    )
                    stock = max(past.quantity - guess(), Fraction(0))
                stock += received[day]  # 오늘의 실제 판매는 아직 빼지 않았다
            change = shown() - before
        kind = event.kind
        if kind == "void":  # 도착, 센 재고, 반품이나 교환의 답 가운데 무엇을 되돌렸는지
            kind = {"receipt": "void", "count": "count_void"}.get(
                by_id[event.reverses_id].kind, "return_void"
            )
        add(kind, event.happened_on, change, event)
    sell_until(facts.today)
    end_day()
    return rows


def history_rows(
    db: Session,
    workspace_id: int,
    today: date,
    kind: str = "all",
    product_ids: Iterable[int] | None = None,
) -> list[dict]:
    """재고 내역. 최근 것이 먼저다."""
    # shortcut: 날마다 한 줄씩 모두 준다. 상품 200개를 몇 달 쓰면 수만 줄이 되니 그때 나눠서 준다
    shop = read_shop(db, workspace_id, today, product_ids)
    orders = {row.batch_id: row.order_id for row in db.scalars(scoped(workspace_id, Receipt))}
    events = defaultdict(list)  # 상품마다 생긴 일
    for event in db.scalars(
        scoped(workspace_id, StockEvent)
        .where(StockEvent.product_id.in_(list(shop)))
        .order_by(StockEvent.happened_on, StockEvent.id)
    ):
        events[event.product_id].append(event)
    rows = [row for i, facts in shop.items() for row in ledger(facts, events[i], orders)]
    wanted = [row for row in reversed(rows) if row["kind"] in KINDS[kind]]
    return sorted(
        wanted, key=lambda row: row["on"], reverse=True
    )  # 같은 날은 늦게 생긴 일이 먼저다


@router.get("/history")
def read_history(
    me: Me,
    db: DB,
    kind: Literal["all", "sale", "receipt", "return", "count"] = "all",
    product_id: Id | None = None,
) -> dict:
    """재고 내역. 종류나 상품으로 고를 수 있다."""
    ids = None if product_id is None else [product_id]
    return {"rows": history_rows(db, me.workspace_id, seoul_today(), kind, ids)}
