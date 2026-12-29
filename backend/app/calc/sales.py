"""쇼핑몰 자료로 하루 판매량을 구한다. 01 문서 7-1절.

판매는 재고와 같은 단위로 받는다. 날짜가 없으면 자료 없음이고, 0이면 0개 판매다.
"""

from collections.abc import Iterable, Mapping, Sequence  # 목록과 이름표의 타입
from datetime import date, timedelta  # 날짜와 날수
from fractions import Fraction  # 소수 오차가 없는 분수
from typing import Literal, NamedTuple  # 정해 둔 값, 이름 붙은 묶음

from app.calc.delivery import ONE_DAY  # 하루
from app.calc.stock import ChannelSales, expected_stock  # 재고 계산

WINDOW_DAYS = 30  # 마지막으로 확보한 날부터 이만큼만 본다
MEASURED_DAYS = 14  # 이만큼 있으면 답한 값 대신 실제 판매를 쓴다
MIN_DAYS = 7  # 품절한 날을 빼고 이만큼은 남아야 평균을 믿는다 [임시]

Basis = Literal[  # 하루 판매량을 어떻게 구했는지
    "measured",  # 실제 판매 기록
    "answered",  # 직접 알려 주신 값
    "few_days",  # 답이 없어 14일이 안 되는 자료로 구함. "자료가 7일뿐이에요"
    "before_stockout",  # 품절 전 판매량으로 계산함
    "missing",  # 자료도 답도 없음. "쿠팡에서 판 것은 빠졌어요"
    "ask",  # 물어봐야 함. "품절 전에는 하루 몇 개 팔렸나요?"
]


class DailySales(NamedTuple):
    """쇼핑몰 한 곳의 하루 판매량."""

    per_day: Fraction | None  # 하루 판매량. missing과 ask는 모르므로 None
    basis: Basis  # 어떻게 구했는지
    days: int  # 평균을 낼 때 나눈 날수. 나누지 않았으면 0
    last_on: date | None  # 마지막으로 확보한 날. 자료가 없으면 None


def stockout_days(
    counted: int,
    counted_on: date,
    until: date,
    sold_by_channel: Sequence[Mapping[date, int]],
    received: Mapping[date, int],
    sold_after: int = 0,
) -> frozenset[date]:
    """센 다음 날부터 until까지, 팔 물건이 없어서 못 판 날을 찾는다.

    sold_by_channel에는 파는 곳을 모두 넣는다. 자료가 없는 곳은 빈 이름표로 넣는다.
    재고를 여러 번 셌으면 센 기록마다 다음에 센 날까지 불러 결과를 합친다.
    """
    channels = [ChannelSales(Fraction(0), sold) for sold in sold_by_channel]  # 어림하지 않는다
    # 센 날 저녁의 재고
    stock = expected_stock(counted, counted_on, counted_on, channels, received, sold_after).quantity
    found: set[date] = set()  # 찾은 품절일
    period: set[date] = set()  # 재고가 0이라고 나온 이번 기간의 품절일
    wrong = False  # 이번 기간에 팔린 것이 있어 재고가 틀렸는지
    day = counted_on  # 센 날에서 시작한다
    while day < until:  # 하루씩 본다
        day += ONE_DAY  # 다음 날로 간다
        if stock > 0:  # 아침에 물건이 있으면 0개인 기간이 끝났다
            if not wrong:  # 재고가 맞았을 때만
                found |= period  # 품절로 센다
            period, wrong = set(), False  # 새 기간을 준비한다
        empty = stock == 0  # 아침에 물건이 없는지
        arrived = received.get(day, 0)  # 그날 온 물건
        result = expected_stock(stock, day - ONE_DAY, day, channels, {day: arrived})  # 하루 판다
        # 없다던 물건이 팔렸다. 교환으로 더 보낸 것(arrived < 0)은 판매가 아니다
        wrong = wrong or (empty and sum(c.sold.get(day, 0) for c in channels) > max(arrived, 0))
        if any(day not in sold for sold in sold_by_channel):  # 자료가 없는 곳이 있으면
            break  # 그 뒤 재고는 추측이라 멈춘다
        if empty and arrived <= 0:  # 물건도 없고 온 것도 없으면
            period.add(day)  # 품절일 후보다. 팔린 것이 있으면 wrong이 되어 버려진다
        stock = result.quantity  # 저녁에 남은 재고
    return frozenset(found if wrong else found | period)  # 마지막 기간도 더한다


