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
from app.shop.facts import Facts, read_shop  # 상품에 대해 읽고 계산한 것
from app.shop.fields import Amount, FileRows, Id, OrderQty, Price, invalid  # 칸의 조건
from app.shop.learn import settle  # 배운 값 굳히기
from app.shop.lines import change_line  # 주문 줄의 번호 올리기
from app.shop.set_rules import SetAnswer, SetUnit, add_rule, need_answer  # 세트 재고 답변
from app.shop.suggestions import replace_open, save_suggestion  # 열린 제안을 다시 계산한다
from app.shop.views import product_view  # 화면에 줄 모양

router = APIRouter(prefix="/api")  # 모든 주소가 /api로 시작한다

OLDEST_COUNT = 30  # 이보다 오래전에 센 재고는 받지 않는다 [임시]
BOX_SIZE_AFTER_UNIT_CHANGE = None  # 새 단위로 한 박스 수를 다시 적기 전에는 비운다 [임시]
BLOCK_UNIT_CHANGE_WITH_UNPLACED_ORDER = True  # 주문 전인 발주서의 단위를 지킨다 [임시]


class CountItem(BaseModel):
    """세어 본 상품 하나."""

    product_id: Id
    shelf_qty: Amount  # 선반에 있는 수량
    unshipped_qty: Amount  # 아직 안 보낸 주문
    confirm_unusual: bool = False  # "100일치예요. 맞나요?"에 "네"
    set_answer: SetAnswer | None = None  # 처음 세트 재고를 적을 때 함께 답한다
    seen_unit: SetUnit | None = None  # 적는 동안 다른 기기에서 단위를 바꾸지 않았는지 확인한다

    @property
    def stock(self) -> int:
        """재고로 쓸 수량. 예) 선반 50, 안 보낸 주문 3이면 47."""
        return stock_of(self.shelf_qty, self.unshipped_qty)


class Counts(BaseModel):
    """한 번에 센 상품들."""

    items: FileRows[CountItem]
    counted_on: date | None = None  # 재고 엑셀을 센 날. 비우면 지금 셌다


class SetCorrection(BaseModel):
    """낱개 단위는 그대로 두고 한 세트에 든 개수를 고친다."""

    per_sale: OrderQty  # 한 세트에 들어 있는 낱개 수
    effective_on: date | None = None  # 비우면 지난 판매 전체에 적용한다


class IncomingCount(BaseModel):
    """오는 중인 주문 줄 하나를 새 단위로 확인한 수량."""

    id: Id  # 주문 줄 번호
    quantity: Amount  # 새 단위로 아직 오지 않은 수량
    seen_quantity: Amount | None = None  # 화면을 연 뒤 도착했는지 확인한다


