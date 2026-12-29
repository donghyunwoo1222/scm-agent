"""지금 재고가 몇 개일지 하루씩 센다. 01 문서 7-2절."""

from collections.abc import Mapping, Sequence  # 이름표와 목록의 타입
from dataclasses import dataclass, field  # 값을 묶는 도구
from datetime import date, timedelta  # 날짜와 날수
from fractions import Fraction  # 소수 오차가 없는 분수
from math import ceil  # 올림

UNUSUAL_STOCK_DAYS = 90  # 이보다 많은 날치를 적으면 한 번 묻는다 [임시]


@dataclass(frozen=True)
class ChannelSales:
    """쇼핑몰 한 곳의 판매. 파일이 없으면 하루 판매량만 있다."""

    daily: Fraction  # 하루 판매량. 자료가 없는 날에 쓴다
    sold: Mapping[date, int] = field(default_factory=dict)  # 자료가 있는 날의 판매. 0이면 0개 판매


@dataclass(frozen=True)
class StockEstimate:
    """예상 재고. 센 재고가 아니라 어림한 값이다."""

    quantity: Fraction  # 오늘 저녁까지 팔고 남을 수량
    mismatch: bool  # 있는 것보다 많이 팔렸다. "한 번 세어 주세요"


def expected_stock(
    counted: int,
    counted_on: date,
    today: date,
    channels: Sequence[ChannelSales],
    received: Mapping[date, int] | None = None,
    sold_after: int = 0,
) -> StockEstimate:
    """마지막으로 센 다음 날부터 오늘까지 하루씩 빼고 더한다.

    received에는 센 재고에 이미 들어 있는 물건을 넣지 않는다. 교환으로 보낸 것은 빼서 넣는다.
    sold_after는 센 날, 센 뒤에 더 팔린 수다.
    """
    if counted < 0 or counted_on > today:  # 말이 안 되는 값
        raise ValueError("센 재고는 0개 이상이고 센 날은 오늘까지여야 해요")
    received = received or {}  # 온 물건이 없으면 빈 이름표로 본다
    # 센 뒤 그날 온 물건을 더하고, 센 뒤에 더 팔린 것을 뺀다
    first = counted + received.get(counted_on, 0) - sold_after
    stock, mismatch = Fraction(max(first, 0)), first < 0  # 센 것보다 많이 팔렸으면 어긋난 것이다
    day = counted_on  # 센 날에서 시작한다
    while day < today:  # 오늘까지 하루씩
        day += timedelta(days=1)  # 다음 날로 간다
        guess = sum((c.daily for c in channels if day not in c.sold), Fraction(0))  # 자료 없는 곳
        sold = sum(c.sold.get(day, 0) for c in channels)  # 자료 있는 곳의 실제 판매
        # 어림은 있는 만큼만 팔린다고 보고, 실제 판매는 그날 온 것에서도 팔렸다고 본다
        stock = max(stock - guess, Fraction(0)) + received.get(day, 0) - sold
        if stock < 0:  # 있는 것보다 많이 팔렸으면
            stock, mismatch = Fraction(0), True  # 0으로 두고 알린다
    return StockEstimate(stock, mismatch)  # 어림한 재고와 어긋났는지


def unusual_days(stock: int, daily: Fraction) -> int | None:
    """적은 재고가 너무 많으면 며칠치인지 돌려준다. 50개를 500개로 적는 실수를 막는다."""
    if daily <= 0 or stock <= daily * UNUSUAL_STOCK_DAYS:  # 안 팔리거나 90일치 이하면
        return None  # 묻지 않는다
    return ceil(stock / daily)  # 예) 500개 ÷ 하루 5개 = 100일치
