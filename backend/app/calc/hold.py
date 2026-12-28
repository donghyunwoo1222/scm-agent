"""'나중에'와 '이번만 빼기'를 언제 끝내는지 정한다. 01 문서 6-3절의 표."""

from datetime import date, timedelta  # 날짜와 날수

from app.calc.delivery import ONE_DAY, SATURDAY  # 하루, 토요일 번호

NEXT_MONDAY = 7  # 토요일(5)에는 2일, 일요일(6)에는 1일을 더하면 월요일이다


def hold_ends_on(held_on: date, last_order_on: date | None, delivers_weekend: bool) -> date | None:
    """다시 제안할 날. 주문할 마지막 날이 없으면(안 팔리는 상품) 끝나는 날도 없다."""
    if last_order_on is None:  # 떨어질 날을 모르면
        return None  # 급해질 일이 없으니 계속 미룬다
    if not delivers_weekend and last_order_on.weekday() >= SATURDAY:  # 마지막 날이 안 오는 주말이면
        last_order_on -= timedelta(days=last_order_on.weekday() - SATURDAY + 1)  # 금요일로 당긴다
    if last_order_on > held_on:  # 아직 마지막 날이 오지 않았으면
        return last_order_on  # 그날 다시 제안한다
    day = held_on + ONE_DAY  # 이미 마지막 날이거나 지났으면 다음 날 바로 다시 제안한다
    if not delivers_weekend and day.weekday() >= SATURDAY:  # 다음 날이 안 오는 주말이면
        day += timedelta(days=NEXT_MONDAY - day.weekday())  # 월요일로 미룬다
    return day
