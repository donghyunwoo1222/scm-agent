"""거래처에 보낼 글과 상품 이름. 01 문서 6-6절.

지금은 단순한 글만 만든다. 광고 문구를 빼고 옵션을 묶는 규칙은 9번에서 이 함수들 안에 채운다.
"""

from collections.abc import Iterable  # 차례로 꺼낼 수 있는 것

LONG_NAME = 12  # 이보다 긴 이름이면 짧은 이름을 묻는다 [임시]


def clean_name(name: str) -> str:
    """거래처가 알아볼 수 있게 정리한 이름. 지금은 원래 이름 그대로다."""
    return name


def needs_short_name(name: str, short_name: str | None) -> bool:
    """짧은 이름을 물어야 하는지. 이미 적었으면 묻지 않는다."""
    return short_name is None and len(clean_name(name)) > LONG_NAME


def letter(lines: Iterable[tuple[int, str, str | None, int]]) -> dict:
    """(줄 번호, 이름, 옵션, 수량)으로 보낼 글을 만든다. 금액은 넣지 않는다."""
    return {
        "hello": "안녕하세요, 주문할게요",
        "lines": [  # 상품마다 한 줄. 예) 텀블러 검정 170개
            {"line_id": line_id, "text": f"{name} {option or ''}".strip() + f" {qty:,}개"}
            for line_id, name, option, qty in lines
        ],
        "bye": "도착 예정일도 알려 주세요",
    }
