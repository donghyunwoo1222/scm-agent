"""14번 이슈의 정답 예시: 답한 값이 실제와 다르면 한 번 묻기. 01 문서 8-1절."""

from datetime import date, timedelta  # 날짜와 날수
from fractions import Fraction  # 소수 오차가 없는 분수

import pytest  # 테스트 도구

from app.calc.delivery import DeliveryRule, arrival_date, wait_days  # 도착일 계산
from app.calc.learn import (  # 시험할 규칙
    Ask,
    Trip,
    counted_days,
    may_ask,
    ran_out,
    sales_ask,
    span_ask,
    trip_asks,
)
from tests.calc.helpers import TODAY, calc  # 공통 조건

EVERY_DAY = DeliveryRule(5)  # 5일 걸리고 주말에도 오는 거래처 (N46)
WEEKDAYS = DeliveryRule(5, counts_weekends=False, delivers_weekend=False)  # 주말에 안 오는 곳 (N45)


def jan(day: int) -> date:
    """2027년 1월의 날짜."""
    return date(2027, 1, day)


def trip(arrived: date, ordered: date = TODAY) -> Trip:
    """따로 적지 않으면 12월 28일(월)에 주문했다."""
    return Trip(ordered, arrived)


# ----- 걸리는 날과 주말 -----


def test_n45_on_time():
    """N45: 달력으로는 7일이지만 주말을 빼면 5일이라 예정대로 온 것이다."""
    assert counted_days(TODAY, jan(4), WEEKDAYS) == 5
    assert trip_asks(None, trip(jan(4)), WEEKDAYS) == ()


def test_n46_late():
    """N46: 5일인데 8일 걸림 → 8일. "네"면 재주문점 110, 재고 50일 때 170개 그대로."""
    assert trip_asks(None, trip(jan(5)), EVERY_DAY) == (Ask("late", 8),)
    now = calc(rule=DeliveryRule(8))
    assert (calc().reorder_point, now.reorder_point, now.order_qty) == (80, 110, 170)
    assert (calc(stock=100).due, calc(stock=100, rule=DeliveryRule(8)).order_qty) == (False, 150)


def test_n47_one_day_late():
    """N47: 하루 늦은 것은 묻지 않는다. 이틀 늦으면 묻는다."""
    assert counted_days(TODAY, jan(3), EVERY_DAY) == 6
    assert trip_asks(None, trip(jan(3)), EVERY_DAY) == ()
    assert trip_asks(None, trip(jan(4)), EVERY_DAY) == (Ask("late", 7),)


def test_n48_early_twice():
    """N48: 3일 만에 오면 묻지 않고, 이어서 2일 만에 오면 긴 쪽인 3일을 묻는다."""
    three, two = trip(date(2026, 12, 31)), trip(date(2026, 12, 30))
    assert trip_asks(None, three, EVERY_DAY) == ()
    assert trip_asks(three, two, EVERY_DAY) == (Ask("early", 3),)
    assert trip_asks(trip(jan(2)), two, EVERY_DAY) == ()  # 앞이 예정대로 왔으면 처음부터 다시 센다


def test_n50_weekend():
    """N50: 안 온다던 토요일(5일째)에 왔다. 주말만 묻고 날수는 5일 그대로다."""
    assert trip_asks(None, trip(jan(2)), WEEKDAYS) == (Ask("weekend", 5),)
    assert trip_asks(None, trip(jan(2)), EVERY_DAY) == ()  # 주말에도 온다고 알고 있었다


def test_weekend_keeps_the_real_days():
    """[임시] 주말만 바꾸면 재주문점이 80으로 내려가 품절에 가까워진다. 달력 8일로 센다."""
    friday = date(2026, 12, 25)
    assert trip_asks(None, trip(jan(2), friday), WEEKDAYS) == (Ask("weekend", 8),)
    points = [calc(rule=rule).reorder_point for rule in (WEEKDAYS, EVERY_DAY, DeliveryRule(8))]
    assert points == [100, 80, 110]


