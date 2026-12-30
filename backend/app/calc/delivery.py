"""주문한 물건이 언제 오는지 센다. 01 문서 7-5절. 날짜를 세는 곳은 모두 이 함수를 쓴다."""

from dataclasses import dataclass  # 값을 묶는 도구
from datetime import date, timedelta  # 날짜와 날수
from functools import lru_cache  # 한 번 구한 답을 기억하는 도구

ONE_DAY = timedelta(days=1)  # 하루
SATURDAY = 5  # 파이썬은 월요일이 0이라 토요일이 5다
LOOK_AHEAD_DAYS = 365  # 날짜를 찾는 기존 계산 한도


@dataclass(frozen=True)
class DeliveryRule:
    """거래처 물건이 오는 규칙."""

    lead_days: int  # "며칠 만에 와요?"의 답
    # 답한 날수에 주말이 들어 있는지. 답할 때 정해 저장한 값이고, 날수만 보고 짐작하지 않는다
    counts_weekends: bool = True
    delivers_weekend: bool = True  # 토·일에도 물건이 오는지
    closed: frozenset[date] = frozenset()  # 거래처가 쉬는 날

    def __post_init__(self) -> None:
        """말이 안 되는 값을 막는다."""
        if self.lead_days < 1:  # 주문한 날에 오는 거래처는 다루지 않는다
            raise ValueError("걸리는 날은 1일 이상이어야 해요")


def arrival_date(ordered_on: date, rule: DeliveryRule) -> date:
    """주문한 날의 다음 날부터 하루씩 세어 물건이 오는 날을 구한다."""
    day = ordered_on  # 주문한 날에서 시작한다
    left = rule.lead_days  # 더 세어야 하는 날수
    while True:
        day += ONE_DAY  # 다음 날로 간다
        no_weekend = day.weekday() >= SATURDAY and not rule.delivers_weekend  # 안 오는 주말
        if day in rule.closed or (no_weekend and not rule.counts_weekends):
            continue  # 쉬는 날과 세지 않는 주말은 건너뛴다. 겹쳐도 한 번만 건너뛴다
        left -= 1  # 하루를 센다
        if left <= 0 and not no_weekend:  # 다 세었고 물건이 올 수 있는 날이면
            return day  # 이날 온다


@lru_cache(maxsize=4096)  # 같은 거래처의 같은 날을 상품마다 다시 세지 않는다
def wait_days(ordered_on: date, rule: DeliveryRule) -> int:
    """주문하고 실제로 기다리는 날수(달력 기준)."""
    return (arrival_date(ordered_on, rule) - ordered_on).days


def last_order_date(limit: date, rule: DeliveryRule) -> date | None:
    """정해 둔 날까지 물건이 오는 마지막 주문일."""
    day = limit - timedelta(days=rule.lead_days)  # 쉬는 날이 없을 때의 마지막 날
    for _ in range(LOOK_AHEAD_DAYS):  # 기존 계산 한도 안에서 찾는다
        if arrival_date(day, rule) <= limit:  # 제때 올 수 있는 날을 찾았다
            return day  # 가장 늦게 주문해도 되는 날
        day -= ONE_DAY  # 하루 더 일찍 주문해야 한다
    return None  # 한도 안에서는 찾지 못했다
