"""판매 파일을 넣은 뒤 물어볼 것: 반품, 교환, 재고를 센 날의 판매. 01 문서 7-2절과 9-1절.

물을 것은 저장하지 않고 읽을 때마다 다시 구한다. 답한 것만 이력에 남긴다.
"""

from collections import defaultdict  # 없는 칸을 처음 값으로 채우는 이름표
from datetime import date  # 날짜
from math import ceil  # 올림
from typing import Annotated, Literal  # 타입에 조건을 덧붙이는 도구
from uuid import UUID, uuid4  # 겹치지 않는 무작위 번호

from fastapi import APIRouter  # 주소 묶음
from pydantic import BaseModel, Field  # 요청 내용의 모양과 조건
from sqlalchemy import func, select  # DB 함수, 찾는 문장
from sqlalchemy.orm import Session  # DB 작업 단위

from app import clock  # 지금 시각
from app.auth.session import LoginUser, Me  # 로그인한 사람
from app.clock import seoul_today  # 한국 날짜로 오늘
from app.db import DB  # 요청마다 빌리는 DB 작업 단위
from app.errors import AppError  # 업무 오류
from app.idempotency import RunOnce  # 한 번만 처리하기
from app.models import CountDaySale, MallItem, SalesFile, SalesLine, StockEvent  # 표
from app.shop.facts import Facts, live_events, live_files, order_rows, read_shop  # 저장된 것
from app.shop.fields import Amount, Id, Many, OrderQty, Rows, invalid  # 칸의 조건
from app.shop.set_rules import SetHistory, factor_on, read_rules  # 세트 상품의 단위
from app.shop.views import item_key  # 상품을 알아보는 칸들
from app.tenant import scoped  # 우리 사업장 것만 찾는 시작점

router = APIRouter(prefix="/api/sales/todo")  # 모든 주소가 이렇게 시작한다

type Kind = Literal["return", "exchange"]  # 반품, 교환
KINDS: tuple[Kind, ...] = ("return", "exchange")  # 묻는 순서


class ReturnItem(BaseModel):
    """상품 하나의 반품이나 교환에 대한 답."""

    product_id: Id
    kind: Kind
    seen_qty: OrderQty  # 화면에서 본 물은 수
    count_id: Id  # 화면에서 본 마지막 센 기록
    good_qty: Amount  # 돌아와서 다시 팔 수 있는 수
    sent_qty: Amount = 0  # 교환으로 새로 보낸 수
    in_count: bool = False  # 셀 때 이미 넣었는지


class Returns(BaseModel):
    """한 번에 답한 반품과 교환."""

    items: Many[ReturnItem]


class Resell(BaseModel):
    """그만 판 상품을 다시 파는지."""

    product_id: Id
    yes: bool


class DayItem(BaseModel):
    """센 날 팔린 상품 하나."""

    product_id: Id
    count_id: Id  # 화면에서 본 센 기록
    seen_qty: OrderQty  # 화면에서 본 그날의 판매
    qty: Amount  # 그 가운데 센 뒤에 팔린 수


class DayAnswer(BaseModel):
    """센 날 하루와 쇼핑몰 하나에 대한 답. 그날 물은 상품을 모두 보낸다."""

    on: date
    channel: Annotated[str, Field(max_length=20)]
    items: Rows[DayItem]


