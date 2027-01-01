"""사업장 기본값, 거래처, 상품, 재고 세기."""

import pytest  # 테스트 도구

from app.models import Product, StockEvent  # 표
from app.shop.views import daily_text  # 판매량을 글로
from tests.shop.conftest import day  # 날짜


def test_me_and_workspace(shop):
    """기본값을 고친다. 걸리는 날만 보내면 주말을 세는 방법은 서버가 정한다."""
    me = shop.get("/api/me")
    assert (me["today"], me["setup_done"], len(me["account_key"])) == (day(0), True, 16)
    for lead, count in ((30, True), (10, False), (11, True)):
        saved = shop.patch("/api/workspace", {"lead_days": lead})["workspace"]
        assert (saved["lead_days"], saved["count_weekends"]) == (lead, count)
    saved = shop.patch(
        "/api/workspace", {"lead_days": 30, "count_weekends": False, "name": " 가게 "}
    )
    assert saved["workspace"]["count_weekends"] is False
    assert saved["workspace"]["name"] == "가게"
    for wrong in ({"lead_days": 0}, {"safety_days": 2}, {"name": None}, {"name": "가\n게"}):
        assert shop.patch("/api/workspace", wrong, 422)["code"] == "VALIDATION_ERROR"


def test_account_key_differs(open_shop):
    """계정마다 다르고, 같은 계정이면 늘 같다."""
    keys = [open_shop(n).get("/api/me")["account_key"] for n in (1, 2, 1)]
    assert keys[0] == keys[2] != keys[1]


def test_arrival_preview(shop):
    """N85: 30일이라고 답하면 달력으로 센 날을 바로 보여 준다."""
    assert shop.get("/api/arrival?lead_days=30") == {
        "ordered_on": day(0),
        "arrival_on": "2027-01-27",
        "wait_days": 30,
        "count_weekends": True,
    }
    assert shop.get("/api/arrival?lead_days=5&delivers_weekend=true")["wait_days"] == 5
    assert shop.get("/api/arrival?lead_days=5")["wait_days"] == 7  # 주말에 안 오면 1월 4일


def test_suppliers(shop):
    """비어 있는 칸은 null로 주고, 도착일은 사업장 값을 넣어 센다. 같은 이름은 막는다."""
    first = shop.post("/api/suppliers", {"name": "하늘상사"})
    assert (first["lead_days"], first["arrival_on"], first["wait_days"]) == (None, day(5), 5)
    error = shop.post("/api/suppliers", {"name": " 하늘상사 "}, 409)
    assert (error["code"], error["details"]) == ("DUPLICATE_SUPPLIER", {"id": first["id"]})
    second = shop.post("/api/suppliers", {"name": "바다상사", "lead_days": 30})
    assert (second["count_weekends"], second["wait_days"]) == (True, 30)
    path = f"/api/suppliers/{second['id']}"
    assert shop.patch(path, {"name": "하늘상사"}, 409)["code"] == "DUPLICATE_SUPPLIER"
    changed = shop.patch(path, {"name": "바다상사", "lead_days": None, "min_order_amount": 600_000})
    assert (changed["lead_days"], changed["count_weekends"], changed["wait_days"]) == (
        None,
        None,
        5,
    )
    names = [row["name"] for row in shop.get("/api/suppliers")["suppliers"]]
    assert names == ["바다상사", "하늘상사"]


def test_supplier_choice_changes_qty(shop):
    """N22: 하루 15개, 재고 75. 2일 거래처로 정하면 255개에서 210개로 바뀐다."""
    product = shop.product(stock=75, daily=15)
    assert shop.items()[product]["order_qty"] == 255
    supplier = shop.supplier(lead_days=2)
    shop.post("/api/products/assign", {"supplier_id": supplier, "product_ids": [product]})
    assert shop.items()[product]["order_qty"] == 210


def test_product_not_counted_yet(shop):
    """N77: 안 센 상품의 재고는 0이 아니라 null이고, 제안하지 않는다. 기준 수는 보여 준다."""
    product = shop.product(stock=None)
    seen = shop.read(product)
    assert (seen["stock"], seen["reorder_point"], seen["due"]) == (None, 80, False)
    assert (seen["stockout_on"], seen["days_left"], seen["next_due_on"]) == (None, None, None)
    assert shop.items() == {}
    shop.count(product, 50)
    seen = shop.read(product)
    assert seen["stock"] == {
        "expected": 50,
        "counted": 50,
        "counted_on": day(0),
        "as_of": day(0),
        "needs_count": False,
        "mismatch": False,
    }
    assert (seen["stockout_on"], seen["days_left"], seen["due"]) == (day(5), 5, True)


def test_unshipped_orders_are_taken_off(shop):
    """N70: 선반 50개, 안 보낸 주문 3개면 재고 47. 안 보낸 주문이 더 많으면 0개로 본다."""
    product = shop.product(unshipped_qty=3)
    assert shop.read(product)["stock"]["counted"] == 47
    item = {"product_id": product, "shelf_qty": 2, "unshipped_qty": 5}
    shop.post("/api/stock/counts", {"items": [item]})
    assert shop.read(product)["stock"]["counted"] == 0
    saved = [(row.quantity, row.shelf_qty, row.unshipped_qty) for row in shop.rows(StockEvent)]
    assert saved == [(47, 50, 3), (0, 2, 5)]  # 앞의 기록도, 두 숫자도 그대로 남는다


