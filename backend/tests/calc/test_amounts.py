"""3번 이슈의 정답 예시: 예상 재고, 주문 수량, 금액."""

from datetime import timedelta  # 며칠 앞뒤 날짜
from fractions import Fraction  # 소수 오차가 없는 분수

import pytest  # 테스트 도구

from app.calc.delivery import DeliveryRule  # 거래처가 오는 규칙
from app.calc.money import order_total, short_of_minimum  # 금액 계산
from app.calc.stock import ChannelSales, expected_stock, unusual_days  # 재고 계산
from app.calc.suggest import reorder_point  # 주문해야 하는 선
from tests.calc.helpers import TODAY, calc  # 공통 조건

ANSWERED = [ChannelSales(daily=Fraction(10))]  # 파일 없이 하루 10개라고 답한 경우


def days_ago(n: int):
    """오늘보다 n일 앞선 날."""
    return TODAY - timedelta(days=n)


def test_n1_first_day():
    """N1: 재고 50 → 170개, 510,000원, 가정값 표시."""
    r = calc(daily_source="assumed", data_as_of=TODAY)
    assert (r.due, r.suggested_qty, r.amount) == (True, 170, 510_000)
    assert r.reorder_point == 80  # 주문해야 하는 선
    assert (r.daily_source, r.data_as_of) == ("assumed", TODAY)  # 가정값 표시와 자료 기준일


def test_n2_stock_goes_down_without_data():
    """N2: 3일 전에 센 100개, 자료 없음 → 70개, 제안 150개."""
    stock = expected_stock(100, days_ago(3), TODAY, ANSWERED)
    assert stock.quantity == 70
    assert calc(stock=stock.quantity).suggested_qty == 150


@pytest.mark.parametrize(("stock", "due", "qty"), [(81, False, 139), (80, True, 140)])
def test_n3_reorder_point_edge(stock, due, qty):
    """N3: 81개면 조용하고 80개면 140개를 제안한다."""
    r = calc(stock=stock)
    assert (r.due, r.suggested_qty) == (due, qty)


def test_n9_unknown_price():
    """N9: 단가를 모르는 상품은 0원이 아니라 '가격 모름 1개'로 센다."""
    assert calc(unit_price=None).amount is None  # 금액도 모르는 것이다
    total = order_total([(170, 3000), (30, None)])
    assert (total.amount, total.unknown_count) == (510_000, 1)


def test_n11_arrival_after_running_out():
    """N11: 10일 전 20개, 오늘 100개 도착 → 20개가 아니라 100개. 제안 없음."""
    stock = expected_stock(20, days_ago(10), TODAY, ANSWERED, {TODAY: 100})
    assert stock.quantity == 100
    assert not calc(stock=stock.quantity).due


def test_n20_daily_sales_doubled():
    """N20: 하루 20개로 바뀜 → 340개, 2일은 팔 물건 없음."""
    r = calc(daily=Fraction(20))
    assert (r.suggested_qty, r.empty_days_if_ordered, r.stock_on_arrival) == (340, 2, 0)


def test_n21_one_month():
    """N21: 한 달치를 고르면 330개."""
    assert calc(span_days=30).suggested_qty == 330


def test_n22_supplier_changes_lead_days():
    """N22: 5일로 계산한 255개가, 2일 걸리는 거래처를 정하면 210개가 된다."""
    assert calc(daily=Fraction(15), stock=75).suggested_qty == 255
    near = DeliveryRule(lead_days=2)
    assert calc(daily=Fraction(15), stock=75, rule=near).suggested_qty == 210


def test_n37_n38_too_late_to_avoid_empty_days():
    """N37, N38: 오늘 주문해도 비는 날은 수량에 넣지 않고 따로 알려 준다."""
    r = calc(daily=Fraction(6), stock=6)
    assert (r.suggested_qty, r.empty_days_if_ordered) == (102, 4)
    r = calc(stock=0)
    assert (r.suggested_qty, r.empty_days_if_ordered) == (170, 5)


@pytest.mark.parametrize(("safety_days", "point", "qty"), [(7, 120, 210), (1, 60, 150)])
def test_n65_safety_days(safety_days, point, qty):
    """N65: 여유 일수를 바꾸면 주문하는 선과 수량이 함께 바뀐다."""
    r = calc(safety_days=safety_days)
    assert (r.reorder_point, r.suggested_qty) == (point, qty)


@pytest.mark.parametrize(("span_days", "qty"), [(7, 100), (14, 170), (30, 330)])
def test_n66_span_days(span_days, qty):
    """N66: 일주일, 2주, 한 달."""
    assert calc(span_days=span_days).suggested_qty == qty


def test_n67_box():
    """N67: 50개들이 박스면 170개를 200개로 올린다."""
    r = calc(box_size=50)
    assert (r.suggested_qty, r.order_qty, r.amount) == (170, 200, 600_000)
    assert ("box", None, 30) in r.lines  # "박스에 맞춰 30개 더했어요"
    assert calc(box_size=10).order_qty == 170  # 딱 맞으면 더 올리지 않는다