def owed(db: Session, workspace_id: int) -> dict[tuple[int, str], int]:
    """(상품, 종류)마다 파일에 적힌 반품이나 교환의 수(재고를 세는 단위). 취소로 끝난 주문은 넣지 않는다."""
    alive = live_files(workspace_id).with_only_columns(SalesFile.id)
    lines = order_rows(workspace_id, SalesLine.file_id.in_(alive))
    rules = read_rules(db, workspace_id)  # 낱개로 세는 2개 세트는 1건이 돌아와도 2개다
    found = defaultdict(int)  # 판매일마다 나눠 읽은 것을 더한다
    for product_id, sold_on, *many in db.execute(
        select(
            MallItem.product_id,
            lines.c.sold_on,
            func.sum(func.least(lines.c.returned, lines.c.qty)),
            func.sum(func.least(lines.c.exchanged, lines.c.qty)),
        )
        .join(MallItem, MallItem.id == lines.c.item_id)
        .where(lines.c.nth == 1, MallItem.product_id.is_not(None))
        .group_by(MallItem.product_id, lines.c.sold_on)
    ):
        for kind, qty in zip(KINDS, many, strict=True):
            found[product_id, kind] += int(qty) * factor_on(rules[product_id].now, sold_on)  # 팔린 날의 답을 곱한다
    return found


def answered(db: Session, workspace_id: int) -> dict[tuple[int, str], list[StockEvent]]:
    """(상품, 종류)마다 되돌리지 않은 답."""
    found = defaultdict(list)
    for event in db.scalars(live_events(workspace_id, *KINDS).order_by(StockEvent.id)):
        found[event.product_id, event.kind].append(event)
    return found


def total(events: list[StockEvent], sets: SetHistory) -> int:
    """답이 다룬 반품이나 교환의 수. 다시 팔 수와 못 파는 수를 더하고, 옛 단위로 답한 것은 지금 단위로 바꾼다."""
    return ceil(sum(sets.today_unit(event.id, event.quantity + event.rejected_qty) for event in events))


def sold_since_stop(facts: Facts) -> int:
    """그만 판 다음 날부터 팔린 수. 멈춘 날의 판매는 멈추기 전일 수 있어 넣지 않는다."""
    product = facts.product
    if product.stopped_on is None or product.resell_no_on:  # 파는 중이거나 이미 답했다
        return 0
    days = (day for place in facts.stock_sales.values() for day in place.items())  # 재고와 같은 단위
    return sum(qty for on, qty in days if on > product.stopped_on)


def todo_view(db: Session, workspace_id: int, shop: dict[int, Facts]) -> dict:
    """물어볼 것. 재고를 안 셌거나 어긋난 상품은 먼저 세어야 하므로 묻지 않는다."""
    needed, given = owed(db, workspace_id), answered(db, workspace_id)
    resell = []  # 그만 팔았는데 다시 팔린 상품
    returns, days = [], defaultdict(list)  # 반품과 교환, (센 날, 쇼핑몰)마다 팔린 상품
    for product_id, facts in shop.items():
        if sold := sold_since_stop(facts):
            stopped_on = facts.product.stopped_on
            resell.append({**item_key(facts), "stopped_on": stopped_on, "qty": sold})
        # 낱개인지 세트인지 답하지 않은 상품은 센 기록이 있어도 재고를 모른다
        if facts.stock is None or facts.product.status == "stopped":
            continue
        count = {
            "count_id": facts.count.id,
            "counted_on": facts.count.happened_on,
            "counted_at": facts.count.happened_at,  # 재고 엑셀로 적어 시각을 모르면 null
        }
        for channel, qty in facts.counts[-1].asks.items():
            row = {**item_key(facts), **count, "qty": qty}
            days[facts.count.happened_on, channel].append(row)
        if facts.stock.mismatch:
            continue
        for kind in KINDS:
            key = product_id, kind
            if (left := needed.get(key, 0) - total(given.get(key, []), facts.sets)) > 0:
                returns.append({**item_key(facts), **count, "kind": kind, "qty": left})
    return {
        "resell": sorted(resell, key=lambda row: -row["qty"]),  # 많이 팔린 상품부터
        "returns": returns,
        "days": [  # 최근에 센 날부터, 많이 팔린 상품부터
            {"on": on, "channel": channel, "items": sorted(rows, key=lambda row: -row["qty"])}
            for (on, channel), rows in sorted(days.items(), key=lambda row: row[0], reverse=True)
        ],
    }


