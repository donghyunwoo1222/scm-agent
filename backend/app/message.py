"""거래처에 보낼 글과 상품 이름. 01 문서 6-6절."""

import re  # 글자에서 정해 둔 모양을 찾는 도구
from collections import defaultdict  # 없는 칸을 처음 값으로 채우는 이름표
from collections.abc import Iterable  # 차례로 꺼낼 수 있는 것

LONG_NAME = 12  # 이보다 긴 이름이면 짧은 이름을 묻는다 [임시]
# 정해 둔 광고 문구만 뺀다. "[10개입] 면봉"과 "[100개입] 면봉"이 같아지지 않게 다른 괄호는 남긴다
ADS = re.compile(r"\[(무료배송|당일발송)\]")
# 옵션의 칸 이름. "색상: 검정"에서 "색상: "만 뺀다. 값은 바꾸지 않는다
LABELS = re.compile(r"(?<![^\s/,])(색상|사이즈)\s*:\s*")


def clean_name(name: str) -> str:
    """광고 문구와 겹친 빈칸을 뺀 이름. 남는 글자가 없으면 원래 이름 그대로다."""
    return " ".join(ADS.sub(" ", name).split()) or name


def clean_option(option: str) -> str:
    """칸 이름을 뺀 옵션. 예) "색상: 검정 / 사이즈: L" → "검정 / L"."""
    return LABELS.sub("", option).strip() or option


def needs_short_name(name: str, short_name: str | None) -> bool:
    """짧은 이름을 물어야 하는지. 이미 적었으면 묻지 않는다."""
    return short_name is None and len(clean_name(name)) > LONG_NAME


def letter(lines: Iterable[tuple[int, str, str | None, int]], shop_name: str | None) -> dict:
    """(줄 번호, 이름, 옵션, 수량)으로 보낼 글을 만든다. 금액은 넣지 않는다."""
    groups = defaultdict(list)  # 상품 이름마다 옵션을 모은다. 처음 나온 순서를 지킨다
    for line_id, name, option, qty in lines:
        groups[name].append((line_id, f"{clean_option(option or '')} {qty:,}개".strip()))
    found = []
    for name, options in groups.items():
        if len(options) == 1:  # 옵션이 하나면 한 줄이다. 예) 텀블러 검정 170개
            line_id, text = options[0]
            found.append({"line_id": line_id, "text": f"{name} {text}"})
            continue
        found.append({"line_id": None, "text": name})  # 이름은 한 번만 쓴다
        found += [{"line_id": line_id, "text": f"- {text}"} for line_id, text in options]
    hello = f"안녕하세요, {shop_name}입니다." if shop_name else "안녕하세요,"
    return {
        "hello": f"{hello} 아래 상품 주문할게요.",
        "lines": found,
        "bye": "도착 예정일도 알려 주세요.",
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
