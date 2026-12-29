"""쓰던 재고 엑셀을 읽어 우리 상품과 견주고, 센 날의 재고로 적는다. 01 문서 5-1절."""

import base64  # 파일을 글자로 바꾸는 도구

import pytest  # 테스트 도구

from app.models import StockEvent  # 재고 이력
from tests.shop import test_sales  # 판매 파일 화면
from tests.shop.conftest import Shop, day  # 가게 화면, 날짜
from tests.shop.test_pairs import move  # 이름 옮기기
from tests.shop.test_sales import month, order, stock  # 주문 줄, 재고
from tests.shop.test_sales_todo import answer  # 반품 답하기
from tests.test_sales_file import csv_file, xlsx  # 파일 만들기

files, counted = test_sales.files, test_sales.counted  # 같은 준비 작업을 쓴다


def look(shop: Shop, *rows, status=200, data=None, columns=None) -> dict:
    """재고 파일을 확인한다. 첫 줄이 칸 이름이다."""
    body = {"data": base64.b64encode(data or xlsx(*rows)).decode(), "columns": columns}
    return shop.post("/api/stock/file", body, status)


def found(seen: dict) -> list[tuple]:
    """(파일의 이름, 재고, 이어진 상품, 권한 상품)."""
    return [(r["name"], r["qty"], r["product_id"], r["like_id"]) for r in seen["rows"]]


def put(shop: Shop, on: int | None, *items: tuple, status=200) -> dict:
    """(상품, 재고, 안 보낸 주문)을 그날 센 재고로 적는다."""
    rows = [
        {"product_id": p, "shelf_qty": n, "unshipped_qty": out, "confirm_unusual": True}
        for p, n, out in items
    ]
    body = {"items": rows, "counted_on": None if on is None else day(on)}
    return shop.post("/api/stock/counts", body, status)


# ----- 파일 읽기 -----


def test_two_columns_are_enough(shop):
    """칸이 두 개뿐이고 위에 제목 줄이 있어도 읽는다. 0개도 센 것이다."""
    cup, bottle = shop.product("머그컵", stock=None), shop.product("보온병", stock=None)
    seen = look(shop, ["12월 재고표"], ["상품명", "재고"], ["머그컵", 12], ["보온병", 0])
    assert seen["picked"] == {"product": "상품명", "option": None, "stock": "재고"}
    assert found(seen) == [("머그컵", 12, cup, None), ("보온병", 0, bottle, None)]
    assert shop.rows(StockEvent) == []  # 보기만 하고 적지 않는다


def test_picks_the_stock_column(shop):
    """입고 수량이나 안전재고가 아니라 지금 재고를 고른다."""
    head = ["품목코드", "품명", "규격", "입고수량", "안전재고", "현재고", "재고금액"]
    seen = look(shop, head, ["A1", "컵", "대", 100, 5, 30, 90000])
    assert seen["picked"] == {"product": "품명", "option": "규격", "stock": "현재고"}
    assert seen["rows"][0]["qty"] == 30


def test_blank_is_not_zero(shop):
    """재고가 비었거나 숫자가 아니면 0개로 보지 않고 뺀다."""
    for name in ("가", "나", "다", "라", "마"):
        shop.product(name, stock=None)
    rows = [["가", ""], ["나", "품절"], ["다", -3], ["라", "1,200개"], ["마", 7.0], ["합계", 5]]
    seen = look(shop, ["상품명", "재고"], *rows)
    assert [(r["name"], r["qty"]) for r in seen["rows"]] == [("라", 1200), ("마", 7), ("합계", 5)]
    assert seen["skipped"] == 3


def test_same_product_twice(shop):
    """같은 상품이 두 줄이면 더할지 고를지 몰라 뺀다."""
    shop.product("컵", stock=None)
    seen = look(shop, ["상품명", "재고"], ["컵", 3], ["컵 ", 4], ["병", 5])
    assert ([r["name"] for r in seen["rows"]], seen["twice"]) == (["병"], 1)