def todo_now(db: Session, workspace_id: int) -> dict:
    """방금 바꾼 것까지 넣어 다시 읽은 물어볼 것."""
    db.flush()
    return todo_view(db, workspace_id, read_shop(db, workspace_id, seoul_today()))


def changed_elsewhere() -> AppError:
    """화면을 연 뒤에 다시 셌거나 다른 기기에서 먼저 답했다."""
    return AppError(409, "TODO_CHANGED", "그 사이에 바뀐 것이 있어요. 다시 확인해 주세요")


def void(db: Session, me: LoginUser, event: StockEvent, batch_id: UUID) -> None:
    """답 하나를 되돌린다. 지우지 않고 정정 줄을 더한다."""
    db.add(
        StockEvent(
            workspace_id=me.workspace_id,
            product_id=event.product_id,
            kind="void",
            quantity=0,
            reverses_id=event.id,
            happened_on=seoul_today(),
            batch_id=batch_id,
            created_by=me.user_id,
        )
    )


def settle(db: Session, me: LoginUser) -> None:
    """파일이 바뀌어 반품이 답보다 적어졌으면 그 상품의 답을 모두 되돌린다. 남은 것은 다시 묻는다."""
    db.flush()  # 방금 바꾼 것까지 읽는다
    needed, batch_id = owed(db, me.workspace_id), uuid4()
    rules = read_rules(db, me.workspace_id)  # 옛 단위로 답한 것을 지금 단위로 견준다
    for key, events in answered(db, me.workspace_id).items():
        if total(events, rules[key[0]]) > needed.get(key, 0):  # 어느 답이 그 주문의 것인지는 모른다
            for event in events:
                void(db, me, event, batch_id)


@router.get("")
def read_todo(me: Me, db: DB) -> dict:
    """확인할 것."""
    return todo_now(db, me.workspace_id)


@router.post("/returns")
def answer_returns(body: Returns, me: Me, db: DB, once: RunOnce) -> dict:
    """반품과 교환에 답한다. 하나라도 물은 것과 다르면 모두 적지 않는다."""

    def work() -> dict:
        today, batch_id = seoul_today(), uuid4()
        shop = read_shop(db, me.workspace_id, today, {item.product_id for item in body.items})
        rows = todo_view(db, me.workspace_id, shop)["returns"]
        asked = {(row["product_id"], row["kind"]): (row["qty"], row["count_id"]) for row in rows}
        if len({(item.product_id, item.kind) for item in body.items}) < len(body.items):
            raise invalid("items", "같은 것이 두 번 있어요")
        for item in body.items:
            if asked.get((item.product_id, item.kind)) != (item.seen_qty, item.count_id):
                raise changed_elsewhere()
            if item.good_qty > item.seen_qty:
                raise invalid("good_qty", "돌아온 것보다 많이 적었어요")
            if item.sent_qty > (item.seen_qty if item.kind == "exchange" else 0):
                raise invalid("sent_qty", "교환한 것보다 많이 적었어요")
            good = item.seen_qty if item.in_count else item.good_qty  # 못 파는 것은 셀 때 뺐다
            db.add(
                StockEvent(
                    workspace_id=me.workspace_id,
                    product_id=item.product_id,
                    kind=item.kind,
                    quantity=good,
                    rejected_qty=item.seen_qty - good,
                    sent_qty=item.sent_qty if item.kind == "exchange" else None,
                    in_count_event_id=item.count_id if item.in_count else None,
                    happened_on=today,
                    batch_id=batch_id,
                    created_by=me.user_id,
                )
            )
        return {"batch_id": batch_id, "todo": todo_now(db, me.workspace_id)}

    return once(body, work)


@router.post("/resell")
def answer_resell(body: Resell, me: Me, db: DB, once: RunOnce) -> dict:
    """ "다시 파나요?"에 답한다. "아니요"면 다시 팔기를 누르기 전까지 또 묻지 않는다."""

    def work() -> dict:
        facts = read_shop(db, me.workspace_id, seoul_today(), [body.product_id])[body.product_id]
        if not sold_since_stop(facts):  # 다른 기기에서 먼저 답했거나 파일을 되돌렸다
            raise changed_elsewhere()
        if body.yes:
            facts.product.restart()
        else:
            facts.product.resell_no_on = seoul_today()
        return {"todo": todo_now(db, me.workspace_id)}

    return once(body, work)


