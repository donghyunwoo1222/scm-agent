"""그만 판 상품이 다시 팔리면 "다시 파나요?"를 한 번 묻는다. 01 문서 6-3절."""

import pytest  # 테스트 도구
from sqlalchemy import text  # SQL 문장

from tests.shop import test_sales  # 판매 파일 화면
from tests.shop.conftest import day  # 날짜
from tests.shop.test_sales import order, stock  # 주문 줄, 재고

files, counted = test_sales.files, test_sales.counted  # 같은 준비 작업을 쓴다
TODO = "/api/sales/todo"  # 확인할 것


@pytest.fixture
def stopped(shop, files, counted, set_day) -> int:
    """5일 전에 그만 판 상품. 재고는 100이고 그날까지 팔린 기록이 있다."""
    product = counted(-10, 100, daily=0)
    set_day(-5)
    files.put([order(1, -8, 2)])
    shop.post(f"/api/products/{product}/stop")
    set_day(0)
    return product


def asked(shop) -> list[tuple]:
    """묻고 있는 (상품, 멈춘 뒤 팔린 수)."""
    return [(row["product_id"], row["qty"]) for row in shop.get(TODO)["resell"]]


def answer(shop, product: int, yes: bool, status=200) -> dict:
    """다시 파는지 답한다."""
    return shop.post(f"{TODO}/resell", {"product_id": product, "yes": yes}, status)


def test_only_sales_after_the_stop(shop, files, stopped):
    """멈춘 날까지의 판매는 묻지 않고, 그 뒤에 팔린 3개만 묻는다."""
    files.put([order(1, -8, 2), order(2, -5, 4)])  # 멈춘 날은 멈추기 전인지 뒤인지 모른다
    assert asked(shop) == []
    files.put([order(3, -2, 3)])
    row = shop.get(TODO)["resell"][0]
    assert (row["product_id"], row["qty"], row["stopped_on"]) == (stopped, 3, day(-5))


def test_yes_sells_again(shop, files, stopped):
    """ "네"면 다시 판다. 그동안 팔린 것도 재고에서 빠져 있다."""
    files.put([order(3, -2, 3)])
    assert answer(shop, stopped, True)["todo"]["resell"] == []
    assert (shop.read(stopped)["status"], stock(shop, stopped)) == ("active", 95)


def test_no_is_asked_once(shop, files, stopped, set_day):
    """ "아니요"면 또 팔려도 묻지 않는다. 다시 팔다가 또 멈추면 그 뒤의 판매를 묻는다."""
    files.put([order(3, -2, 3)])
    answer(shop, stopped, False)
    files.put([order(4, -1, 1)])
    assert (asked(shop), shop.read(stopped)["status"]) == ([], "stopped")
    shop.post(f"/api/products/{stopped}/restart")
    shop.post(f"/api/products/{stopped}/stop")
    assert asked(shop) == []  # 앞의 판매는 새로 멈추기 전이다
    set_day(3)
    files.put([order(5, 2, 1)])
    assert asked(shop) == [(stopped, 1)]


def test_cancelled_and_undone(shop, files, stopped):
    """취소됐거나 되돌린 파일의 판매는 묻지 않는다."""
    files.put([order(3, -2, 3), order(4, -1, 1, "다른 컵")])
    file = files.put([order(3, -2, 3, status="취소완료"), order(4, -1, 1, "다른 컵")])
    assert asked(shop) == []
    files.undo(file)
    assert asked(shop) == [(stopped, 3)]


def test_changed_elsewhere(shop, files, stopped):
    """다른 기기에서 먼저 답했으면 다시 확인하게 한다."""
    files.put([order(3, -2, 3)])
    shop.post(f"/api/products/{stopped}/restart")
    assert answer(shop, stopped, False, 409)["code"] == "TODO_CHANGED"
    assert shop.read(stopped)["status"] == "active"


def test_other_shop(open_shop):
    """다른 가게의 상품에는 답할 수 없다."""
    one, two = open_shop(1), open_shop(2)
    answer(two, one.product(), True, 404)


def test_uncounted_product(shop, files, counted):
    """안 센 상품도 묻는다. "네"라고 하면 안 센 상품으로 돌아온다."""
    product = shop.product(stock=None)
    shop.post(f"/api/products/{product}/stop")
    shop.db.execute(text(f"UPDATE products SET stopped_on = '{day(-5)}' WHERE id = {product}"))
    shop.db.commit()
    files.put([order(1, -2, 3)])
    assert asked(shop) == [(product, 3)]
    answer(shop, product, True)
    assert (shop.read(product)["status"], shop.read(product)["stock"]) == ("active", None)


def test_merged_product_is_not_asked(shop, files, counted):
    """합쳐서 멈춘 상품은 판매가 남은 상품으로 옮겨 가서 묻지 않는다. 옮긴 곳이 멈춰 있었으면 다시 판다."""
    old, new = counted(-10, 100, daily=0), counted(-10, 50, name="보온병", daily=0)
    shop.post(f"/api/products/{old}/stop")
    files.put([order(1, -2, 3, "보온병")])
    item = shop.read(new)["mall_items"][0]
    count = {"product_id": old, "shelf_qty": 60, "unshipped_qty": 0, "confirm_unusual": True}
    body = {"from_id": new, "to_id": old, "counts": [count]}
    shop.post(f"/api/sales/items/{item['id']}/move", body)
    assert (asked(shop), shop.read(old)["status"]) == ([], "active")
