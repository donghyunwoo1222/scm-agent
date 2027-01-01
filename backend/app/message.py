"""거래처에 보낼 글과 상품 이름. 01 문서 6-6절."""

import re  # 글자에서 정해 둔 모양을 찾는 도구
from collections import defaultdict  # 없는 칸을 처음 값으로 채우는 이름표
from collections.abc import Iterable, Mapping  # 차례로 꺼낼 수 있는 것과 줄별 단위
from datetime import date  # 받은 날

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


def letter(
    lines: Iterable[tuple[int, str, str | None, int, int | None]],
    shop_name: str | None,
    asks_price: bool = False,
    units: Mapping[int, str | None] | None = None,  # 주문 줄마다 쓸 단위
) -> dict:
    """(줄 번호, 이름, 옵션, 수량, 한 개 가격)으로 주문 글이나 가격 문의 글을 만든다.

    합계는 넣지 않는다. 배송비가 빠진 금액이라 거래처가 오해할 수 있다.
    """
    lines = list(lines)  # 여러 번 읽는다
    prices = [price for *_, price in lines]  # 한 개 가격들. 모르면 None
    asking = asks_price and None in prices  # 답을 다 적었으면 이제 물을 것이 없는 주문 글이다
    groups = defaultdict(list)  # 상품 이름마다 옵션을 모은다. 처음 나온 순서를 지킨다
    for line_id, name, option, qty, price in lines:
        unit = "세트" if units and units.get(line_id) == "set" else "개"  # 주문할 때의 단위
        text = f"{clean_option(option or '')} {qty:,}{unit}".strip()  # 화면과 같은 단위로 보낸다
        if price is not None:  # 거래처가 달라진 가격을 알아채게 한 개 값을 적는다
            text += f" ({price:,}원)"
        elif asking:
            text += " (얼마예요?)"
        groups[name].append((line_id, text))
    found = []
    for number, (name, options) in enumerate(groups.items(), 1):
        if len(options) == 1:  # 옵션이 하나면 한 줄이다. 예) 3. 텀블러 검정 170개 (3,000원)
            line_id, text = options[0]
            found.append({"line_id": line_id, "text": f"{number}. {name} {text}"})
            continue
        found.append({"line_id": None, "text": f"{number}. {name}"})  # 이름은 한 번만 쓴다
        found += [{"line_id": line_id, "text": f"- {text}"} for line_id, text in options]
    kind = "[가격 문의]" if asking else "[주문]"  # 문의를 주문으로 알아듣지 않게 첫 줄로 구분한다
    told = any(price is not None for price in prices)  # 적은 가격이 있어야 바뀌었는지 물을 수 있다
    return {
        "hello": f"{kind} {shop_name}" if shop_name else kind,
        "lines": found,
        "bye": "바뀐 가격과 도착일 알려 주세요" if told else "도착일 알려 주세요",
    }


def letter_text(made: dict) -> str:
    """복사해서 보낼 글 전체."""
    rows = [line["text"] for line in made["lines"]]  # 상품이나 옵션마다 한 줄
    return "\n".join([made["hello"], "", *rows, "", made["bye"]])


def receipt_letter(
    short: list[tuple[str, int]], rejected: list[tuple[str, int]], returned: list[tuple[str, int]],
    *, shop_name: str | None, arrived_on: date | None,  # 로그인한 가게와 실제 받은 날
    units: Mapping[str, str] | None = None,  # 세트로 세는 상품의 이름과 단위
) -> str | None:
    """덜 온 것, 불량, 돌려보낼 것을 (이름, 수량)으로 받아 거래처에 보낼 글을 만든다."""
    parts = [
        "\n".join([title, *(f"{name} {qty:,}{(units or {}).get(name, '개')}" for name, qty in rows)])  # 상품마다 한 줄
        for title, rows in (
            ("덜 온 상품이에요", short),
            ("불량이 있어요", rejected),
            ("주문하지 않은 상품이라 돌려보낼게요", returned),
        )
        if rows
    ]
    if not parts:  # 알릴 것이 없으면 글도 없다
        return None
    hello = f"[도착 확인] {shop_name}" if shop_name else "[도착 확인]"  # 주문 글처럼 모르는 가게 이름은 뺀다
    if arrived_on:  # 받은 날을 모르면 오늘로 짐작하지 않고 그 줄을 뺀다
        hello += f"\n{arrived_on.month}월 {arrived_on.day}일에 받은 물건이에요"
    return "\n\n".join([hello, *parts, "확인 부탁드려요"])  # 종류마다 빈 줄로 나눈다