def test_n74_minimum_amount():
    """N74: 최소 주문 금액까지 90,000원 모자란다. 가격을 모르는 상품이 있으면 확실하지 않다."""
    assert short_of_minimum(order_total([(170, 3000)]), 600_000) == 90_000
    assert short_of_minimum(order_total([(170, 3000), (1, None)]), 600_000) is None  # 확실하지 않음
    assert short_of_minimum(order_total([(200, 3000), (1, None)]), 600_000) == 0  # 이미 채웠다


def test_n76_unusual_stock():
    """N76: 하루 5개인데 500개면 100일치라 묻고, 450개면 묻지 않는다."""
    assert unusual_days(500, Fraction(5)) == 100
    assert unusual_days(450, Fraction(5)) is None
    assert unusual_days(451, Fraction(5)) == 91  # 90일치를 넘었으니 90이라고 하지 않는다
    assert unusual_days(500, Fraction(0)) is None  # 안 팔리는 상품은 며칠치인지 셀 수 없다


def test_reorder_point_without_stock():
    """재고를 세기 전에도 '80개 남으면 주문할 때'를 보여 줄 수 있다."""
    assert reorder_point(TODAY, Fraction(10), DeliveryRule(lead_days=5), 3) == 80


def test_no_sales_no_suggestion():
    """하루 0개면 재고가 0이어도 제안하지 않는다."""
    r = calc(daily=Fraction(0), stock=0)
    assert (r.due, r.suggested_qty, r.order_qty) == (False, 0, 0)


def test_exact_fraction_rounds_up_once():
    """30일에 200개 팔리는 상품: 소수로 줄여 계산하면 111개가 되지만 정답은 110개다."""
    rule = DeliveryRule(lead_days=4)
    assert calc(daily=Fraction(200, 30), stock=30, rule=rule).suggested_qty == 110


def test_real_sales_come_after_arrival():
    """자료가 있는 날은 그날 온 것에서 팔고, 없는 쇼핑몰은 어림으로 먼저 뺀다."""
    yesterday = days_ago(1)
    real = ChannelSales(daily=Fraction(10), sold={TODAY: 8})  # 오늘 실제로 8개 팔림
    assert expected_stock(0, yesterday, TODAY, [real], {TODAY: 10}).quantity == 2
    both = [real, ChannelSales(daily=Fraction(10))]  # 두 번째 쇼핑몰은 자료가 없다
    assert expected_stock(0, yesterday, TODAY, both, {TODAY: 20}).quantity == 12


def test_stock_below_zero_is_flagged():
    """있는 것보다 많이 팔렸으면 0으로 두고 '한 번 세어 주세요'를 알린다."""
    sold = [ChannelSales(daily=Fraction(10), sold={TODAY: 8})]
    result = expected_stock(5, days_ago(1), TODAY, sold)
    assert (result.quantity, result.mismatch) == (0, True)


def test_arrival_on_count_day_is_added():
    """센 날에 왔지만 센 재고에 안 들어 있는 물건은 더한다."""
    assert expected_stock(50, TODAY, TODAY, ANSWERED, {TODAY: 170}).quantity == 220


@pytest.mark.parametrize("daily", [Fraction(n, 7) for n in range(1, 60, 4)])
@pytest.mark.parametrize("stock", [0, 3, 17, 45, 50, 80, 200])
@pytest.mark.parametrize("box_size", [None, 12])
def test_lines_add_up(daily, stock, box_size):
    """계산 보기의 줄을 더하고 빼면 늘 주문 수량과 같다."""
    r = calc(daily=daily, stock=stock, box_size=box_size)
    if r.suggested_qty > 0:  # 주문할 것이 있을 때만 이유를 보여 준다
        assert sum(line.qty for line in r.lines) == r.order_qty


def test_lines_match_document():
    """7-3절의 두 표와 같은 줄이 나온다."""
    assert calc().lines == (
        ("until_arrival", 5, 50),  # 물건이 오는 5일 동안 팔 것
        ("after_arrival", 14, 140),  # 온 뒤 2주 동안 팔 것
        ("safety", 3, 30),  # 늦게 올 때를 위한 3일치
        ("stock", None, -50),  # 지금 있는 재고
    )
    # 오기 전에 다 떨어지면 "오는 동안 팔 것"과 "지금 있는 재고"를 뺀다
    assert calc(stock=10).lines == (("after_arrival", 14, 140), ("safety", 3, 30))


@pytest.mark.parametrize(
    "wrong", [{"stock": -1}, {"daily": Fraction(-1)}, {"box_size": 0}, {"unit_price": -1}]
)
def test_wrong_input_is_rejected(wrong):
    """말이 안 되는 값은 조용히 계산하지 않고 멈춘다."""
    with pytest.raises(ValueError):
        calc(**wrong)