class SetUnitChange(SetAnswer):
    """단위를 바꾸기 전에 다시 확인할 세 가지."""

    shelf_qty: Amount  # 새 단위로 센 선반 수량
    unshipped_qty: Amount  # 새 단위로 아직 안 보낸 수량
    unit_price: Price | None  # 새 단위의 단가, 모르면 비운다
    sales_qty: Amount | None = None  # 직접 답한 판매량이 있으면 같은 기간의 수량을 새 단위로 다시 적는다
    incoming: list[IncomingCount]  # 오는 중인 주문 줄마다 남은 수량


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
) -> StockEvent:
    """세어 본 기록을 하나 더한다. 앞의 기록은 고치지 않는다. at은 센 시각이고 모르면 None이다."""
    event = StockEvent(
        workspace_id=me.workspace_id,  # 로그인한 사업장
        product_id=product_id,  # 세어 본 상품
        kind="count",  # 센 기록
        quantity=stock_of(shelf, unshipped),  # 팔 수 있는 수량
        shelf_qty=shelf,  # 선반에 있는 수량
        unshipped_qty=unshipped,  # 이미 팔고 안 보낸 수량
        happened_on=on,  # 센 날
        happened_at=at,  # 아는 경우에만 센 시각
        created_by=me.user_id,  # 적은 사람
    )
    db.add(event)  # 예전에 센 기록은 그대로 둔다
    return event  # 단위를 바꿀 때 이 기록을 기준으로 쓴다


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
        need_answer([
            {"product_id": item.product_id, "hint": shop[item.product_id].set_candidate[1]} for item in body.items
            if shop[item.product_id].set_pending and not item.set_answer  # 파일에도 같은 질문을 쓴다
        ])
        answered = False  # 판매량을 다시 읽어야 하는지 기억한다
        for item in body.items:
            facts = shop[item.product_id]  # 이 줄의 현재 단위를 확인한다
            current = facts.set_rule_on(today)  # 이미 답한 단위
            if (item.seen_unit and (current is None or current.unit != item.seen_unit)
                or item.set_answer and current):  # 다른 화면에서 이미 답했거나 바꿨다
                raise AppError(409, "SET_UNIT_CHANGED", "재고를 세는 단위가 바뀌었어요. 다시 열어 주세요")
            if item.set_answer and facts.set_pending:  # 처음 답하는 세트 줄이다
                factor = item.set_answer.factor(facts.set_candidate[1])  # 이름의 수 또는 직접 답
                add_rule(db, me.workspace_id, item.product_id, item.set_answer.unit, factor)
                answered = True  # 바꾼 판매량으로 너무 많은 재고인지 묻는다
        if answered:
            db.flush()  # 지금 답한 것까지 읽는다
            shop = read_shop(db, me.workspace_id, today, ids)  # 다시 센 판매량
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


def set_result(db: DB, me: Me, today: date, product_id: int) -> dict:
    """바뀐 상품의 열린 제안을 다시 계산하고 상품을 돌려준다."""
    db.flush()  # 답변과 새 재고가 보이게 한다
    facts = read_shop(db, me.workspace_id, today, [product_id])[product_id]  # 바뀐 상품만 읽는다
    replace_open(db, [facts], keep=today if facts.wanted else None)  # 끝난 제안의 이력은 남긴다
    if facts.wanted:  # 지금도 필요한 제안은 새 값으로 맞춘다
        save_suggestion(db, facts, facts.usual)
    return {"products": [product_view(facts)]}  # 재고를 적을 때와 같은 응답


@router.post("/products/{product_id}/set-answer")
def answer_set_unit(product_id: Id, body: SetAnswer, me: Me, db: DB, once: RunOnce) -> dict:
    """전에 센 재고가 낱개였는지 세트였는지만 답한다. 센 기록은 그대로 쓴다."""
    def work() -> dict:
        today = seoul_today()  # 제안을 다시 볼 날
        facts = read_shop(db, me.workspace_id, today, [product_id])[product_id]  # 우리 사업장 상품
        if not facts.set_pending:  # 다른 기기에서 먼저 답했거나 세트 상품이 아니다
            raise AppError(409, "SET_UNIT_CHANGED", "재고를 세는 단위가 바뀌었어요. 다시 열어 주세요")
        if facts.count is None:  # 쓸 재고가 없으면 재고를 적는 줄에서 함께 답한다
            raise invalid("unit", "재고를 먼저 세어 주세요")
        add_rule(db, me.workspace_id, product_id, body.unit, body.factor(facts.set_candidate[1]))
        return set_result(db, me, today, product_id)  # 멈춰 있던 제안을 다시 계산한다

    return once(body, work)  # 요청이 다시 와도 한 번만 쓴다


