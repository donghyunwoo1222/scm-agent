"""답한 값이 실제와 다르면 무엇을 물을지 정한다. 01 문서 8-1절.

저장된 것을 읽거나 바꾸지 않는다. 횟수와 날수는 실제 셀러에게 확인하지 않은 시작값이다 [임시].
"""

from collections.abc import Mapping, Sequence  # 이름표와 목록의 타입
from dataclasses import replace  # 한 칸만 바꿔 새로 만드는 도구
from datetime import date, timedelta  # 날짜와 날수
from fractions import Fraction  # 소수 오차가 없는 분수
from typing import Literal, NamedTuple  # 정해 둔 값, 이름 붙은 묶음

from app.calc.delivery import SATURDAY, DeliveryRule, arrival_date  # 도착일 계산
from app.calc.stock import ChannelSales, expected_stock  # 예상 재고

LONGEST_DAYS = 365  # 걸리는 날로 적을 수 있는 가장 긴 날수
GAP_DAYS = 2  # 알던 날보다 이만큼 늦거나 빠르면 묻는다
MONTH_DAYS = 30  # 한 달치
MONTH_FROM, MONTH_TO = 25, 35  # 이 사이면 한 달치로 본다
SALES_AFTER_DAYS = 5  # 두 번 센 날이 이만큼 떨어져야 판매량을 배운다
SALES_TIMES = 2  # 이만큼 배로 다를 때만 묻는다
SALES_LEAST = 10  # 예상과 실제 가운데 큰 쪽이 이보다 적으면 우연일 수 있어 묻지 않는다

# late 늦음, early 빨라짐, weekend 주말에도 옴, span 며칠치, sales 하루 판매량,
# missing 도착을 안 적은 것 같음(답을 저장하지 않는다)
AskKind = Literal["late", "early", "weekend", "span", "sales", "missing"]


class Trip(NamedTuple):
    """한 번에 다 온 주문 하나."""

    ordered: date  # 주문한 날
    arrived: date  # 온 날


class Ask(NamedTuple):
    """물을 것 하나."""

    kind: AskKind  # 무엇을 묻는지
    to: int | tuple[int, int] | None  # 바꿀 값. 날수이거나 판매량 (개수, 기간)


def counted_days(start: date, arrived: date, rule: DeliveryRule) -> int | None:
    """start부터 arrived까지 이 거래처의 방법으로 센 날수. 1년이 넘으면 None.

    안 온다던 주말에 온 것은 그다음 오는 날에 온 것으로 본다.
    """
    if (arrived - start).days > LONGEST_DAYS:
        return None
    # 도착일을 구하는 함수에 1일, 2일, 3일을 넣어 보고 처음으로 온 날에 닿는 날수를 고른다
    return next(
        days
        for days in range(1, LONGEST_DAYS + 1)
        if arrival_date(start, replace(rule, lead_days=days)) >= arrived
    )


def _is_early(days: int | None, rule: DeliveryRule) -> bool:
    """알던 날보다 많이 빨리 왔는지."""
    return days is not None and rule.lead_days - days >= GAP_DAYS


def trip_asks(before: Trip | None, now: Trip, rule: DeliveryRule) -> tuple[Ask, ...]:
    """방금 온 주문으로 물을 것. 앞에 있을수록 먼저 묻는다. before는 바로 앞에 배운 주문이다."""
    days = counted_days(now.ordered, now.arrived, rule)  # 이번에 걸린 날수
    if days is None:
        return ()
    asks = []
    due = arrival_date(now.ordered, rule)  # 지금 규칙으로 센 예정일
    # 주문한 날부터 세면, 30일째가 토요일이라 32일째에 온 것도 늦은 것이 된다. 예정일부터 센다
    if now.arrived > due and counted_days(due, now.arrived, rule) >= GAP_DAYS:
        asks.append(Ask("late", days))
    if not rule.delivers_weekend and now.arrived.weekday() >= SATURDAY:
        # 주말도 세면 같은 5일이 더 짧아진다. 실제로 기다린 달력 날수보다 짧게 두지 않는다 [임시]
        asks.append(Ask("weekend", max(rule.lead_days, (now.arrived - now.ordered).days)))
    last = before and counted_days(before.ordered, before.arrived, rule)  # 앞 주문의 날수
    if _is_early(days, rule) and _is_early(last, rule):  # 연속 두 번 빨랐으면 긴 쪽으로
        asks.append(Ask("early", max(days, last)))
    return tuple(asks)


def _is_month(spans: Sequence[Fraction | None]) -> bool:
    """주문한 상품의 절반 이상이 한 달치쯤인지. 모르는 상품은 아니라고 본다."""
    month = sum(span is not None and MONTH_FROM <= span <= MONTH_TO for span in spans)
    return month * 2 >= len(spans)


def span_ask(
    before: Sequence[Fraction | None] | None, now: Sequence[Fraction | None], span_days: int
) -> Ask | None:
    """연속 두 번 한 달치쯤 주문했으면 묻는다. before와 now는 상품마다 며칠치를 샀는지다."""
    if before is None or span_days >= MONTH_FROM:  # 이미 한 달치쯤 제안하고 있다
        return None
    return Ask("span", MONTH_DAYS) if _is_month(before) and _is_month(now) else None


def ran_out(counted: int, counted_on: date, daily: Fraction, arrived: Mapping[date, int]) -> bool:
    """센 뒤 마지막 도착 전에 예상 재고가 0이 되는 날이 있는지.

    그 뒤로는 온 물건이 없으므로, 다시 셌을 때 남아 있었으면 비었던 적이 없다.
    """
    return any(
        not expected_stock(
            counted, counted_on, counted_on + timedelta(n), [ChannelSales(daily)], arrived
        ).quantity
        for n in range(1, (max(arrived, default=counted_on) - counted_on).days)
    )


def sales_ask(
    counted: int, arrived: int, recounted: int, days: int, daily: Fraction, empty: bool = False
) -> Ask | None:
    """두 번 센 재고로 하루 판매량을 어림한다.

    arrived는 그 사이에 온 수량이고, empty는 그 사이에 다 팔려 비었을 수 있는지다.
    """
    if days < SALES_AFTER_DAYS or not counted or not recounted:  # 0개면 언제부터 비었는지 모른다
        return None
    sold = counted + arrived - recounted  # 그 사이에 나간 수량
    if max(daily * days, abs(sold)) < SALES_LEAST:
        return None
    if sold <= 0:  # 팔렸는데 줄지 않았다
        return Ask("missing", None)
    rate = Fraction(sold, days)  # 실제로 하루에 나간 수량
    if max(rate, daily) < SALES_TIMES * min(rate, daily):
        return None
    if empty and rate < daily:  # 팔 물건이 없던 날까지 나눠서 적게 보인 것일 수 있다
        return None
    if rate.denominator == 1:  # 나누어떨어지면 "하루 4개"로 적는다
        return Ask("sales", (rate.numerator, 1))
    return Ask("sales", (max(round(rate * MONTH_DAYS), 1), MONTH_DAYS))  # 아니면 한 달 개수로


def may_ask(matched: int, refused: int) -> bool:
    """지금 물어도 되는지. matched는 마지막으로 거절한 뒤 같은 일이 생긴 횟수(이번까지)다."""
    if refused == 0:
        return True
    return refused == 1 and matched >= 2  # 두 번 더 생기면 한 번만 다시 묻는다
