"""11번 이슈의 정답 예시: 쇼핑몰 자료로 하루 판매량 구하기. 01 문서 7-1절."""

from datetime import timedelta  # 며칠 앞뒤 날짜
from fractions import Fraction  # 소수 오차가 없는 분수

import pytest  # 테스트 도구

from app.calc.sales import by_place, daily_sales, stockout_days, total_daily  # 시험할 계산
from app.calc.stock import ChannelSales, expected_stock  # 재고 계산
from tests.calc.helpers import TODAY, calc  # 공통 조건

TEN = Fraction(10)  # 하루 10개


def days_ago(n: int):
    """오늘보다 n일 앞선 날."""
    return TODAY - timedelta(days=n)


def sold_from(start: int, *quantities: int):
    """start일 전부터 하루씩 판매를 적는다. 예) sold_from(2, 5, 0) = 그제 5개, 어제 0개."""
    return {days_ago(start - i): qty for i, qty in enumerate(quantities)}


MONTH = sold_from(30, *[10] * 30)  # 지난 30일 동안 매일 10개


def test_n4_fourteen_days_is_measured():
    """N4: 14일 동안 140개 → 답한 7개가 아니라 실제 10개."""
    r = daily_sales(sold_from(14, *[10] * 14), Fraction(7))
    assert r == (10, "measured", 14, days_ago(1))


def test_n5_thirteen_days_keeps_answer():
    """N5: 13일 동안 260개 → 아직 답한 10개를 쓴다."""
    r = daily_sales(sold_from(13, *[20] * 13), TEN)
    assert (r.per_day, r.basis) == (10, "answered")


def test_n8_sales_before_count():
    """N8: 오늘 센 50개에서 지난 30일 판매를 빼지 않는다."""
    r = daily_sales(MONTH, None, stockout_days(50, TODAY, days_ago(1), [MONTH], {}))
    stock = expected_stock(50, TODAY, TODAY, [ChannelSales(r.per_day, MONTH)])
    assert (stock.quantity, r.per_day) == (50, 10)


def test_n10_days_without_data():
    """N10: 5일 전 100개, 자료는 어제 하루뿐 → 재고 50, 제안 170개."""
    sold = sold_from(1, 10)
    r = daily_sales(sold, TEN)
    stock = expected_stock(100, days_ago(5), TODAY, [ChannelSales(r.per_day, sold)])
    assert (stock.quantity, r.basis) == (50, "answered")
    assert calc(stock=stock.quantity, daily=r.per_day).suggested_qty == 170


def test_n12_slow_days_are_not_stockouts():
    """N12: 14일 중 7일만 팔려 140개 → 안 팔린 날도 나눠 10개."""
    sold = sold_from(14, *[20, 0] * 7)
    r = daily_sales(sold, None, stockout_days(500, days_ago(15), days_ago(1), [sold], {}))
    assert (r.per_day, r.basis) == (10, "measured")


def test_n56_two_channels():
    """N56: 두 곳에서 30일에 300개씩 → 하루 20개, 340개."""
    total = total_daily([daily_sales(MONTH, None), daily_sales(MONTH, None)])
    assert total == 20
    assert calc(daily=total).suggested_qty == 340


@pytest.mark.parametrize(
    ("answered", "basis", "daily", "qty"), [(TEN, "answered", 20, 340), (None, "missing", 10, 170)]
)
def test_n57_one_file_missing(answered, basis, daily, qty):
    """N57: 쿠팡 파일이 없으면 답한 값을 더하고, 답도 없으면 빼고 계산한다."""
    coupang = daily_sales({}, answered)
    assert (coupang.basis, coupang.last_on) == (basis, None)
    total = total_daily([daily_sales(MONTH, None), coupang])
    assert total == daily
    assert calc(daily=total).suggested_qty == qty


def test_n58_shorter_file():
    """N58: 쿠팡 자료가 20일뿐이면 20일로 나눈다."""
    coupang = daily_sales(sold_from(20, *[10] * 20), None)
    assert (coupang.per_day, coupang.days) == (10, 20)
    total = total_daily([daily_sales(MONTH, None), coupang])
    assert (total, calc(daily=total).suggested_qty) == (20, 340)


def test_n62_stockout_days_are_left_out():
    """N62: 20일에 200개 팔고 10일 품절 → 6.7개가 아니라 10개, 170개."""
    sold = sold_from(30, *[10] * 20, *[0] * 10)
    out = stockout_days(200, days_ago(31), days_ago(1), [sold], {})
    assert out == {days_ago(n) for n in range(1, 11)}  # 마지막 10일
    r = daily_sales(sold, None, out)
    assert (r.per_day, r.basis, r.days) == (10, "measured", 20)
    assert calc(stock=0, daily=r.per_day).suggested_qty == 170