def daily_sales(
    sold: Mapping[date, int], answered: Fraction | None, stockouts: frozenset[date] = frozenset()
) -> DailySales:
    """쇼핑몰 한 곳의 하루 판매량을 구한다. answered는 사용자가 답한 값이고, 없으면 None."""
    last_on = max(sold, default=None)  # 마지막으로 확보한 날
    first_on = min((day for day, qty in sold.items() if qty > 0), default=None)  # 첫 판매일
    if first_on is None:  # 자료가 없거나 한 번도 안 팔렸으면 셀 날이 없다
        return _without_average(answered, "missing", last_on)

    # 첫 판매일 이전은 뺀다
    known = {day: qty for day, qty in sold.items() if day >= first_on}
    recent = _window(known, last_on)  # 최근 30일 안에서 확보한 날
    enough = len(recent) >= MEASURED_DAYS  # 14일은 품절한 날도 넣어, 30일 안에서 센다 [임시]
    if not enough and answered is not None:  # 14일이 안 되고 답한 값이 있으면
        return DailySales(answered, "answered", 0, last_on)  # 답한 값을 쓴다

    kept = recent - stockouts  # 품절한 날을 뺀다
    if kept == recent or len(kept) >= MIN_DAYS:  # 뺀 날이 없거나 7일 이상 남으면
        return _average(known, kept, "measured" if enough else "few_days", last_on)

    # 품절되기 바로 전날들을 늦은 날부터 본다. 그날의 30일 평균이 품절 직전의 하루 판매량이다
    eves = {day - ONE_DAY for day in stockouts} - stockouts
    for end in sorted(eves, reverse=True):
        kept = _window(known, end) - stockouts  # 그날까지 30일에서 품절하지 않은 날
        if len(kept) >= MIN_DAYS:
            return _average(known, kept, "before_stockout", last_on)
    return _without_average(answered, "ask", last_on)  # 품절 전 기록이 모자라다


def by_place(
    sold: Mapping[str, Mapping[date, int]],
    answered: Fraction | None,
    stockouts: frozenset[date] = frozenset(),
) -> dict[str, DailySales]:
    """상품 하나를 파는 곳마다 하루 판매량을 구한다. sold의 빈 이름표는 파일이 없는 곳이다.

    answered는 모든 곳을 더해 답한 값이라, 자료로 아는 곳을 뺀 나머지만 모르는 곳에 똑같이 나눈다.
    예) 20개라고 답했고 스마트스토어 파일에서 10개면 쿠팡은 10개다(N107).
    """
    places = {name: daily_sales(days, None, stockouts) for name, days in sold.items()}
    rest = [n for n, p in places.items() if p.basis not in ("measured", "before_stockout")]
    if answered is None or not rest:  # 답이 없거나 모든 곳을 자료로 안다
        return places
    left = answered - sum((p.per_day for n, p in places.items() if n not in rest), Fraction(0))
    if left > 0 or len(rest) == len(places):  # 아는 곳만으로 답한 값을 채웠으면 더하지 않는다
        for name in rest:
            places[name] = daily_sales(sold[name], left / len(rest), stockouts)
    return places


def total_daily(channels: Iterable[DailySales]) -> Fraction | None:
    """쇼핑몰마다 구한 값을 더한다. None이면 하루 판매량을 몰라 제안하지 않는다."""
    channels = list(channels)  # 두 번 보려고 목록으로 바꾼다
    known = [c.per_day for c in channels if c.per_day is not None]  # 값을 아는 곳
    if not known or any(c.basis == "ask" for c in channels):  # 아는 곳이 없거나 물어봐야 하면
        return None  # 합계도 모른다
    return sum(known, Fraction(0))  # 자료 없는 곳은 빼고 더한다


def _window(known: Mapping[date, int], end: date) -> set[date]:
    """end까지 30일 안에서 확보한 날."""
    return {day for day in known if end - timedelta(days=WINDOW_DAYS) < day <= end}


def _average(
    known: Mapping[date, int], days: set[date], basis: Basis, last_on: date | None
) -> DailySales:
    """고른 날의 판매를 더해 날수로 나눈다."""
    return DailySales(Fraction(sum(known[d] for d in days), len(days)), basis, len(days), last_on)


def _without_average(answered: Fraction | None, basis: Basis, last_on: date | None) -> DailySales:
    """평균을 못 내면 답한 값을 쓰고, 그것도 없으면 왜 모르는지만 남긴다."""
    return DailySales(answered, basis if answered is None else "answered", 0, last_on)