def test_late_comes_before_weekend():
    """늦은 날과 주말이 겹치면 늦은 날이 먼저다. 안 온다던 토요일은 월요일에 온 것으로 센다."""
    asks = trip_asks(None, trip(jan(9)), WEEKDAYS)  # 1월 9일은 토요일
    assert asks == (Ask("late", 10), Ask("weekend", 12))


def test_n86_late_is_counted_from_the_due_day():
    """N86 거래처(30일)는 주말에 밀려 32일에 오는 것이 예정대로다. 늦은 날은 예정일부터 센다."""
    rule = DeliveryRule(30, counts_weekends=True, delivers_weekend=False)
    ordered = date(2026, 12, 31)
    assert arrival_date(ordered, rule) == date(2027, 2, 1)
    assert trip_asks(None, trip(date(2027, 2, 1), ordered), rule) == ()
    assert trip_asks(None, trip(date(2027, 2, 2), ordered), rule) == ()  # 하루 늦음
    assert trip_asks(None, trip(date(2027, 2, 3), ordered), rule) == (Ask("late", 34),)


def test_n87_count_the_same_way():
    """N87: 주말을 빼고 8일인 곳에 15일 만에 왔다 → 11일. 주말을 빼고 세어 달력으로 15일이다."""
    rule = DeliveryRule(8, counts_weekends=False, delivers_weekend=False)
    assert trip_asks(None, trip(jan(12)), rule) == (Ask("late", 11),)
    assert wait_days(TODAY, DeliveryRule(11, False, False)) == 15
    assert wait_days(TODAY, DeliveryRule(11, True, False)) == 11  # 세는 방법이 바뀌면 품절된다


def test_more_than_a_year_is_not_learned():
    """연도를 잘못 적은 것처럼 1년이 넘으면 배우지 않는다."""
    assert counted_days(TODAY, date(2027, 12, 28), EVERY_DAY) == 365
    assert counted_days(TODAY, date(2027, 12, 29), EVERY_DAY) is None
    assert trip_asks(None, trip(date(2028, 1, 1)), WEEKDAYS) == ()


# ----- 며칠치 -----


def days(*ordered: int) -> list[Fraction]:
    """하루 10개, 2주치 170개를 제안했을 때 주문한 수량이 며칠치인지."""
    return [14 + Fraction(qty - 170, 10) for qty in ordered]


def test_n51_a_month_twice():
    """N51: 330개와 300개는 30일치와 27일치 → 한 달치(30일)."""
    assert (days(330), days(300)) == ([30], [27])
    assert span_ask(None, days(330), 14) is None
    assert span_ask(days(330), days(300), 14) == Ask("span", 30)
    assert span_ask(days(330), days(300), 25) is None  # 이미 한 달치쯤이다


def test_n52_rounded_to_a_box():
    """N52: 두 번 모두 180개면 15일치라 묻지 않는다."""
    assert days(180) == [15]
    assert span_ask(days(180), days(180), 14) is None


def test_n53_less_than_half():
    """N53: 3개 가운데 1개만 한 달치면 묻지 않는다. 절반이면 묻는다."""
    one = days(330, 170, 170)
    assert span_ask(one, one, 14) is None
    half = [*days(330), None]  # 제안 없이 적은 줄은 며칠치인지 모른다
    assert span_ask(half, half, 14) == Ask("span", 30)
    assert span_ask([*half, None], [*half, None], 14) is None


# ----- 하루 판매량 -----


def test_n75_counted_again():
    """N75: 50개에서 5일 뒤 30개 → 하루 4개. 그 사이 20개가 왔으면 하루 8개라 묻지 않는다."""
    ten = Fraction(10)
    assert sales_ask(50, 0, 30, 5, ten) == Ask("sales", (4, 1))
    assert sales_ask(50, 20, 30, 5, ten) is None
    assert sales_ask(50, 0, 30, 4, ten) is None  # 5일이 안 됐다
    assert calc(daily=Fraction(4), stock=30).order_qty == 58  # "네" 뒤
    assert calc(stock=30).order_qty == 170  # 전 값