@pytest.mark.parametrize("last_ten", [[1] * 10, [0] * 9 + [10]])
def test_n63_sold_while_stock_says_zero(last_ten):
    """N63: 재고가 0이라는 기간에 팔렸으면 하루도 빼지 않는다 → 7개, 119개."""
    sold = sold_from(30, *[10] * 20, *last_ten)
    out = stockout_days(200, days_ago(31), days_ago(1), [sold], {})
    assert out == set()
    r = daily_sales(sold, None, out)
    assert (r.per_day, calc(stock=0, daily=r.per_day).suggested_qty) == (7, 119)
    stock = expected_stock(200, days_ago(31), days_ago(1), [ChannelSales(r.per_day, sold)])
    assert stock.mismatch  # "한 번 세어 주세요"


def test_n64_month_of_stockout():
    """N64: 30일 내내 품절이면 품절 전 7일의 판매량 → 10개, 170개."""
    sold = sold_from(37, *[10] * 7, *[0] * 30)
    r = daily_sales(sold, None, stockout_days(70, days_ago(38), days_ago(1), [sold], {}))
    assert r == (10, "before_stockout", 7, days_ago(1))
    assert calc(stock=0, daily=r.per_day).suggested_qty == 170


def test_before_stockout_uses_thirty_days():
    """품절 직전 30일이 10일은 4개, 20일은 10개면 240 ÷ 30 = 8개. 마지막 7일만 보면 10개가 된다."""
    sold = sold_from(60, *[4] * 10, *[10] * 20, *[0] * 30)
    r = daily_sales(sold, None, frozenset(days_ago(n) for n in range(1, 31)))
    assert r == (8, "before_stockout", 30, days_ago(1))
    # 다시 들어와 3일 팔았어도 품절 전 평균을 쓴다. 3일만으로는 7일이 안 된다
    again = sold_from(63, *[4] * 10, *[10] * 20, *[0] * 30, *[30] * 3)
    r = daily_sales(again, None, frozenset(days_ago(n) for n in range(4, 34)))
    assert r == (8, "before_stockout", 30, days_ago(1))


def test_n81_each_channel_has_its_own_last_day():
    """N81: 쿠팡 자료가 10일 전까지 → 재고 100, 하루 20개, 340개."""
    old = sold_from(39, *[10] * 30)  # 39일 전부터 10일 전까지
    channels = [daily_sales(MONTH, None), daily_sales(old, None)]
    assert [c.last_on for c in channels] == [days_ago(1), days_ago(10)]
    sales = [ChannelSales(c.per_day, s) for c, s in zip(channels, (MONTH, old), strict=True)]
    stock = expected_stock(300, days_ago(10), TODAY, sales).quantity
    total = total_daily(channels)
    assert (stock, total) == (100, 20)
    assert calc(stock=stock, daily=total).suggested_qty == 340


def test_n82_each_channel_has_its_own_days():
    """N82: 240개 ÷ 30일 + 200개 ÷ 20일 = 18개."""
    smart = daily_sales(sold_from(30, *[4] * 10, *[10] * 20), None)
    coupang = daily_sales(sold_from(20, *[10] * 20), None)
    assert (smart.per_day, coupang.per_day) == (8, 10)
    assert total_daily([smart, coupang]) == 18


@pytest.mark.parametrize(("answered", "basis"), [(None, "ask"), (TEN, "answered")])
@pytest.mark.parametrize(
    ("before", "empty"),
    [([10] * 6, 30), ([50], 13)],  # 품절 전 기록이 6일뿐 / 첫날 50개 뒤 13일 품절
)
def test_too_few_days_before_stockout(before, empty, answered, basis):
    """품절 전 기록이 7일이 안 되면 답한 값을 쓰고, 없으면 묻는다. 50개로 보면 850개를 권한다."""
    start = len(before) + empty  # 자료의 첫날
    sold = sold_from(start, *before, *[0] * empty)
    out = stockout_days(sum(before), days_ago(start + 1), days_ago(1), [sold], {})
    assert len(out) == empty
    r = daily_sales(sold, answered, out)
    assert (r.per_day, r.basis) == (answered, basis)
    # 한 곳이라도 물어봐야 하면 합계도 모른다
    assert total_daily([daily_sales(MONTH, None), r]) == (answered and 20)


def test_stockout_days_count_toward_fourteen():
    """품절한 날도 넣어 14일을 센다. 7일 팔고 7일 품절이면 답한 값으로 돌아가지 않는다."""
    sold = sold_from(14, *[10] * 7, *[0] * 7)
    r = daily_sales(sold, Fraction(3), stockout_days(70, days_ago(15), days_ago(1), [sold], {}))
    assert (r.per_day, r.basis, r.days) == (10, "measured", 7)


def test_few_days_without_answer():
    """답도 없고 5일뿐이면 그 평균을 쓰고 '자료가 5일뿐'이라고 알린다."""
    assert daily_sales(sold_from(5, 1, 2, 3, 4, 6), None) == (
        Fraction(16, 5),
        "few_days",
        5,
        days_ago(1),
    )