def test_two_names_of_one_product(shop):
    """긴 이름과 짧은 이름이 한 상품을 가리켜도 두 번 적힌 것이다."""
    long = shop.product("스테인리스 진공 보온병", stock=None)
    shop.patch(f"/api/products/{long}", {"short_name": "보온병"})
    rows = [["스테인리스 진공 보온병", 3], ["보온병", 4]]
    seen = look(shop, ["상품명", "재고"], *rows)
    assert (seen["rows"], seen["twice"]) == ([], 1)


def test_merged_name_cells(shop):
    """이름 칸을 합쳐 둔 표는 아래 옵션에도 같은 이름을 쓴다."""
    black = shop.product("텀블러", stock=None, option_name="검정")
    white = shop.product("텀블러", stock=None, option_name="흰색")
    seen = look(shop, ["상품명", "옵션", "재고"], ["텀블러", "검정", 5], [None, "흰색", 3])
    assert [r["product_id"] for r in seen["rows"]] == [black, white]


def test_alike_is_only_suggested(shop):
    """이름이 비슷하면 권하기만 한다. 색이 다른 것은 권하지 않는다."""
    black = shop.product("스텐 텀블러", stock=None, option_name="검정")
    shop.product("스텐 텀블러", stock=None, option_name="흰색")
    seen = look(shop, ["상품명", "재고"], ["텀블러 검정", 5], ["텀블러 분홍", 2])
    assert found(seen) == [("텀블러 검정", 5, None, black), ("텀블러 분홍", 2, None, None)]


def test_stopped_products_are_left_out(shop):
    """이제 안 파는 상품은 세지 않아도 되므로 묻지 않는다."""
    old = shop.product("옛날 컵", stock=None)
    shop.post(f"/api/products/{old}/stop")
    seen = look(shop, ["상품명", "재고"], ["옛날 컵", 5])
    assert (seen["rows"], seen["stopped"]) == ([], 1)


def test_choose_the_columns(shop):
    """칸을 못 찾으면 고르게 하고, 고르면 그 칸으로 읽는다."""
    head = ["물건", "창고", "개수"]
    seen = look(shop, head, ["컵", "1층", 4])
    assert (seen["rows"], [c["name"] for c in seen["columns"]]) == (None, head)
    columns = {"product": "물건", "option": None, "stock": "개수"}
    assert found(look(shop, head, ["컵", "1층", 4], columns=columns)) == [("컵", 4, None, None)]


def test_wrong_files(shop):
    """칸 이름이 없거나, 재고 칸이 숫자가 아니면 이유를 알려 준다."""
    assert look(shop, ["컵"], ["병"], status=422)["code"] == "NO_HEADER"
    head = ["상품명", "재고", "위치"]
    columns = {"product": "상품명", "option": None, "stock": "위치"}
    wrong = look(shop, head, ["컵", 3, "창고"], columns=columns, status=422)
    assert (wrong["code"], wrong["details"]["field"]) == ("WRONG_COLUMN", "stock")
    many = csv_file(["상품명", "재고"], *[["컵", 1]] * 10_001)
    assert "주문" not in look(shop, data=many, status=422)["message"]


def test_buyer_columns_are_never_read(shop):
    """판매 파일을 잘못 올려도 구매자 이름이 나오지 않는다. 구매자 칸이 없으면 "이름"은 상품이다."""
    seen = look(shop, ["이름", "연락처", "수량"], ["가짜구매자", "010-0000-1234", 1])
    assert (seen["rows"], "가짜구매자" in str(seen)) == (None, False)
    phones = look(
        shop,
        ["상품명", "수량"],
        ["010-0000-1234", 1],
        status=422,
    )
    assert phones["code"] == "WRONG_COLUMN" and "0000" not in str(phones)
    assert look(shop, ["이름", "수량"], ["컵", 4])["picked"]["product"] == "이름"


def test_shops_do_not_mix(open_shop):
    """다른 가게의 상품과는 견주지 않는다."""
    one, two = open_shop(1), open_shop(2)
    one.product("컵", stock=None)
    assert found(look(two, ["상품명", "재고"], ["컵", 4])) == [("컵", 4, None, None)]


# ----- 센 날의 재고로 적기 -----