def test_n76_unusual_stock(shop):
    """N76: 하루 5개 상품에 500개를 적으면 "100일치예요. 맞나요?" 450개는 묻지 않는다."""
    a, b = shop.product("A", daily=5), shop.product("B", daily=5)
    items = [
        {"product_id": a, "shelf_qty": 500, "unshipped_qty": 0},
        {"product_id": b, "shelf_qty": 450, "unshipped_qty": 0},
    ]
    error = shop.post("/api/stock/counts", {"items": items}, 409)
    assert (error["code"], error["message"]) == ("UNUSUAL_STOCK", "100일치예요. 맞나요?")
    assert error["details"] == [{"product_id": a, "days": 100}]
    assert shop.read(b)["stock"]["counted"] == 50  # 하나라도 이상하면 모두 적지 않는다
    items[0]["confirm_unusual"] = True
    products = shop.post("/api/stock/counts", {"items": items})["products"]
    assert [row["stock"]["counted"] for row in products] == [500, 450]


def test_add_many_products(shop):
    """여러 개를 한 번에 넣고, 하나라도 틀리면 모두 넣지 않는다."""
    one = {"name": "양말", "sales_qty": 70, "sales_days": 7}
    items = [{**one, "option_name": "검정", "shelf_qty": 80}, {**one, "option_name": "흰색"}]
    black, white = shop.post("/api/products", {"items": items})["products"]
    assert black["group_id"] == white["group_id"]  # 이름은 한 번만 적힌다
    assert (black["daily_text"], black["source"]) == ("하루 10개", "assumed")
    new = {**one, "option_name": "파랑"}
    error = shop.post("/api/products", {"items": [new, items[0]]}, 409)
    assert error["code"] == "DUPLICATE_PRODUCT"
    shop.post("/api/products", {"items": [new, new]}, 409)  # 한 요청 안에 두 번
    error = shop.post("/api/products", {"items": [new, {**one, "shelf_qty": 5000}]}, 409)
    assert (error["code"], error["details"]) == ("UNUSUAL_STOCK", [{"index": 1, "days": 500}])
    assert len(shop.rows(Product)) == 2


def test_options_that_look_the_same(shop):
    """칸 이름을 빼면 같아지는 옵션은 보낼 글에서 구분할 수 없어 막는다."""
    shop.product("텀블러", option_name="색상: 검정")
    white = shop.product("텀블러", option_name="흰색")
    item = {"name": "텀블러", "option_name": "검정", "sales_qty": 1, "sales_days": 1}
    assert shop.post("/api/products", {"items": [item]}, 409)["code"] == "DUPLICATE_PRODUCT"
    error = shop.patch(f"/api/products/{white}", {"option_name": "검정"}, 409)
    assert error["code"] == "DUPLICATE_PRODUCT"


def test_change_product(shop):
    """짧은 이름은 옵션이 함께 쓴다. 다른 상품과 이름이 같아지면 막는다."""
    a = shop.product("스테인리스 진공 텀블러", option_name="검정")
    b = shop.product("스테인리스 진공 텀블러", option_name="흰색")
    c = shop.product("머그컵")
    path = f"/api/products/{a}"
    assert shop.patch(path, {"short_name": "텀블러"})["display_name"] == "텀블러"
    assert shop.read(b)["display_name"] == "텀블러"
    for name in ("텀블러", "스테인리스 진공 텀블러"):
        error = shop.patch(f"/api/products/{c}", {"short_name": name}, 409)
        assert error["code"] == "DUPLICATE_NAME"
    error = shop.patch(path, {"option_name": "흰색"}, 409)
    assert error["code"] == "DUPLICATE_PRODUCT"
    changed = shop.patch(path, {"sales_qty": 200, "sales_days": 30, "box_size": 50})
    assert (changed["daily_text"], changed["box_size"]) == ("하루 6.7개", 50)
    assert shop.patch(path, {"sales_qty": 200}, 422)["code"] == "VALIDATION_ERROR"
    assert shop.patch(path, {"unit_price": None})["unit_price"] is None  # 다시 "가격 모름"


@pytest.mark.parametrize(
    ("qty", "days", "text"),
    [(10, 1, "하루 10개"), (1200, 1, "하루 1,200개"), (200, 30, "하루 6.7개"), (0, 1, "하루 0개")]
    + [(5, 7, "하루 0.7개"), (1, 30, "한 달에 1개")],
)
def test_daily_text(qty, days, text):
    """하루 판매량을 읽기 쉽게 적는다."""
    from fractions import Fraction  # 소수 오차가 없는 분수

    assert daily_text(Fraction(qty, days)) == text


def test_cleaned_names_must_differ(shop):
    """광고 문구를 빼면 같아지는 이름은 막고, 다른 괄호로 구분되는 이름은 받는다."""
    shop.product("와플 행주")
    item = {"name": "[무료배송] 와플 행주", "sales_qty": 10, "sales_days": 1}
    assert shop.post("/api/products", {"items": [item]}, 409)["code"] == "DUPLICATE_NAME"
    names = ["[10개입] 면봉", "[100개입] 면봉"]
    products = [shop.product(name, set_answer={"unit": "set"}) for name in names]  # 재고는 세트로 센다
    assert [shop.read(product)["display_name"] for product in products] == names  # 두 이름이 다르게 남는다
