"""주문한 물건이 언제 오는지 센다. 01 문서 7-5절."""

from dataclasses import dataclass  # 값을 묶는 도구
from datetime import date, timedelta  # 날짜와 날수


@dataclass(frozen=True)
class DeliveryRule:
    """거래처 물건이 오는 규칙."""

    lead_days: int  # "며칠 만에 와요?"의 답

    def __post_init__(self) -> None:
        """말이 안 되는 값을 막는다."""
        if self.lead_days < 1:  # 주문한 날에 오는 거래처는 다루지 않는다
            raise ValueError("걸리는 날은 1일 이상이어야 해요")


def arrival_date(ordered_on: date, rule: DeliveryRule) -> date:
    """주문한 날의 다음 날부터 세어 물건이 오는 날을 구한다."""
    return ordered_on + timedelta(days=rule.lead_days)  # 예) 28일에 주문하고 5일이면 2일


def wait_days(ordered_on: date, rule: DeliveryRule) -> int:
    """주문하고 실제로 기다리는 날수(달력 기준)."""
    return (arrival_date(ordered_on, rule) - ordered_on).days
