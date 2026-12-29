"""쇼핑몰에서 쓰는 이름을 다른 상품으로 옮긴다. 따로 생긴 두 상품을 합치거나, 잘못 이은 것을 뗀다.

판매 줄과 센 기록은 그대로 두고 어느 상품의 이름인지만 바꾼다. 되돌리려면 다시 옮긴다. 01 문서 9-1절.
"""

from collections import defaultdict  # 처음 값으로 채우는 이름표
from uuid import uuid4  # 겹치지 않는 무작위 번호

from fastapi import APIRouter  # 주소 묶음
from pydantic import BaseModel, Field  # 요청 내용의 모양과 조건
from sqlalchemy import or_  # 조건 묶기
from sqlalchemy.orm import Session  # DB 작업 단위

from app.auth.session import LoginUser, Me  # 로그인한 사람
from app.clock import seoul_today  # 한국 날짜로 오늘
from app.db import DB  # 요청마다 빌리는 DB 작업 단위
from app.errors import AppError  # 업무 오류
from app.idempotency import RunOnce  # 한 번만 처리하기
from app.models import MallItem, Product, StockEvent  # 표
from app.shop.counts import CountItem, add_count, check_unusual, views  # 재고 적기, 다시 읽기
from app.shop.facts import Facts, read_shop  # 상품에 대해 읽고 계산한 것
from app.shop.fields import Id, invalid  # 칸의 조건
from app.shop.sales import (  # 이름으로 상품 찾기
    Catalog,
    add_products,
    delete_empty,
    goods_key,
    shown,
)
from app.shop.sales_todo import KINDS, answered, owed, total, void  # 반품과 교환의 답
from app.shop.suggestions import close_open  # 열린 제안에 답 적기
from app.shop.views import item_key  # 화면에 줄 모양
from app.tenant import check_ref, get_owned, scoped  # 우리 사업장 것만 찾기

router = APIRouter(prefix="/api")  # 모든 주소가 /api로 시작한다


class Move(BaseModel):
    """쇼핑몰 이름 하나를 옮길 곳."""

    from_id: Id  # 화면에서 본 지금 상품. 그 사이에 바뀌었으면 옮기지 않는다
    to_id: Id | None  # 옮길 상품. 비어 있으면 따로 세는 상품이다
    counts: list[CountItem] = Field([], max_length=1)  # 합친 뒤 다시 센 재고


def ties(db: Session, catalog: Catalog, product_id: int, rows: list[MallItem]) -> tuple[bool, bool]:
    """(이 상품과 이름이 같은지, 옮기면 이 상품이 사라지는지). 자기 이름이 모두 떠나면 합친 것이다.

    이름이 다른 상품에 이은 것은 떼어도 그 상품을 계속 판다. 다른 쇼핑몰이 남아 있어도 계속 판다.
    """
    own = any(product_id in catalog.shown.get(shown((r.name, r.option_name)), ()) for r in rows)
    mine = scoped(rows[0].workspace_id, MallItem).where(MallItem.product_id == product_id)
    rest = db.scalar(mine.where(MallItem.id.not_in([row.id for row in rows])).limit(1))
    return own, own and rest is None


def mall_names(db: Session, product: Product) -> list[dict]:
    """상품에 이어진 쇼핑몰 이름. 이름이 바뀌었으면 가장 나중 이름만 준다."""
    found = defaultdict(list)  # 이름만 바뀐 줄끼리 묶는다
    mine = scoped(product.workspace_id, MallItem).where(MallItem.product_id == product.id)
    for row in db.scalars(mine.order_by(MallItem.id)):
        found[row.same_as_id or row.id].append(row)
    catalog = Catalog(db, product.workspace_id) if found else None
    views = []
    for rows in found.values():
        own, leaves = ties(db, catalog, product.id, rows)
        names = {key: getattr(rows[-1], key) for key in ("id", "channel", "name", "option_name")}
        views.append({**names, "own": own, "leaves": leaves})
    return views


def check_orders(facts: Facts) -> None:
    """사라질 상품에 안 보낸 글이나 오는 물건이 있으면 막는다. 옮기면 같은 물건을 또 주문하게 된다."""
    line = facts.approved or next((line for line, _ in facts.coming), None)
    if line is None:
        return
    approved = facts.approved is not None
    message = (
        "아직 안 보낸 글에 있어요. 글에서 먼저 빼 주세요"
        if approved
        else "오고 있는 물건이 있어요. 받은 뒤에 합쳐 주세요"
    )
    details = [{"product_id": facts.product.id, "order_id": line.order_id, "approved": approved}]
    raise AppError(409, "ORDER_LEFT", message, details)


