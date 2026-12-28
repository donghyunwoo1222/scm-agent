"""4번 이슈의 정답 예시: 도착일, 오는 물건, 도착 전 품절."""

import random  # 무작위 값 (시드를 고정해 늘 같은 값이 나온다)
from datetime import date, timedelta  # 날짜와 날수
from fractions import Fraction  # 소수 오차가 없는 분수

import pytest  # 테스트 도구

from app.calc.delivery import DeliveryRule, arrival_date, wait_days  # 도착일 계산
from tests.calc.helpers import TODAY, calc  # 공통 조건

FRIDAY = date(2027, 1, 8)  # 금요일


def after(n: int) -> date:
    """오늘부터 n일 뒤."""
    return TODAY + timedelta(days=n)


def weekdays_only(lead_days: int, closed: set[date] | None = None) -> DeliveryRule:
    """주말에 안 오고 주말을 빼고 세는 거래처."""
    return DeliveryRule(lead_days, False, False, frozenset(closed or ()))


def closed_for(first: int, days: int) -> DeliveryRule:
    """주말에도 오지만 first일 뒤부터 days일 동안 쉬는 5일 거래처."""
    return DeliveryRule(5, closed=frozenset(after(first + n) for n in range(days)))


# ----- 도착일 세기 -----


def test_n27_weekend_is_skipped():
    """N27: 2일 걸리고 주말에 안 오는 거래처에 금요일 주문 → 화요일(4일)."""
    assert arrival_date(FRIDAY, weekdays_only(2)) == date(2027, 1, 12)
    assert wait_days(FRIDAY, weekdays_only(2)) == 4


def test_n31_holiday_and_weekend_overlap():
    """N31: 쉬는 날과 겹친 주말은 한 번만 뺀다 → 2월 15일(11일)."""
    rule = weekdays_only(5, {date(2027, 2, day) for day in (6, 7, 8, 9)})
    assert arrival_date(date(2027, 2, 4), rule) == date(2027, 2, 15)
    assert wait_days(date(2027, 2, 4), rule) == 11


def test_n85_n86_calendar_days():
    """N85, N86: 주말까지 넣은 30일. 그날이 주말이면 다음에 오는 날로 미룬다."""
    rule = DeliveryRule(30, counts_weekends=True, delivers_weekend=False)
    assert arrival_date(date(2026, 12, 28), rule) == date(2027, 1, 27)
    assert wait_days(date(2026, 12, 28), rule) == 30
    assert calc(rule=rule).reorder_point == 330  # 주말을 또 더하면 450이 된다
    assert arrival_date(date(2026, 12, 31), rule) == date(2027, 2, 1)
    assert wait_days(date(2026, 12, 31), rule) == 32


def test_n95_calendar_days_with_closure():
    """N95: 달력으로 세는 거래처도 적어 둔 쉬는 날은 뺀다 → 1월 29일(32일)."""
    closed = frozenset({date(2027, 1, 27), date(2027, 1, 28)})
    rule = DeliveryRule(30, True, False, closed)
    assert arrival_date(date(2026, 12, 28), rule) == date(2027, 1, 29)
    assert wait_days(date(2026, 12, 28), rule) == 32


def test_eleven_weekdays_is_not_calendar_days():
    """주말을 빼고 세는 거래처에 11일을 넣으면 15일 뒤에 온다. 날수만 보고 판단하지 않는다."""
    assert wait_days(date(2026, 12, 28), weekdays_only(11)) == 15


# ----- 쉬는 날이 있을 때 -----


@pytest.mark.parametrize(
    ("rule", "stock", "due", "point", "qty"),
    [
        (closed_for(14, 3), 90, False, 80, 130),  # N28: 아직 먼 휴무는 영향이 없다
        (closed_for(6, 3), 81, True, 110, 139),  # N29: 내일 주문하면 8일 걸린다
        (closed_for(5, 3), 90, True, 110, 160),  # N30: 오늘 주문해도 8일 걸린다
    ],
)
def test_n28_n29_n30_closures(rule, stock, due, point, qty):
    """N28~N30: 거래처가 쉬는 날."""
    r = calc(rule=rule, stock=stock)
    assert (r.due, r.reorder_point, r.suggested_qty) == (due, point, qty)


def test_n55_friday():
    """N55: 금요일, 2일 거래처, 재고 65 → 재주문점 70, 145개."""
    r = calc(today=FRIDAY, rule=weekdays_only(2), stock=65)
    assert (r.due, r.reorder_point, r.suggested_qty) == (True, 70, 145)