@pytest.mark.parametrize(
    ("counted", "recounted", "daily", "expected"),
    [
        (50, 0, 10, None),  # 다시 센 재고가 0개면 언제 떨어졌는지 모른다
        (0, 0, 10, None),
        (0, 20, 10, None),  # 앞에 센 재고가 0개면 배우지 않는다
        (50, 25, 10, Ask("sales", (5, 1))),  # 꼭 2배
        (50, 24, 10, None),  # 5.2개라 2배가 안 된다
        (200, 100, 10, Ask("sales", (20, 1))),  # 더 많이 팔려도 묻는다
        (50, 42, 10, Ask("sales", (48, 30))),  # 하루 1.6개는 한 달 48개로 적는다
        (50, 50, 10, Ask("missing", None)),  # 하나도 안 팔렸으면 도착을 안 적은 것이다
        (50, 90, 10, Ask("missing", None)),
        (9, 1, 1, None),  # [임시] 8개와 5개. 10개도 안 되면 우연히도 2배가 된다
        (5, 5, 1, None),
        (30, 10, 0, Ask("sales", (4, 1))),  # 안 팔린다고 했는데 20개가 나갔다
    ],
)
def test_sales_edges(counted, recounted, daily, expected):
    """판매량을 배우지 않는 경우와 저장하는 모양."""
    assert sales_ask(counted, 0, recounted, 5, Fraction(daily)) == expected


@pytest.mark.parametrize(
    ("counted", "days", "arrived", "expected"),
    [
        (50, 5, {}, False),  # N75: 전날까지 10개가 남는다. 센 날의 0개는 보지 않는다
        (50, 6, {}, True),  # 5일째 0개
        (50, 25, {18: 170}, True),  # 5일째부터 18일째까지 비었다
        (50, 8, {4: 40}, False),  # 비기 전에 왔다. 7일째 20개
        (50, 8, {0: 40}, False),  # 센 뒤 그날 온 것도 넣는다
    ],
)
def test_ran_out_between_counts(counted, days, arrived, expected):
    """두 번 센 사이에 하루 10개로 예상 재고가 0이 되는 날이 있는지."""
    start = date(2026, 12, 28)
    came = {start + timedelta(n): qty for n, qty in arrived.items()}
    assert ran_out(counted, start, start + timedelta(days), Fraction(10), came) == expected


def test_empty_days_only_stop_lower_sales():
    """비었을 수 있으면 낮추는 질문만 하지 않는다. 더 많이 팔린 것과 안 적은 도착은 그대로 묻는다."""
    ten = Fraction(10)
    assert sales_ask(50, 170, 100, 25, ten, True) is None
    assert sales_ask(50, 170, 100, 25, ten, False) == Ask("sales", (144, 30))
    assert sales_ask(200, 0, 40, 8, ten, True) == Ask("sales", (20, 1))
    assert sales_ask(50, 0, 60, 8, ten, True) == Ask("missing", None)


def test_sales_is_at_least_one_a_month():
    """아주 천천히 팔려도 0개로 저장하지 않는다."""
    assert sales_ask(50, 0, 49, 100, Fraction(10)) == Ask("sales", (1, 30))


# ----- 거절한 뒤 -----


def test_n54_ask_once_more():
    """N54: 거절한 뒤 같은 일이 한 번이면 묻지 않고, 두 번이면 한 번만 다시 묻는다."""
    assert may_ask(matched=1, refused=0)
    assert not may_ask(matched=1, refused=1)
    assert may_ask(matched=2, refused=1)
    assert may_ask(matched=3, refused=1)  # 다시 물은 것에 답하지 않았으면 다음에 또 묻는다
    assert not may_ask(matched=9, refused=2)  # 또 거절했으면 끝이다
