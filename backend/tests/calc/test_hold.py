"""보류를 끝내는 날: 01 문서 6-3절의 표."""

from datetime import date  # 날짜

import pytest  # 테스트 도구

from app.calc.hold import hold_ends_on  # 시험할 계산

THU, FRI, SAT, SUN, MON = (date(2026, 12, 31), *(date(2027, 1, day) for day in (1, 2, 3, 4)))


@pytest.mark.parametrize(
    ("held_on", "last_order_on", "weekend", "ends_on"),
    [
        (THU, SAT, False, FRI),  # 마지막 날이 토요일: 안 오는 거래처는 금요일로 당긴다
        (THU, SAT, True, SAT),  # 주말에도 오면 그날
        (FRI, SAT, False, MON),  # 당긴 금요일이 이미 오늘이라 다음 날, 토요일이니 월요일
        (FRI, SAT, True, SAT),
        (FRI, FRI, False, MON),  # 이미 마지막 날에 미룸: 다음 날, 토요일이니 월요일
        (FRI, FRI, True, SAT),
        (THU, THU, False, FRI),  # 이미 마지막 날에 미룸: 다음 날
        (THU, THU, True, FRI),
        (THU, SUN, False, FRI),  # 일요일도 금요일로 당긴다
        (SUN, THU, False, MON),  # 일요일에 미루면 다음 날이 월요일이다
        (THU, date(2027, 1, 5), False, date(2027, 1, 5)),  # 평일이면 그날 그대로
        (THU, None, False, None),  # 떨어질 날이 없으면 끝나는 날도 없다
    ],
)
def test_hold_ends_on(held_on, last_order_on, weekend, ends_on):
    """미룬 날과 주문할 마지막 날로 다시 제안할 날을 구한다."""
    assert hold_ends_on(held_on, last_order_on, weekend) == ends_on