def move_answers(
    db: Session,
    me: LoginUser,
    start: int,
    end: int,
    before: dict[tuple[int, str], int],
    counts: dict[int, StockEvent | None],
) -> None:
    """옮긴 반품의 답도 옮긴다. 두 번 묻지 않고, 앞으로 셀 재고에도 들어 있어 더하지 않는다.

    before는 옮기기 전의 반품 수다. 일부만 답했고 남는 반품도 있으면 어느 이름의 답인지 모른다.
    그때는 답을 모두 되돌려 두 상품에서 다시 묻는다.
    """
    needed, given = owed(db, me.workspace_id), answered(db, me.workspace_id)
    batch_id = uuid4()
    for kind in KINDS:
        events = given.get((start, kind), [])
        kept = needed.get((start, kind), 0)  # 남은 이름의 반품
        asked = before.get((start, kind), 0)
        if not events or kept == asked:  # 답이 없거나 옮겨 간 반품이 없다
            continue
        unsure = kept > 0 and total(events) < asked  # 어느 이름의 답인지 모른다
        over = total(events) - kept  # 옮겨 간 반품에 답한 수
        for event in events:  # 어느 답이 옮긴 주문의 것인지 몰라 모두 되돌리고 새로 적는다
            void(db, me, event, batch_id)
        if unsure:
            continue
        room = needed.get((end, kind), 0) - total(given.get((end, kind), []))
        for product_id, qty in ((start, kept), (end, min(over, room))):
            count = counts.get(product_id)  # 뗐으면 아직 안 셌다
            if qty > 0:
                db.add(
                    StockEvent(
                        workspace_id=me.workspace_id,
                        product_id=product_id,
                        kind=kind,
                        quantity=qty,
                        rejected_qty=0,
                        sent_qty=0 if kind == "exchange" else None,
                        in_count_event_id=count and count.id,
                        happened_on=seoul_today(),
                        batch_id=batch_id,
                        created_by=me.user_id,
                    )
                )


def moving(db: Session, me: LoginUser, item: MallItem, to_id: int | None) -> list[MallItem]:
    """함께 옮길 줄. 이름만 바뀐 줄은 함께 옮겨야 주문을 두 번 세지 않는다."""
    if to_id is not None:
        check_ref(me.workspace_id, db, Product, to_id, "to_id")
    if to_id == item.product_id:
        raise invalid("to_id", "다른 상품을 골라 주세요")
    root = item.same_as_id or item.id
    mine = scoped(me.workspace_id, MallItem).where(MallItem.product_id == item.product_id)
    same = or_(MallItem.id == root, MallItem.same_as_id == root)
    return list(db.scalars(mine.where(same).order_by(MallItem.id)))


@router.get("/sales/items/{item_id}/move")
def see_move(item_id: int, to_id: Id, me: Me, db: DB) -> dict:
    """합치면 그 상품이 어떻게 되는지 미리 본다. 옮겨서 계산해 보고 저장하지 않는다."""
    for row in moving(db, me, get_owned(me.workspace_id, db, MallItem, item_id), to_id):
        row.product_id = to_id
    seen = views(db, me, seoul_today(), [to_id])["products"][0]
    db.rollback()
    return seen


@router.post("/sales/items/{item_id}/move")
def move_item(item_id: int, body: Move, me: Me, db: DB, once: RunOnce) -> dict:
    """쇼핑몰 이름을 다른 상품으로 옮긴다. 합치면 다시 센 재고까지 한 번에 저장한다."""

    def work() -> dict:
        today = seoul_today()
        item = get_owned(me.workspace_id, db, MallItem, item_id)
        if item.product_id != body.from_id:
            message = "그 사이에 바뀐 것이 있어요. 다시 확인해 주세요"
            raise AppError(409, "CHANGED_ELSEWHERE", message)
        rows = moving(db, me, item, body.to_id)
        name = rows[-1].name, rows[-1].option_name  # 지금 쓰는 이름
        catalog = Catalog(db, me.workspace_id)
        to_id = body.to_id
        if to_id is None:  # 이름이 같은 옛 상품이 있으면 그 상품이고, 없으면 새로 만든다
            key = goods_key(name)
            to_id = catalog.same(name) or catalog.exact.get(key)
            if to_id == body.from_id:
                raise AppError(409, "SAME_NAME", "이름이 같은 상품이라 따로 셀 수 없어요")
            if to_id is None:
                to_id = add_products(db, me.workspace_id, catalog, {name: key})[key]

        gone = ties(db, catalog, body.from_id, rows)[1]  # 합쳐서 사라질 상품인지
        shop = read_shop(db, me.workspace_id, today, [body.from_id, to_id])
        start, end = shop[body.from_id], shop[to_id]
        if gone:
            check_orders(start)
        # 같은 선반을 두 번 셌는지 나눠 셌는지 모른다. 더하거나 나누지 않고 다시 세게 한다
        count = next((row for row in body.counts if row.product_id == to_id), None)
        if gone and start.count and count is None:
            raise AppError(409, "COUNT_NEEDED", "재고를 다시 세어 주세요", [item_key(end)])

        before = owed(db, me.workspace_id)  # 옮기기 전의 반품
        for row in rows:
            row.product_id = to_id
        end.product.status = "active"
        if gone:
            start.product.status = "stopped"
            close_open(db, me.workspace_id, [body.from_id], "ended")
        if start.count:  # 전에 센 재고에는 다른 상품이 섞였거나 빠져 있다
            batch_id = uuid4()
            for facts in [end] if gone else [end, start]:
                if facts.count:
                    void(db, me, facts.count, batch_id)
        counts = {}  # 새로 센 기록
        if gone and start.count:
            # 합친 뒤의 판매량으로 본다
            after = read_shop(db, me.workspace_id, today, [to_id])[to_id]
            if not count.confirm_unusual:
                check_unusual([({"product_id": to_id}, count.stock, after.daily)])
            add_count(db, me, today, to_id, count.shelf_qty, count.unshipped_qty)
            db.flush()
            counts[to_id] = read_shop(db, me.workspace_id, today, [to_id])[to_id].count
        db.flush()  # 아래에서 옮긴 뒤의 반품을 읽는다
        move_answers(db, me, body.from_id, to_id, before, counts)
        if gone:
            delete_empty(db, me.workspace_id, {body.from_id})
        return {"product_id": to_id}

    return once(body, work)