@router.post("/days")
def answer_day(body: DayAnswer, me: Me, db: DB, once: RunOnce) -> dict:
    """재고를 센 날, 센 뒤에 더 팔린 수를 적는다. 더 안 팔린 상품은 0개다."""

    def work() -> dict:
        batch_id = uuid4()
        ids = [item.product_id for item in body.items]
        shop = read_shop(db, me.workspace_id, seoul_today(), ids)
        days = todo_view(db, me.workspace_id, shop)["days"]
        rows = next((d["items"] for d in days if (d["on"], d["channel"]) == (body.on, body.channel)), [])
        asked = {row["product_id"]: (row["count_id"], row["qty"]) for row in rows}
        if asked != {item.product_id: (item.count_id, item.seen_qty) for item in body.items}:
            raise changed_elsewhere()
        for item in body.items:
            if item.qty > item.seen_qty:
                raise invalid("qty", "그날 팔린 것보다 많이 적었어요")
            db.add(
                CountDaySale(
                    workspace_id=me.workspace_id,
                    count_event_id=item.count_id,
                    channel=body.channel,
                    sold_qty=item.seen_qty,
                    qty=item.qty,
                    batch_id=batch_id,
                    created_by=me.user_id,
                    created_at=clock.now(),
                )
            )
        return {"batch_id": batch_id, "todo": todo_now(db, me.workspace_id)}

    return once(body, work)


@router.post("/{batch_id}/undo")
def undo_answer(batch_id: UUID, me: Me, db: DB, once: RunOnce) -> dict:
    """방금 한 답을 되돌린다. 되돌린 것은 다시 묻는다."""

    def work() -> dict:
        mine = scoped(me.workspace_id, StockEvent).where(StockEvent.kind.in_(KINDS))
        known = db.scalar(mine.where(StockEvent.batch_id == batch_id).limit(1))
        events = db.scalars(
            live_events(me.workspace_id, *KINDS).where(StockEvent.batch_id == batch_id)
        ).all()
        for event in events:
            void(db, me, event, batch_id)
        given = defaultdict(list)  # (센 기록, 쇼핑몰)마다 되돌리지 않은 답. 옛것부터
        for row in db.scalars(scoped(me.workspace_id, CountDaySale).order_by(CountDaySale.id)):
            known = known or row.batch_id == batch_id
            rows = given[row.count_event_id, row.channel]
            same = [old.batch_id for old in rows]
            if row.qty is None:  # 모두 되돌렸다
                rows.clear()
            elif row.batch_id in same:  # 이 답으로 돌아왔다. 그 뒤의 답은 되돌린 것이다
                del rows[same.index(row.batch_id) + 1 :]
            else:
                rows.append(row)
        if not known:
            raise AppError(404, "NOT_FOUND", "찾을 수 없어요")
        days = [rows for rows in given.values() if rows and rows[-1].batch_id == batch_id]
        for *before, row in days:  # 앞의 답을 다시 적는다. 앞의 답이 없으면 비워서 묻기 전으로 간다
            back = before[-1] if before else None
            db.add(
                CountDaySale(
                    workspace_id=me.workspace_id,
                    count_event_id=row.count_event_id,
                    channel=row.channel,
                    sold_qty=back.sold_qty if back else row.sold_qty,
                    qty=back.qty if back else None,
                    batch_id=back.batch_id if back else batch_id,
                    created_by=me.user_id,
                    created_at=clock.now(),
                )
            )
        if not events and not days:
            raise AppError(409, "CANNOT_UNDO", "이미 되돌린 답이에요")
        return {"todo": todo_now(db, me.workspace_id)}

    return once(None, work)
