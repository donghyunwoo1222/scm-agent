"""언제 몇 개를 주문할지 계산한다. 01 문서 7절.

분수로 계산하고 마지막에 한 번만 올린다. 중간에 소수로 줄이면 110개가 111개가 된다.
"""

from dataclasses import dataclass  # 값을 묶는 도구
from datetime import date, timedelta  # 날짜와 날수
from fractions import Fraction  # 소수 오차가 없는 분수
from math import ceil  # 올림
from typing import Literal, NamedTuple  # 정해 둔 값, 이름 붙은 묶음

from app.calc.delivery import DeliveryRule, arrival_date, wait_days  # 도착일 계산

DailySource = Literal["assumed", "measured"]  # 하루 판매량이 가정값인지 실측인지
LineKind = Literal["until_arrival", "after_arrival", "safety", "stock", "box"]  # 계산 보기 줄의 종류


@dataclass(frozen=True)
class SuggestInput:
    """계산에 넣는 값."""

    today: date  # 한국 시간으로 오늘
    stock: Fraction | int  # 예상 재고
    daily: Fraction  # 하루 판매량
    rule: DeliveryRule  # 거래처 물건이 오는 규칙
    span_days: int = 14  # 한 번에 며칠치를 사는지
    safety_days: int = 3  # 늦게 올 때를 위한 여유 일수
    unit_price: int | None = None  # 단가. 모르면 None
    box_size: int | None = None  # 한 박스에 몇 개. 낱개로 사면 None
    daily_source: DailySource = "assumed"  # 하루 판매량의 출처
    data_as_of: date | None = None  # 자료 기준일

    def __post_init__(self) -> None:
        """말이 안 되는 값을 막는다."""
        if self.stock < 0 or self.daily < 0 or self.span_days < 1 or self.safety_days < 0:
            raise ValueError("재고, 판매량, 날수는 0보다 작을 수 없어요")
        if self.unit_price is not None and self.unit_price < 0:
            raise ValueError("단가는 0원보다 작을 수 없어요")
        if self.box_size is not None and self.box_size < 1:
            raise ValueError("한 박스는 1개 이상이어야 해요")


class Line(NamedTuple):
    """계산 보기의 한 줄. 화면이 문장으로 바꿔 보여 준다."""

    kind: LineKind  # 무엇인지
    days: int | None  # 며칠치인지. 날수가 없는 줄은 None
    qty: int  # 더하거나(양수) 빼는(음수) 수량


@dataclass(frozen=True)
class Suggestion:
    """계산 결과."""

    due: bool  # 지금 주문할 때인지
    suggested_qty: int  # 제안 수량. 주문할 때가 아니어도 구해 둔다
    order_qty: int  # 박스에 맞춘 실제 주문 수량
    amount: int | None  # 예상 금액. 단가를 모르면 None
    reorder_point: Fraction  # 이 수량까지 줄면 주문할 때
    arrival_on: date  # 오늘 주문하면 오는 날
    stock_on_arrival: Fraction  # 그날 남아 있을 재고
    empty_days_if_ordered: int  # 오늘 주문해도 팔 물건이 없는 날수
    lines: tuple[Line, ...]  # 계산 보기
    daily_source: DailySource  # 하루 판매량의 출처
    data_as_of: date | None  # 자료 기준일


def reorder_point(today: date, daily: Fraction, rule: DeliveryRule, safety_days: int) -> Fraction:
    """주문해야 하는 선. 재고를 아직 모를 때도 구할 수 있다."""
    # 오늘 안 하면 내일 주문하게 되므로 둘 중 오래 걸리는 쪽으로 본다
    longest = max(wait_days(day, rule) for day in (today, today + timedelta(days=1)))
    return daily * (longest + safety_days)  # 예) 하루 10개 × (5일 + 여유 3일) = 80개


def suggest(i: SuggestInput) -> Suggestion:
    """언제 몇 개를 주문할지 계산한다."""
    arrival_on = arrival_date(i.today, i.rule)  # 오늘 주문하면 오는 날
    wait = (arrival_on - i.today).days  # 기다리는 날수
    point = reorder_point(i.today, i.daily, i.rule, i.safety_days)  # 주문해야 하는 선

    left = Fraction(i.stock)  # 하루씩 팔고 남는 수량
    empty_days = 0  # 팔 물건이 없는 날수
    for _ in range(wait if i.daily else 0):  # 안 팔리는 상품은 줄지 않으니 셀 것이 없다
        empty_days += left == 0  # 아침에 물건이 없으면 비는 날이다
        left = max(left - i.daily, Fraction(0))  # 있는 만큼만 팔린다

    # 온 뒤에 필요한 양에서 그날 남아 있을 재고를 뺀다
    need = i.daily * (i.span_days + i.safety_days) - left
    qty = max(ceil(need), 0)  # 올림은 여기서 한 번만 한다
    box = i.box_size or 1  # 낱개로 사면 1개짜리 박스로 본다
    order_qty = ceil(Fraction(qty, box)) * box  # 박스에 맞춰 늘 올린다
    return Suggestion(
        due=qty > 0 and i.stock <= point,  # 살 것이 있고 선까지 줄었을 때
        suggested_qty=qty,
        order_qty=order_qty,
        amount=None if i.unit_price is None else order_qty * i.unit_price,
        reorder_point=point,
        arrival_on=arrival_on,
        stock_on_arrival=left,
        empty_days_if_ordered=empty_days,
        lines=_lines(i, wait, qty, order_qty),
        daily_source=i.daily_source,
        data_as_of=i.data_as_of,
    )


def _lines(i: SuggestInput, wait: int, qty: int, order_qty: int) -> tuple[Line, ...]:
    """왜 이 수량인지 보여 주는 줄. 모두 더하면 주문 수량이 된다."""
    if qty == 0:  # 주문할 것이 없으면
        return ()  # 보여 줄 이유도 없다
    before, after = [], []  # 여유분보다 위와 아래에 보여 줄 줄
    if i.stock >= i.daily * wait:  # 물건이 올 때까지 재고가 버티면
        before = [Line("until_arrival", wait, round(i.daily * wait))]  # 오는 동안 팔 것
        after = [Line("stock", None, -round(i.stock))]  # 지금 있는 재고
    before.append(Line("after_arrival", i.span_days, round(i.daily * i.span_days)))  # 온 뒤 팔 것
    # 줄마다 정수로 보여 주느라 어긋난 1~2개는 여유분에서 맞춘다
    safety = Line("safety", i.safety_days, qty - sum(line.qty for line in before + after))
    if order_qty > qty:  # 박스에 맞춰 늘었으면
        after.append(Line("box", None, order_qty - qty))  # 늘어난 만큼 적는다
    return (*before, safety, *after)
