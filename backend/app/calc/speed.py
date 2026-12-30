"""판매가 빨라졌거나 느려졌는지, 받아들인 속도로 몇 개씩 파는지 계산한다."""

from datetime import date, timedelta  # 날짜와 날수
from fractions import Fraction  # 정확한 평균
from typing import NamedTuple  # 이름 붙은 값 묶음

from app.calc.notify import OLD_DAYS  # 파일이 묵었다고 보는 날수
from app.calc.sales import MIN_DAYS, WINDOW_DAYS, DailySales  # 평균에 쓰는 날수와 결과

RECENT_DAYS = 7  # 최근 판매를 비교할 날수
CHANGE_FACTOR = 2  # 판매 속도 차이의 기준
MIN_FASTER_RATE = 3  # 큰 쪽의 평균 판매량 기준 [임시]


class Speed(NamedTuple):
    """질문을 만들 때 확인한 판매 속도."""

    direction: str  # 빨라졌는지 느려졌는지
    usual: Fraction  # 앞 기간 하루 판매량
    recent: Fraction  # 최근 하루 판매량
    since: date  # 최근 기간의 첫날
    last_on: date  # 판매 자료 기준일


def common_days(
    sold: dict[str, dict[date, int]], stockouts: frozenset[date], today: date
) -> tuple[list[date], date | None]:
    """모든 판매처의 자료가 있는 날 중 최근 한 달의 품절 아닌 날을 고른다."""
    channels = iter(sold.values())  # 판매처마다 날짜를 읽는다
    known = {on for on in next(channels, {}) if on <= today}  # 미래 자료를 빼고 시작한다
    for channel in channels:  # 한 곳이라도 자료가 빠진 날짜를 뺀다 [임시]
        known.intersection_update(channel)  # 공통으로 들어 있는 날만 남긴다
    last_on = max(known, default=None)  # 확보한 마지막 날짜가 한 달의 끝이다
    if last_on is None:
        return [], None  # 날짜를 알 수 없다
    start = last_on - timedelta(days=WINDOW_DAYS - 1)  # 날짜 양 끝을 포함해 30일이다
    return sorted(on for on in known - stockouts if on >= start), last_on


def detect_speed(
    sold: dict[str, dict[date, int]], stockouts: frozenset[date], today: date
) -> Speed | None:
    """조건을 모두 채우면 비교한 속도와 자료 날짜를 돌려준다."""
    days, last_on = common_days(sold, stockouts, today)  # 비교할 수 있는 날만 센다
    first_on = min(  # 상품을 팔기 시작한 날을 찾는다
        (on for channel in sold.values() for on, qty in channel.items() if qty > 0 and on <= today),
        default=None,  # 팔린 적이 없으면 첫날도 없다
    )
    days = [on for on in days if first_on is not None and on >= first_on]  # 첫 판매 전은 뺀다
    if last_on is None or (today - last_on).days > OLD_DAYS or len(days) < RECENT_DAYS + MIN_DAYS:
        return None  # 묵었거나 양쪽에 충분한 날이 없으면 묻지 않는다
    before, recent = days[:-RECENT_DAYS], days[-RECENT_DAYS:]  # 앞 기간과 최근 7일
    usual_rate = Fraction(sum(channel[on] for on in before for channel in sold.values()), len(before))
    recent_rate = Fraction(sum(channel[on] for on in recent for channel in sold.values()), len(recent))
    faster, slower = max(usual_rate, recent_rate), min(usual_rate, recent_rate)  # 큰 쪽과 작은 쪽
    if faster < MIN_FASTER_RATE or faster < slower * CHANGE_FACTOR:
        return None  # 작은 차이는 묻지 않는다
    direction = "up" if recent_rate > usual_rate else "down"  # 최근 쪽이 더 큰지 본다
    return Speed(direction, usual_rate, recent_rate, recent[0], last_on)


def adjusted_places(
    sold: dict[str, dict[date, int]], stockouts: frozenset[date], today: date, since: date
) -> dict[str, DailySales]:
    """수락한 날부터 평균을 내고, 자료가 모자라거나 한 달이 차면 원래 계산으로 넘긴다."""
    days, last_on = common_days(sold, stockouts, today)  # 같은 날짜 규칙을 쓴다
    recent = [on for on in days if on >= since]  # 바뀐 시점부터의 날만 쓴다
    if last_on is None or len(recent) < RECENT_DAYS or (last_on - since).days >= WINDOW_DAYS - 1:
        return {}  # 자료가 바뀌어 7일이 안 되면 원래 계산을 쓴다 [임시]
    return {  # 새 속도는 14일을 채우기 전에도 자료로 잰 값이다
        name: DailySales(Fraction(sum(channel[on] for on in recent), len(recent)), "measured",
                         len(recent), last_on)  # 판매처마다 재고 어림에 쓸 속도다
        for name, channel in sold.items()  # 모든 판매처를 같은 날짜로 계산한다
    }