def test_n2_counted_three_days_ago(shop):
    """N2: 3일 전에 센 100개는 하루 10개씩 빠져 70개다. 안 보낸 주문 3개가 있었으면 67개다."""
    cup, bottle = shop.product("컵", stock=None), shop.product("병", stock=None)
    put(shop, -3, (cup, 100, 0), (bottle, 100, 3))
    assert (stock(shop, cup), stock(shop, bottle)) == (70, 67)
    assert shop.read(cup)["stock"]["counted_on"] == day(-3)


def test_real_sales_after_the_count(shop, files, counted):
    """판매 파일이 있으면 센 날 뒤에 실제로 팔린 것을 뺀다."""
    product = counted(-31, 500)
    files.put(month(-30))
    put(shop, -3, (product, 100, 0))
    assert stock(shop, product) == 70  # 이틀은 실제 10개씩, 오늘은 어림 10개


def test_sales_on_that_day_are_asked(shop, files, counted):
    """파일에 시각이 있어도 언제 셌는지 모르니, 센 날 더 팔렸는지 묻는다."""
    product = counted(-31, 500)
    rows = month(-30)
    files.put([[*r[:4], f"{r[4]} 14:30:00", *r[5:]] for r in rows])
    put(shop, -3, (product, 100, 0))
    asked = shop.get("/api/sales/todo")["days"]
    assert [(d["on"], d["items"][0]["qty"]) for d in asked] == [(day(-3), 10)]
    assert asked[0]["items"][0]["counted_at"] is None


def test_later_count_is_kept(shop):
    """그 뒤에 이미 센 상품이 하나라도 있으면 아무것도 적지 않고 어느 것인지 알려 준다."""
    cup, bottle = shop.product("컵", stock=40), shop.product("병", stock=None)
    error = put(shop, -3, (cup, 100, 0), (bottle, 5, 0), status=409)
    assert (error["code"], error["details"]) == ("COUNTED_LATER", [{"product_id": cup}])
    assert (stock(shop, cup), shop.read(bottle)["stock"]) == (40, None)
    put(shop, 0, (cup, 30, 0))  # 같은 날이면 나중에 적은 것이 이긴다
    assert stock(shop, cup) == 30


@pytest.mark.parametrize("on", [1, -31])
def test_days_out_of_range(shop, on):
    """내일이나 한 달이 넘은 날은 받지 않는다."""
    cup = shop.product("컵", stock=None)
    put(shop, on, (cup, 5, 0), status=422)


def test_unusual_is_asked(shop):
    """90일치가 넘으면 저장하기 전에 묻는다."""
    cup = shop.product("컵", stock=None)
    body = {"items": [{"product_id": cup, "shelf_qty": 5000, "unshipped_qty": 0}]}
    error = shop.post("/api/stock/counts", body | {"counted_on": day(-1)}, 409)
    assert (error["code"], error["details"][0]["product_id"]) == ("UNUSUAL_STOCK", cup)


def test_more_than_five_hundred(shop):
    """옵션이 많은 가게도 한 번에 적는다. 일부만 적힌 채로 끝나지 않는다."""
    ids = []
    for start in (0, 300):
        items = [{"name": f"상품{start + n}", "sales_qty": 1, "sales_days": 1} for n in range(300)]
        ids += [p["id"] for p in shop.post("/api/products", {"items": items})["products"]]
    assert len(put(shop, -1, *((i, 5, 0) for i in ids))["products"]) == 600


def test_sales_file_is_refused(shop):
    """판매 파일을 잘못 올리면 주문 수량을 재고로 읽지 않고 알려 준다."""
    for head in (["상품주문번호", "상품명", "수량", "수취인명"], ["주문번호", "등록상품명", "구매수"]):
        assert look(shop, head, ["1", "컵", 2, "가짜"][: len(head)], status=422)["code"] == "SALES_FILE"


# ----- 다른 기능과 겹칠 때 -----


@pytest.mark.parametrize(("on", "expected"), [(-3, 170), (-2, 80), (-1, 90)])
def test_arrival_before_the_file(shop, set_day, on, expected):
    """이틀 전에 100개가 왔다. 그 전에 센 재고에는 더하고, 그날이나 뒤에 센 재고에는 이미 들어 있다."""
    supplier = shop.supplier()
    product = shop.product("컵", stock=None, supplier=supplier)
    set_day(-2)
    line = {"product_id": product, "qty": 100, "unit_price": 3000}
    shop.arrive(shop.direct(supplier, [line], ordered_on=day(-2)), in_count=None)
    set_day(0)
    put(shop, on, (product, 100, 0))
    assert stock(shop, product) == expected
    assert shop.read(product)["history"][0]["stock_after"] == expected  # 내역의 마지막도 같다