def test_days_before_first_sale_are_left_out():
    """첫 판매일 이전은 세지 않는다. 13일만 남으면 아직 답한 값이다."""
    sold = sold_from(20, *[0] * 7, *[10] * 13)
    assert daily_sales(sold, None)[:3] == (10, "few_days", 13)
    assert daily_sales(sold, Fraction(7)).basis == "answered"


def test_never_sold_is_not_zero():
    """한 번도 안 팔렸으면 첫 판매일이 없다. 하루 0개가 아니라 자료 없음이다."""
    r = daily_sales(sold_from(30, *[0] * 30), None)
    assert r == (None, "missing", 0, days_ago(1))
    assert total_daily([r]) is None  # 모두 자료 없음이면 합계도 모른다


def test_only_last_thirty_days():
    """마지막 확보일부터 30일만 본다. 그보다 앞선 날은 평균에도 14일에도 넣지 않는다."""
    assert daily_sales(sold_from(31, 310, *[10] * 30), None)[:3] == (10, "measured", 30)
    gap = {**sold_from(60, *[10] * 20), **sold_from(5, *[10] * 5)}  # 옛 20일과 최근 5일
    assert daily_sales(gap, Fraction(7)).basis == "answered"


def test_stockout_stops_at_missing_day():
    """한 곳이라도 자료가 없는 날부터는 추측이라 품절로 보지 않는다."""
    smart = sold_from(5, 10, 0, 0, 0, 0)  # 첫날 다 팔고 4일 동안 0개
    coupang = sold_from(5, 0, 0, 0)  # 쿠팡은 앞의 3일만 있다
    out = stockout_days(10, days_ago(6), days_ago(1), [smart, coupang], {})
    assert out == {days_ago(4), days_ago(3)}
    # 자료가 끊긴 날이라도 0개라던 재고에서 팔렸으면 앞 기간도 믿지 않는다
    smart[days_ago(2)] = 3
    assert stockout_days(10, days_ago(6), days_ago(1), [smart, coupang], {}) == set()


def test_arrival_day_is_not_stockout():
    """물건이 온 날은 품절이 아니고, 온 것 안에서 팔린 것은 재고가 틀린 것이 아니다."""
    sold = sold_from(5, 10, 0, 8, 2, 0)  # 첫날 다 팔림, 3일 전에 10개가 와서 8개, 2개 팔림
    out = stockout_days(10, days_ago(6), days_ago(1), [sold], {days_ago(3): 10})
    assert out == {days_ago(4), days_ago(1)}
    # 온 10개보다 많은 12개가 팔렸으면 그 앞의 0개도 틀린 것이다
    sold = sold_from(5, 10, 0, 12, 0, 0)
    assert stockout_days(10, days_ago(6), days_ago(1), [sold], {days_ago(3): 10}) == set()


def test_arrival_on_count_day():
    """센 날에 온 물건도 재고에 넣는다. 0개를 세고 그날 10개가 오면 다음 날은 품절이 아니다."""
    sold = sold_from(3, 0, 10, 0)
    out = stockout_days(0, days_ago(4), days_ago(1), [sold], {days_ago(4): 10})
    assert out == {days_ago(1)}


@pytest.mark.parametrize(
    ("answered", "sold", "bases", "daily", "qty"),
    [
        (20, {"smartstore": MONTH, "coupang": {}}, "measured answered", 20, 340),  # N107
        (20, {"smartstore": MONTH, "coupang": {}, "other": {}}, "measured answered answered", 20, 340),
        (20, {"smartstore": MONTH}, "measured", 10, 170),  # 쿠팡에서 안 판다
        (8, {"smartstore": MONTH, "coupang": {}}, "measured missing", 10, 170),
        (10, {"smartstore": MONTH, "coupang": {}}, "measured missing", 10, 170),
        (None, {"smartstore": MONTH, "coupang": {}}, "measured missing", 10, 170),  # N57
        (20, {"smartstore": MONTH, "coupang": MONTH}, "measured measured", 20, 340),  # N56
        (
            20,
            {"smartstore": sold_from(5, *[10] * 5), "coupang": sold_from(5, *[12] * 5)},
            "answered answered",
            20,
            340,
        ),
        (0, {"smartstore": sold_from(1, 10)}, "answered", 0, 0),  # 0개라는 답도 답이다
    ],
)
def test_n107_answer_is_the_total_of_all_places(answered, sold, bases, daily, qty):
    """N107: 답한 값은 모든 곳의 합이다. 아는 곳을 뺀 나머지만 모르는 곳에 준다."""
    places = by_place(sold, None if answered is None else Fraction(answered))
    assert [place.basis for place in places.values()] == bases.split()
    total = total_daily(places.values())
    assert total == daily
    assert calc(stock=50, daily=total).suggested_qty == qty


def test_answer_covers_a_known_part():
    """20개라고 답했고 스마트스토어가 18개면 쿠팡은 2개다. 합은 늘 20개다."""
    places = by_place({"smartstore": sold_from(30, *[18] * 30), "coupang": {}}, Fraction(20))
    assert [place.per_day for place in places.values()] == [18, 2]
