"""쉬는 날 시안과 주말을 포함한 사흘 알림의 정답."""

from datetime import date  # 날짜

from app.calc.closures import closure_window  # 쉬기 전 주문할 날
from app.calc.delivery import DeliveryRule, arrival_date  # 기존 도착 계산


def test_design_dates():
    """시안: 2월 5~10일 쉬면 1월 28일이 마지막 주문일이다."""
    closed = frozenset(date(2027, 2, n) for n in range(5, 11))  # 겹친 주말도 한 번만 센다
    rule = DeliveryRule(5, False, False, closed)  # 평일로 닷새
    window = closure_window(date(2027, 2, 5), rule)  # 쉬기 전 도착 기준
    assert window.last_order_on == date(2027, 1, 28)
    assert window.notify_on == date(2027, 1, 25)
    assert window.before_on == date(2027, 2, 4)
    assert window.after_on == date(2027, 2, 11)
    assert arrival_date(date(2027, 1, 29), rule) == date(2027, 2, 11)


def test_monday_deadline_starts_notification_on_friday():
    """사흘은 토요일과 일요일도 센다."""
    rule = DeliveryRule(1, False, False, frozenset({date(2027, 2, 3)}))
    window = closure_window(date(2027, 2, 3), rule)  # 수요일 전에 도착하려면 월요일 주문
    assert window.last_order_on == date(2027, 2, 1)
    assert window.notify_on == date(2027, 1, 29)