def test_moved_product_must_be_counted_again(shop, files, counted):
    """이름을 옮겨 못 쓰게 된 재고보다 옛날 재고는 받지 않고, 그날 뒤의 재고는 받는다."""
    product = counted(-1, 50, daily=0)
    files.put([order(1, -5, 1)])
    files.put([order(2, -4, 1, "다른 컵")], "coupang", links={"다른 컵": product})
    move(shop, product, None)  # 다른 상품이 섞여 있던 재고라 다시 세야 한다
    assert shop.read(product)["stock"] is None
    assert put(shop, -3, (product, 9, 0), status=409)["code"] == "COUNTED_LATER"
    put(shop, 0, (product, 9, 0))
    assert stock(shop, product) == 9


def test_return_after_the_file(shop, files, counted):
    """파일로 넣은 재고에도 반품을 묻고, 답하면 더한다."""
    product = counted(-31, 500, daily=0)
    files.put([order(1, -10, 3, status="반품완료"), order(2, -1, 1, "다른 컵")])
    put(shop, -3, (product, 40, 0))
    row = shop.get("/api/sales/todo")["returns"][0]
    assert (row["qty"], row["counted_on"], row["counted_at"]) == (3, day(-3), None)


@pytest.mark.parametrize(("on", "status"), [(-3, 409), (-1, 409), (0, 200)])
def test_count_from_before_the_move(shop, files, counted, set_day, on, status):
    """어제 이름을 옮긴 상품에는 옮기기 전에 셌을 수 있는 재고를 넣지 않는다."""
    product = counted(-5, 50, daily=0)
    set_day(-1)
    files.put([order(1, -5, 1)])
    files.put([order(2, -4, 1, "다른 컵")], "coupang", links={"다른 컵": product})
    move(shop, product, None)
    set_day(0)
    put(shop, on, (product, 9, 0), status=status)
    assert (shop.read(product)["stock"] is None) == (status == 409)


def test_return_already_counted_twice(shop, files, counted):
    """5일 전 재고에 이미 든 반품은 그 뒤에 센 재고에도 들어 있다. 내역도 같다."""
    product = counted(-5, 10, daily=0)
    files.put([order(1, -10, 3, status="반품완료"), order(2, -6, 1, "다른 컵")])
    answer(shop, in_count=True)
    put(shop, -5, (product, 12, 0))  # 같은 날의 재고를 파일로 고쳐도
    assert stock(shop, product) == 12
    put(shop, -3, (product, 10, 0))
    assert (stock(shop, product), shop.read(product)["history"][0]["stock_after"]) == (10, 10)


def test_file_counted_today(shop, files, counted, set_day):
    """오늘 센 파일도 몇 시에 셌는지 모른다. 오늘 판매가 들어오면 센 뒤의 것인지 묻는다."""
    product = counted(-5, 50, daily=0)
    put(shop, 0, (product, 10, 0))
    set_day(1)
    row = order(1, 0, 3)
    files.put([[*row[:4], f"{row[4]} 11:30:00", *row[5:]]])
    assert [d["on"] for d in shop.get("/api/sales/todo")["days"]] == [day(0)]


@pytest.mark.parametrize("goods", ["상품명", "품목", "제품 이름"])
def test_name_beside_goods(shop, goods):
    """상품 이름 칸이 따로 있으면 "이름"은 사람 이름일 수 있어 읽지 않는다."""
    columns = {"product": goods, "option": "이름", "stock": "재고"}
    seen = look(shop, [goods, "이름", "재고"], ["컵", "가짜구매자", 3], columns=columns, status=422)
    assert seen["code"] == "WRONG_COLUMN"
    assert "가짜구매자" not in str(seen)


def test_name_beside_code(shop):
    """상품 코드만 있으면 "이름"은 상품 이름이다."""
    assert look(shop, ["상품코드", "이름", "재고"], ["A1", "컵", 3])["picked"]["product"] == "이름"
