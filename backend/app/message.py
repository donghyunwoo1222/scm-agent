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


def receipt_letter(
    short: list[tuple[str, int]], rejected: list[tuple[str, int]], returned: list[tuple[str, int]]
) -> str | None:
    """덜 온 것, 불량, 돌려보낼 것을 (이름, 수량)으로 받아 거래처에 보낼 글을 만든다."""
    parts = [
        "\n".join([title, *(f"{name} {qty:,}개" for name, qty in rows)])  # 상품마다 한 줄
        for title, rows in (
            ("덜 온 상품이에요", short),
            ("불량이 있어요", rejected),
            ("주문하지 않은 상품이라 돌려보낼게요", returned),
        )
        if rows
    ]
    if not parts:  # 알릴 것이 없으면 글도 없다
        return None
    return "\n\n".join(["안녕하세요, 물건 잘 받았어요", *parts, "확인 부탁드려요"])