# ----- 오는 물건이 있을 때 -----


def test_n13_goods_come_too_late():
    """N13: 재고 10, 200개가 10일 뒤 → 비는 날을 채울 50개만 제안하고 4일은 못 막는다."""
    r = calc(stock=10, incoming=((after(10), 200),))
    assert (r.due, r.suggested_qty, r.empty_days_if_ordered) == (True, 50, 4)
    assert r.shortage == (after(10), 200, 9)  # 주문하지 않으면 9일 빈다


@pytest.mark.parametrize(
    ("incoming", "qty"),
    [
        ([(10, 40)], 130),  # N39: 새 주문 뒤에 오는 40개를 뺀다
        ([(3, 30)], 160),  # N40: 새 주문보다 먼저 오면 도착일 재고에 들어간다
        ([(3, 20), (30, 50)], 170),  # N41: 버틸 기간보다 늦게 오는 것은 빼지 않는다
        ([(3, 20), (30, 60)], 170),  # N42: 그 60개를 세면 제안이 사라진다
        ([(3, 20), (22, 50)], 170),  # N43: 기본은 120개지만 5일이 비어 170개
        ([(3, 20), (23, 50)], 170),  # N43: 23일 뒤 것은 버틸 기간 밖
        ([(0, 50)], 160),  # 오늘 올 물건은 내일부터 팔 수 있다
    ],
)
def test_n39_to_n43_incoming(incoming, qty):
    """N39~N43: 재고 10개에 오는 물건이 있을 때."""
    r = calc(stock=10, incoming=tuple((after(n), amount) for n, amount in incoming))
    assert (r.due, r.suggested_qty) == (True, qty)


@pytest.mark.parametrize(("stock", "due"), [(80, True), (81, False)])
def test_n88_long_wait(stock, due):
    """N88: 170개가 22일 뒤에 와도 그 전에 14일쯤 비므로 140개를 제안한다. 81개면 기다린다."""
    r = calc(stock=stock, incoming=((after(22), 170),))
    assert r.due == due
    if due:
        assert (r.suggested_qty, r.shortage.empty_days, r.empty_days_if_ordered) == (140, 14, 0)


def test_no_warning_without_empty_day():
    """8일째 아침에 5개가 남으면 비는 날이 없으니 "0일쯤 비어요"라고 하지 않는다."""
    first = (after(8), 200)
    assert calc(stock=75, incoming=(first,)).shortage is None
    # 그 뒤에 정말 비는 날이 있으면 그것을 알려 준다
    r = calc(stock=75, incoming=(first, (after(35), 50)))
    assert r.shortage == (after(35), 50, 7)


def test_far_date_is_rejected():
    """2027년을 2127년으로 잘못 적으면 조용히 빼지 않고 막는다."""
    with pytest.raises(ValueError, match="1년"):
        calc(incoming=((date(2127, 1, 2), 50),))


def test_safety_line_is_never_negative():
    """아주 천천히 팔리는 상품도 여유분 줄이 0보다 작지 않고 합계가 맞다."""
    r = calc(
        daily=Fraction(2, 7), stock=Fraction(22, 15), rule=DeliveryRule(2),
        span_days=30, safety_days=1,
    )
    assert all(line.qty >= 0 for line in r.lines if line.kind in ("after_arrival", "safety"))
    assert sum(line.qty for line in r.lines) == r.order_qty == 8


def test_unknown_or_past_date_is_not_counted():
    """N44: 예정일을 모르거나 지난 물건은 없다고 보고, 몇 개를 뺐는지 알려 준다."""
    r = calc(stock=10, incoming=((None, 50), (after(-1), 7)))
    assert (r.suggested_qty, r.unconfirmed_qty) == (170, 57)
    assert calc(stock=60).suggested_qty == 160  # "왔어요"라고 답해 재고에 넣은 뒤


# ----- 언제 주문할지 -----


def test_n59_soon():
    """N59: 재고 130이면 '곧 주문할 상품'에 90개, 131이면 안 보인다."""
    r = calc(stock=130)
    assert (r.basis, r.order_qty) == ("soon", 90)
    assert calc(stock=131).basis is None


@pytest.mark.parametrize(("stock", "days"), [(130, 5), (81, 1)])
def test_n68_next_due(stock, days):
    """N68: 다음 주문 예상일."""
    r = calc(stock=stock)
    assert (r.due, r.next_due_on) == (False, after(days))


