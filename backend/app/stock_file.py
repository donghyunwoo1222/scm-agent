"""쓰던 재고 엑셀을 읽는다: 표 → 상품 이름과 재고. DB를 모르고, 파일을 여는 일은 판매 파일과 같다."""

import re  # 글자에서 정해 둔 모양을 찾는 도구
from collections.abc import Iterable  # 차례로 꺼낼 수 있는 것
from typing import NamedTuple  # 이름 붙은 묶음

from app.sales_file import Column, Table, find_columns, is_phones, text_of, wrong_column

MAX_STOCK = 1_000_000  # 한 줄의 재고
STOCK = re.compile(r"(\d{1,7}|\d{1,3}(?:,\d{3}){1,2})(?:\.0+)? ?개?")  # 1200, 1,200, 1200개

# 칸마다 (찾는 말, 있으면 빼는 말). 찾는 말은 앞에 적은 것이 먼저다 [임시, 실제 파일은 모름]
RULES = {
    "product": (
        ("상품명", "상품이름", "품목명", "제품명", "품명", "품목", "상품", "제품", "이름"),
        ("옵션", "번호", "코드", "금액", "수량", "재고", "가격", "분류"),
    ),
    "option": (("옵션", "규격"), ("번호", "코드", "id", "가격", "금액", "상품명", "재고", "수량")),
    "stock": (
        ("실재고", "실사", "현재고", "현재재고", "재고수량", "재고", "남은", "잔량", "수량"),
        ("금액", "단가", "안전", "적정", "최소", "입고", "출고", "판매", "주문", "예정", "코드")
        + ("번호", "상태", "위치", "일자", "날짜", "일수"),
    ),
}


class Picked(NamedTuple):
    """고른 칸의 이름. 못 찾은 칸은 None이다."""

    product: str | None  # 상품 이름
    option: str | None  # 옵션. 없어도 된다
    stock: str | None  # 재고


class StockRows(NamedTuple):
    """파일에서 읽은 것."""

    rows: list[tuple[str, str, int]]  # (상품 이름, 옵션, 재고)
    skipped: int  # 재고가 비었거나 숫자가 아닌 줄. 0개로 보지 않는다


def pick_columns(columns: Iterable[Column]) -> Picked:
    """칸 이름만 보고 어느 칸을 쓸지 고른다."""
    return Picked(**find_columns(columns, RULES))


def is_header(columns: Iterable[Column]) -> bool:
    """상품 이름과 재고가 함께 있는 줄인지."""
    picked = pick_columns(columns)
    return None not in (picked.product, picked.stock)


def read_rows(table: Table, picked: Picked) -> StockRows:
    """고른 칸만 읽는다."""
    places = {column.name: at for at, column in enumerate(table.columns) if not column.private}

    def texts(kind: str, name: str | None) -> list[str]:
        """칸 하나의 글자를 위에서부터 꺼낸다."""
        if name not in places:  # 파일에 없거나 구매자 칸이다
            raise wrong_column(kind)
        return [text_of(row[places[name]]) for row in table.rows]

    names, stocks = texts("product", picked.product), texts("stock", picked.stock)
    options = texts("option", picked.option) if picked.option else [""] * len(names)
    for kind, values in (("product", names), ("option", options)):
        if is_phones(values):  # 구매자 칸을 잘못 고른 것이다
            raise wrong_column(kind)

    rows, skipped, wrong, last = [], 0, 0, ""  # last는 바로 위의 상품 이름
    for name, option, stock in zip(names, options, stocks, strict=True):
        if not name and option:  # 이름 칸을 합쳐 둔 표는 첫 줄에만 이름이 있다
            name = last
        last = name
        if not name:  # 합계나 메모 줄
            continue
        match = STOCK.fullmatch(stock)
        qty = int(match[1].replace(",", "")) if match else None
        if qty is None or qty > MAX_STOCK:
            skipped += 1
            wrong += stock != ""  # 적혀 있는데 숫자가 아니다
            continue
        rows.append((name, option, qty))
    if wrong > len(rows):  # 절반도 못 읽었으면 칸을 잘못 고른 것이다
        raise wrong_column("stock")
    return StockRows(rows, skipped)
