"""쓰던 재고 엑셀을 우리 상품과 견주어 보여 준다. 적는 일은 재고 세기(counts.py)가 한다.

파일은 메모리에서만 읽고 답한 뒤 버린다. 여기에서는 아무것도 저장하지 않는다.
"""

from collections import Counter  # 몇 번 나왔는지 세는 도구

from fastapi import APIRouter  # 주소 묶음
from pydantic import BaseModel  # 요청 내용의 모양

from app import stock_file  # 재고 파일 읽기
from app.auth.session import Me  # 로그인한 사람
from app.db import DB  # 요청마다 빌리는 DB 작업 단위
from app.errors import AppError  # 업무 오류
from app.sales_file import open_table  # 파일 열기
from app.sales_file import pick_columns as sales_columns  # 판매 파일의 칸인지
from app.shop.sales import Catalog, ColumnName, decode, goods_key, likeness, pair_up, shown

router = APIRouter(prefix="/api")  # 모든 주소가 /api로 시작한다

MAX_PAIRS = 100_000  # 이름을 이보다 많이 견줘야 하면 권하지 않는다. 몇 초가 걸린다 [임시]
MESSAGES = {  # 판매 파일과 다르게 말할 오류
    "NO_HEADER": "상품 이름과 재고 칸을 찾지 못했어요. 첫 시트에 '상품명'과 '재고'를 적어 주세요",
    "TOO_MANY_ROWS": "상품이 10,000줄을 넘어요. 파일을 나눠서 올려 주세요",
    "FILE_TOO_LARGE": "파일이 너무 커요. 상품과 재고만 남겨서 올려 주세요",
}


class StockColumns(BaseModel):
    """고른 칸의 이름."""

    product: ColumnName
    option: ColumnName | None = None
    stock: ColumnName


class StockFile(BaseModel):
    """확인할 파일."""

    data: str  # base64 글자로 바꾼 파일
    columns: StockColumns | None = None  # 사용자가 고친 칸


def suggest(catalog: Catalog, rows: dict[int, tuple[str, str]], used: set[int]) -> dict[int, int]:
    """못 찾은 줄마다 이름이 비슷한 우리 상품. 권하기만 한다."""
    free = [i for i in catalog.names if i not in used | catalog.stopped]
    if len(rows) * len(free) > MAX_PAIRS:
        return {}

    def alike(key: int, product_id: int) -> float:
        """이름이 비슷한 정도. 옵션은 같아야 하고, 파일의 이름 안에 적혀 있어도 된다."""
        (name, option), (names, ours) = goods_key(rows[key]), catalog.names[product_id]
        if ours and not option and ours in name:  # "텀블러 검정"과 "텀블러" + "검정"
            name, option = " ".join(name.replace(ours, " ").split()), ours
        return max(likeness(name, one) for one in names) if option == ours else 0

    return pair_up(rows, free, alike)


@router.post("/stock/file")
def check_stock_file(body: StockFile, me: Me, db: DB) -> dict:
    """파일의 상품마다 재고와, 이름이 같은 우리 상품을 준다. 칸을 못 찾으면 rows가 null이다."""
    try:
        table = open_table(decode(body.data), stock_file.is_header)
    except AppError as error:
        error.message = MESSAGES.get(error.code, error.message)
        raise
    if sales_columns(table.columns).order:  # 주문 수량을 재고로 읽으면 안 된다
        message = "판매 파일 같아요. 상품 화면의 '판매 파일 올리기'에서 올려 주세요"
        raise AppError(422, "SALES_FILE", message)
    picked = stock_file.pick_columns(table.columns)
    if body.columns:
        picked = stock_file.Picked(**body.columns.model_dump())
    view = {
        "columns": [column._asdict() for column in table.columns],
        "picked": picked._asdict(),
    }
    if None in (picked.product, picked.stock):  # 화면에서 골라야 한다
        return view | {"rows": None, "skipped": 0, "twice": 0, "stopped": 0}
    try:
        read = stock_file.read_rows(table, picked)
    except AppError as error:
        error.details |= view  # 다시 고를 수 있게 칸 목록도 준다
        raise

    catalog = Catalog(db, me.workspace_id)
    found = [((name, option), qty, catalog.same((name, option))) for name, option, qty in read.rows]
    # 같은 상품이 여러 줄이면 더할지 하나를 고를지 모른다. 이름이 달라도 이어진 상품이 같으면 같다
    keys = [shown(item) if product_id is None else product_id for item, _, product_id in found]
    times = Counter(keys)
    single = [row for row, key in zip(found, keys, strict=True) if times[key] == 1]
    rows = dict(enumerate(row for row in single if row[2] not in catalog.stopped))
    used = {product_id for _, _, product_id in rows.values() if product_id is not None}
    alike = suggest(catalog, {n: row[0] for n, row in rows.items() if row[2] is None}, used)
    return view | {
        "rows": [
            {
                "key": n,
                "name": name,
                "option_name": option,
                "qty": qty,
                "product_id": product_id,
                "like_id": alike.get(n),  # 이름이 비슷한 우리 상품
            }
            for n, ((name, option), qty, product_id) in rows.items()
        ],
        "skipped": read.skipped,
        "twice": sum(n > 1 for n in times.values()),
        "stopped": len(single) - len(rows),
    }
