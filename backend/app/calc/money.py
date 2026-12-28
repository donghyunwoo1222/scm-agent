"""금액 계산. 원 단위 정수만 쓴다. 01 문서 7-4절."""

from collections.abc import Iterable  # 차례로 꺼낼 수 있는 것
from dataclasses import dataclass  # 값을 묶는 도구


@dataclass(frozen=True)
class OrderTotal:
    """주문 합계. 가격을 모르는 상품은 0원으로 치지 않고 따로 센다."""

    amount: int  # 가격을 아는 상품의 합계
    unknown_count: int  # 가격을 모르는 상품 수


def order_total(lines: Iterable[tuple[int, int | None]]) -> OrderTotal:
    """(수량, 단가) 여러 줄을 더한다."""
    amount = unknown = 0  # 합계와 모르는 상품 수
    for qty, unit_price in lines:  # 한 줄씩 본다
        if unit_price is None:  # 가격을 모르면
            unknown += 1  # 개수만 센다
        else:
            amount += qty * unit_price  # 예) 170개 × 3,000원 = 510,000원
    return OrderTotal(amount, unknown)  # 합계와 모르는 상품 수


def short_of_minimum(total: OrderTotal, minimum: int) -> int | None:
    """거래처의 최소 주문 금액까지 모자란 금액. 확실하지 않으면 None."""
    missing = max(minimum - total.amount, 0)  # 넘었으면 모자란 것이 없다
    if missing and total.unknown_count:  # 모르는 가격이 채워 줄 수도 있으면
        return None  # "확실하지 않아요"
    return missing  # 예) 600,000원 − 510,000원 = 90,000원