@router.post("/products/{product_id}/set-rule")
def correct_set_rule(product_id: Id, body: SetCorrection, me: Me, db: DB, once: RunOnce) -> dict:
    """납품이나 재고 기록을 고치지 않고 기존 판매에 쓸 구성을 고친다."""
    def work() -> dict:
        today = seoul_today()  # 판매일을 확인할 기준 날짜
        facts = read_shop(db, me.workspace_id, today, [product_id])[product_id]  # 우리 사업장 상품
        rule = facts.set_rule_on(today)  # 현재의 재고 단위
        if not rule or rule.unit != "piece":  # 세트로 세는 동안은 한 건에 한 세트다
            raise invalid("per_sale", "낱개로 세는 상품만 한 세트의 개수를 고칠 수 있어요")
        if body.effective_on and body.effective_on > today:  # 아직 일어나지 않은 변경이다
            raise invalid("effective_on", "바뀐 날은 오늘까지 고를 수 있어요")
        add_rule(db, me.workspace_id, product_id, rule.unit, body.per_sale, on=body.effective_on)
        return set_result(db, me, today, product_id)  # 오늘 필요한 제안도 다시 본다

    return once(body, work)  # 요청이 다시 와도 한 번만 쓴다


@router.post("/products/{product_id}/set-unit")
def change_set_unit(product_id: Id, body: SetUnitChange, me: Me, db: DB, once: RunOnce) -> dict:
    """재고, 오는 중, 단가를 함께 확인한 뒤 세는 단위를 바꾼다."""
    def work() -> dict:
        today = seoul_today()  # 새 단위로 세는 날
        facts: Facts = read_shop(db, me.workspace_id, today, [product_id])[product_id]
        current = facts.set_rule_on(today)  # 이미 쓰는 단위
        if not current or current.unit == body.unit:  # 처음 답하는 것은 재고를 세는 줄에서 받는다
            raise invalid("unit", "지금과 다른 재고 단위를 골라 주세요")
        if BLOCK_UNIT_CHANGE_WITH_UNPLACED_ORDER and facts.approved:  # 주문하거나 취소한 뒤 바꾼다
            raise AppError(409, "SET_APPROVED_ORDER", "아직 주문 전인 발주서가 있어요. 먼저 주문하거나 취소해 주세요")
        active = {line.id: left for line, left in facts.coming}  # 지금 오는 중인 주문
        incoming = {row.id: row.quantity for row in body.incoming}  # 새 단위로 확인한 수량
        if (active.keys() != incoming.keys() or len(incoming) != len(body.incoming)
            or any(row.seen_quantity not in (None, active[row.id]) for row in body.incoming)):
            raise AppError(409, "SET_INCOMING_CHANGED", "오는 중인 수량을 다시 확인해 주세요")
        answered = facts.product.sales_answer_qty is not None  # 직접 답한 판매량이 있는지
        if answered != (body.sales_qty is not None):  # 옛 단위의 판매량을 그대로 쓰면 절반만 주문하게 된다
            raise invalid("sales_qty", "직접 적은 판매량을 새 단위로 확인해 주세요")
        factor = body.factor(facts.set_candidate[1])  # 새 단위에서 한 건에 빠지는 수량
        event = add_count(db, me, today, product_id, body.shelf_qty, body.unshipped_qty, clock.now())
        facts.product.unit_price = body.unit_price  # 새 단위로 확인한 단가를 쓴다
        if answered:  # 기간은 그대로 두고 수량만 새 단위로 바꾼다
            settle(db, facts.product, ["sales_answer_qty", "sales_answer_days"])  # 옛 단위로 배운 값으로 되돌리지 못하게 한다
            facts.product.sales_answer_qty = body.sales_qty  # 새 단위로 확인한 판매량
        facts.product.box_size = BOX_SIZE_AFTER_UNIT_CHANGE  # 이전 단위로 박스 수를 맞추지 않는다
        db.flush()  # 센 기록 번호를 받아 새 단위의 기준으로 삼는다
        add_rule(db, me.workspace_id, product_id, body.unit, factor, count_id=event.id,
                 incoming={str(key): qty for key, qty in incoming.items()})
        for line, _ in facts.coming:  # 열어 둔 도착 화면의 옛 단위 수량을 받지 않게 번호를 올린다
            change_line(db, me, line, "unit")
        return set_result(db, me, today, product_id)  # 확인한 값으로 다시 계산한다

    return once(body, work)  # 모두 함께 쓰거나 하나도 쓰지 않는다
