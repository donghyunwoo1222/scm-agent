"""쉬는 날 앞뒤의 도착일과 미리 주문할 때."""

from dataclasses import dataclass, replace  # 계산 결과 묶음과 사본
from datetime import date, timedelta  # 날짜와 날수
from functools import lru_cache  # 같은 날짜 계산은 한 번만 한다

from app.calc.delivery import ONE_DAY, DeliveryRule, arrival_date, last_order_date  # 공통 도착 계산

NOTICE_DAYS = 3  # 주말도 포함해서 사흘 전에 알린다


@dataclass(frozen=True)
class ClosureWindow:
    """쉬기 전에 물건을 받는 마지막 주문일을 둘러싼 날짜."""

    last_order_on: date  # 주문할 마지막 날
    notify_on: date  # 알려 주기 시작하는 날
    before_on: date  # 마지막 날에 주문하면 오는 날
    after_on: date  # 하루 늦게 주문하면 오는 날

    def alerting(self, today: date) -> bool:
        """알림 첫날부터 주문할 마지막 날까지 보여 준다."""
        return self.notify_on <= today <= self.last_order_on  # 양 끝도 알린다

    def needs_advance(self, today: date, stockout: date | None) -> bool:
        """쉬기 전에 받아야 재고가 바닥나기 전에 오는 상품인지 본다."""
        return (  # 재고가 져도 쉬기 전에 받을 수 있는 상품을 고른다
            today <= self.last_order_on and stockout is not None
            and self.before_on <= stockout < self.after_on
        )


def closed_days(start: date, end: date) -> frozenset[date]:
    """달력에서 고른 양 끝을 모두 쉬는 날로 센다."""
    return frozenset(start + timedelta(days=n) for n in range((end - start).days + 1))


@lru_cache(maxsize=4096)  # 같은 거래처의 상품마다 다시 찾지 않는다
def closure_window(start: date, rule: DeliveryRule) -> ClosureWindow | None:
    """쉬기 전에 물건이 오도록 주문해야 하는 마지막 날을 찾는다."""
    last = last_order_date(start - ONE_DAY, rule)  # 쉬기 바로 전까지 받아야 한다
    if last is None:  # 계산 한도 안에서 찾지 못했다
        return None  # 날짜 자료를 만들 수 없다
    return ClosureWindow(  # 사흘은 달력 기준이다
        last, last - timedelta(days=NOTICE_DAYS),
        arrival_date(last, rule), arrival_date(last + ONE_DAY, rule),
    )


def closure_delays(ordered: date | None, due: date | None, rule: DeliveryRule | None,
                   today: date) -> bool:
    """기존 예정일을 바꾸지 않고 휴일 때문에 더 늦어지는지 계산한다."""
    if ordered is None or due is None or due < today or rule is None or not rule.closed:
        return False  # 날짜 자료가 없거나 지난 주문은 기존 방식대로 보여 준다
    usual = arrival_date(ordered, replace(rule, closed=frozenset()))  # 쉬는 날을 빼고 센 날짜
    return (due in rule.closed or usual <= due) and due < arrival_date(ordered, rule)