def test_n69_weekend_ahead():
    """N69: 일요일에 때가 되는 상품은 금요일에 미리 제안한다."""
    r = calc(today=FRIDAY, rule=weekdays_only(5), stock=120)
    assert (r.due, r.basis, r.order_qty) == (False, "weekend_ahead", 120)
    assert r.next_due_on == FRIDAY + timedelta(days=2)
    # 토요일에 승인해도 사라지지 않는다 (하루 10개가 팔려 110개)
    saturday = FRIDAY + timedelta(days=1)
    assert calc(today=saturday, rule=weekdays_only(5), stock=110).basis == "weekend_ahead"
    # 121개면 월요일에 때가 되므로 미리 제안하지 않는다
    r = calc(today=FRIDAY, rule=weekdays_only(5), stock=121)
    assert (r.basis, r.next_due_on) == ("soon", FRIDAY + timedelta(days=3))


@pytest.mark.parametrize(("stock", "empty_days"), [(40, 1), (50, 0)])
def test_n80_urgent(stock, empty_days):
    """N80: 오늘 주문해도 하루 비면 주황으로 보인다."""
    assert calc(stock=stock).empty_days_if_ordered == empty_days


def test_stockout_and_last_order_day():
    """재고 80이면 8일 뒤 떨어지고, 50개가 되는 3일 뒤가 주문할 마지막 날이다."""
    r = calc(stock=80)
    assert (r.stockout_on, r.last_order_on) == (after(8), after(3))
    assert calc(stock=40).last_order_on == after(-1)  # 어제 주문했어야 한다


def test_never_runs_out():
    """안 팔리거나 1년 넘게 남은 상품은 날짜를 지어내지 않는다."""
    for r in (calc(daily=Fraction(0)), calc(stock=100_000)):
        assert (r.stockout_on, r.last_order_on, r.next_due_on) == (None, None, None)


# ----- 계산 보기 -----


def test_lines_with_incoming():
    """7-3절의 표: 오는 물건이 있을 때 어느 줄을 보여 주는지."""
    n88 = calc(stock=80, incoming=((after(22), 170),))
    assert n88.lines == (("until_next", 17, 170), ("stock_on_arrival", None, -30))
    n40 = calc(stock=10, incoming=((after(3), 30),))
    assert n40.lines == (
        ("after_arrival", 14, 140), ("safety", 3, 30), ("stock_on_arrival", None, -10)
    )
    n39 = calc(stock=10, incoming=((after(10), 40),))
    assert n39.lines == (("after_arrival", 14, 140), ("safety", 3, 30), ("incoming", None, -40))


# ----- 무작위 시험 -----


def empty_days_after_arrival(stock, daily, incoming, wait, qty) -> int:
    """앱의 계산과 따로, 정수로 하루씩 세어 새 주문이 온 뒤 비는 날을 구한다."""
    empty = 0  # 비는 날수
    for day in range(1, wait + 17 + 1):  # 버틸 기간 끝까지
        empty += day > wait and stock <= 0  # 새 주문이 온 뒤 아침에 물건이 없으면 센다
        stock = max(stock - daily, 0) + sum(q for d, q in incoming if d == day)  # 팔고 받는다
        stock += qty if day == wait else 0  # 새 주문이 온다
    return empty


@pytest.mark.parametrize("seed", range(10))
def test_random_orders_leave_no_empty_day(seed):
    """제안대로 사면 온 뒤에 비는 날이 없고, 17일치를 넘지 않는다. 모두 10만 번."""
    rng = random.Random(seed)  # 시드가 같으면 늘 같은 값이 나온다
    for _ in range(10_000):
        daily, wait = rng.randint(1, 20), rng.randint(1, 9)  # 하루 1~20개, 1~9일
        stock = rng.randint(0, daily * 30)  # 재고 0~30일치
        incoming = [
            (rng.randint(1, 40), rng.randint(1, daily * 30)) for _ in range(rng.randint(0, 3))
        ]  # 오는 물건 0~3건, 1~40일 뒤
        r = calc(
            daily=Fraction(daily),
            stock=stock,
            rule=DeliveryRule(wait),
            incoming=tuple((after(d), q) for d, q in incoming),
        )
        case = (seed, daily, wait, stock, incoming, r.suggested_qty)  # 틀리면 보여 줄 값
        assert r.suggested_qty <= daily * 17, case
        assert empty_days_after_arrival(stock, daily, incoming, wait, r.suggested_qty) == 0, case
        assert sum(line.qty for line in r.lines) == r.order_qty, case  # 계산 보기도 맞아야 한다
