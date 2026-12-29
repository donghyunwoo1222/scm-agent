"""재고 세기. 센 기록은 고치지 않고 늘 새로 더한다. 01 문서 5-3절."""

from collections.abc import Iterable  # 차례로 꺼낼 수 있는 것
from datetime import date, datetime, timedelta  # 날짜와 시각
from fractions import Fraction  # 소수 오차가 없는 분수

from fastapi import APIRouter  # 주소 묶음
from pydantic import BaseModel  # 요청 내용의 모양
from sqlalchemy.orm import Session  # DB 작업 단위

from app import clock  # 지금 시각
from app.auth.session import LoginUser, Me  # 로그인한 사람
from app.calc.stock import unusual_days  # 90일치가 넘는지
from app.clock import seoul_today  # 한국 날짜로 오늘
from app.db import DB  # 요청마다 빌리는 DB 작업 단위
from app.errors import AppError  # 업무 오류
from app.idempotency import RunOnce  # 한 번만 처리하기
from app.models import StockEvent  # 재고 이력 표
from app.shop.facts import read_shop  # 상품에 대해 읽고 계산한 것
from app.shop.fields import Amount, FileRows, Id, invalid  # 칸의 조건
from app.shop.views import product_view  # 화면에 줄 모양

router = APIRouter(prefix="/api")  # 모든 주소가 /api로 시작한다

OLDEST_COUNT = 30  # 이보다 오래전에 센 재고는 받지 않는다 [임시]


class CountItem(BaseModel):
    """세어 본 상품 하나."""

    product_id: Id
    shelf_qty: Amount  # 선반에 있는 수량
    unshipped_qty: Amount  # 아직 안 보낸 주문
    confirm_unusual: bool = False  # "100일치예요. 맞나요?"에 "네"

    @property
    def stock(self) -> int:
        """재고로 쓸 수량. 예) 선반 50, 안 보낸 주문 3이면 47."""
        return stock_of(self.shelf_qty, self.unshipped_qty)


class Counts(BaseModel):
    """한 번에 센 상품들."""

    items: FileRows[CountItem]
    counted_on: date | None = None  # 재고 엑셀을 센 날. 비우면 지금 셌다


def stock_of(shelf_qty: int, unshipped_qty: int) -> int:
    """선반에서 이미 팔린 것을 뺀 재고. 안 보낸 주문이 더 많으면 0개로 본다 [임시]."""
    return max(shelf_qty - unshipped_qty, 0)


def check_unusual(rows: Iterable[tuple[dict, int, Fraction | None]]) -> None:
    """(줄을 알아볼 값, 재고, 하루 판매량) 가운데 90일치를 넘는 것이 있으면 한 번 묻는다."""
    found = [
        {**key, "days": days}
        for key, stock, daily in rows
        if daily is not None and (days := unusual_days(stock, daily)) is not None
    ]
    if found:
        message = f"{found[0]['days']}일치예요. 맞나요?"
        raise AppError(409, "UNUSUAL_STOCK", message, found)


def add_count(
    db: Session,
    me: LoginUser,
    on: date,
    product_id: int,
    shelf: int,
    unshipped: int,
    at: datetime | None,
) -> None:
    """세어 본 기록을 하나 더한다. 앞의 기록은 고치지 않는다. at은 센 시각이고 모르면 None이다."""
    db.add(
        StockEvent(
            workspace_id=me.workspace_id,
            product_id=product_id,
            kind="count",
            quantity=stock_of(shelf, unshipped),
            shelf_qty=shelf,
            unshipped_qty=unshipped,
            happened_on=on,
            happened_at=at,
            created_by=me.user_id,
        )
    )


def views(db: Session, me: LoginUser, today: date, ids: Iterable[int] | None = None) -> dict:
    """상품들을 다시 읽어 화면에 줄 모양으로 만든다."""
    db.flush()  # 방금 넣은 것까지 읽는다
    shop = read_shop(db, me.workspace_id, today, ids)
    return {"products": [product_view(facts) for facts in shop.values()]}


@router.post("/stock/counts")
def count_stock(body: Counts, me: Me, db: DB, once: RunOnce) -> dict:
    """세어 본 재고를 적는다. 하나라도 이상하면 모두 적지 않는다."""

    def work() -> dict:
        today = seoul_today()
        on = body.counted_on or today
        if not today - timedelta(days=OLDEST_COUNT) <= on <= today:
            raise invalid("counted_on", "센 날은 오늘부터 한 달 안으로 골라 주세요")
        ids = [item.product_id for item in body.items]
        shop = read_shop(db, me.workspace_id, today, ids)
        # 그 뒤에 이미 셌거나 쇼핑몰 이름을 옮긴 상품. 옛 재고는 쓰이지 않거나 다른 상품이 섞여 있다
        later = [{"product_id": i} for i, facts in shop.items() if facts.needs_newer(on)]
        if later:
            raise AppError(409, "COUNTED_LATER", "그 뒤에 세었거나 이름을 옮긴 상품이 있어요", later)
        check_unusual(
            ({"product_id": item.product_id}, item.stock, shop[item.product_id].daily)
            for item in body.items
            if not item.confirm_unusual
        )
        at = None if body.counted_on else clock.now()  # 파일은 오늘 셌어도 몇 시에 셌는지 모른다
        for item in body.items:
            add_count(db, me, on, item.product_id, item.shelf_qty, item.unshipped_qty, at)
        return views(db, me, today, ids)

    return once(body, work)
