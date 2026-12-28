"""보류 세 가지와 이제 안 팔아요. 01 문서 6-3절."""

import pytest  # 테스트 도구

from app.models import ProductHold, Suggestion  # 표
from tests.shop.conftest import day  # 날짜


def hold(shop, product, reason="later", status=200, **values):
    """미룬다."""
    return shop.post("/api/holds", {"product_ids": [product], "reason": reason, **values}, status)


def back_on(shop, set_day, product, start: int) -> int:
    """start일부터 날마다 오늘 화면을 열어 다시 제안되는 날을 찾는다."""
    for n in range(start, start + 20):
        set_day(n)
        if product in shop.items():
            return n
    raise AssertionError("다시 제안되지 않았다")


@pytest.mark.parametrize("reason", ["later", "skip_once"])
@pytest.mark.parametrize(("stock", "back", "left"), [(80, 3, 50), (40, 1, 30)])
def test_n89_later(shop, set_day, reason, stock, back, left):
    """N89: 재고 80에서 미루면 50인 날, 40에서 미루면 다음 날 다시 170개를 제안한다."""
    product = shop.product(stock=stock)
    assert product in shop.items()
    hold(shop, product, reason)
    assert shop.rows(Suggestion)[0].status == "held"
    assert product not in shop.items()
    assert shop.read(product)["hold"] == {"reason": reason, "until_on": day(back)}
    assert back_on(shop, set_day, product, 1) == back
    item = shop.items()[product]
    assert (item["order_qty"], item["stock_expected"]) == (170, left)
    assert shop.rows(ProductHold)[0].ended_at is not None


@pytest.mark.parametrize(
    ("weekend", "stock", "held", "back"),
    [
        (False, 80, 3, 4),  # 목요일에 미룸, 마지막 날이 일요일 → 금요일
        (True, 70, 3, 5),  # 목요일에 미룸, 마지막 날이 토요일 → 그날
        (False, 10, 3, 4),  # 이미 늦은 상품을 목요일에 미룸 → 다음 날
        (False, 10, 4, 7),  # 금요일에 미룸 → 월요일
        (False, 10, 5, 7),  # 토요일에 미룸 → 월요일
        (False, 10, 6, 7),  # 일요일에 미룸 → 월요일
        (True, 10, 4, 5),  # 주말에도 오는 거래처는 금요일에 미루면 토요일
    ],
)
def test_weekend_table(shop, set_day, weekend, stock, held, back):
    """6-3절의 표: 주말에 오는 거래처와 안 오는 거래처."""
    set_day(held)
    supplier = shop.supplier(lead_days=5, count_weekends=weekend, delivers_weekend=weekend)
    product = shop.product(stock=stock, supplier=supplier)
    assert product in shop.items()
    hold(shop, product)
    assert back_on(shop, set_day, product, held + 1) == back


def test_hold_ends_early_when_stock_drops(shop, set_day):
    """보류 중에 다시 세어 재고가 줄었으면 더 일찍 끝난다."""
    product = shop.product(stock=80)
    hold(shop, product)
    set_day(1)
    assert product not in shop.items()
    shop.count(product, 50)  # 3일 뒤가 아니라 오늘이 마지막 날이 된다
    assert shop.items()[product]["order_qty"] == 170


def test_n60_supplier_is_out(shop, set_day):
    """N60: 10일 뒤에 들어오면 9일째까지 조용하고 10일째에 다시 계산한다."""
    product = shop.product(stock=30)
    hold(shop, product, "supplier_out", until_on=day(10))
    assert shop.read(product)["stockout_on"] == day(3)  # 품절 예상은 계속 보인다
    assert back_on(shop, set_day, product, 0) == 10


def test_supplier_is_out_without_date(shop, set_day):
    """언제 들어올지 모르면 7일 뒤에 다시 묻는다."""
    product = shop.product(stock=30)
    hold(shop, product, "supplier_out")
    assert back_on(shop, set_day, product, 0) == 7


def test_n61_stop_and_restart(shop, set_day):
    """N61: 이제 안 팔아요를 누르면 재고가 0이 돼도 조용하고, 다시 팔면 다시 계산한다."""
    product = shop.product(stock=30)
    shop.today()
    assert shop.post(f"/api/products/{product}/stop")["status"] == "stopped"
    assert shop.rows(Suggestion)[0].status == "ended"
    set_day(5)
    today = shop.today()
    assert (today["groups"], today["upcoming"], today["count"]["total"]) == ([], [], 0)
    seen = shop.read(product)
    assert (seen["stock"]["expected"], seen["due"], seen["next_due_on"]) == (0, False, None)
    shop.post(f"/api/products/{product}/restart")
    assert shop.items()[product]["order_qty"] == 170


def test_stop_waits_for_unsent_letter(shop):
    """안 보낸 글에 든 상품은 못 멈추고, 글에서 빼면 멈춘다."""
    supplier = shop.supplier()
    product = shop.product(supplier=supplier)
    order = shop.approve(supplier, product)
    error = shop.post(f"/api/products/{product}/stop", status=409)
    assert error["code"] == "ALREADY_APPROVED"
    assert error["details"] == [{"product_id": product, "order_id": order["id"]}]
    assert shop.read(product)["status"] == "active"  # 상태는 그대로다
    line = order["lines"][0]
    shop.post(f"/api/order-lines/{line['id']}/cancel", {"version": line["version"]})
    assert shop.post(f"/api/products/{product}/stop")["status"] == "stopped"


def test_stop_keeps_incoming(shop):
    """오는 중인 100개는 그만 팔아도 그대로 온다."""
    supplier = shop.supplier()
    product = shop.product(supplier=supplier)
    order = shop.direct(supplier, [{"product_id": product, "qty": 100}])
    stopped = shop.post(f"/api/products/{product}/stop")
    assert (stopped["status"], stopped["incoming_qty"]) == ("stopped", 100)
    shop.arrive(order)  # 도착도 적을 수 있다
    assert shop.stock(product) == (150, 0)


def test_held_items_are_listed_in_group(shop):
    """같은 거래처에서 미룬 상품은 묶음 아래에 따로 보인다."""
    supplier = shop.supplier()
    due, held = shop.product("A", supplier=supplier), shop.product("B", supplier=supplier)
    hold(shop, held, "skip_once")
    group = shop.today()["groups"][0]
    assert [item["product_id"] for item in group["items"]] == [due]
    assert group["held"] == [
        {
            "product_id": held,
            "name": "B",
            "option_name": None,
            "reason": "skip_once",
            "until_on": day(1),
        }
    ]
    shop.post("/api/holds/end", {"product_ids": [held]})
    assert held in shop.items()


def test_ordering_ends_the_hold(shop, set_day):
    """미룬 상품을 직접 주문했으면 보류도 끝난다. 남아 있으면 다음 제안이 늦어진다."""
    supplier = shop.supplier()
    product = shop.product(stock=80, supplier=supplier)
    hold(shop, product)
    shop.direct(supplier, [{"product_id": product, "qty": 10}])
    assert shop.read(product)["hold"] is None
    hold(shop, product, "supplier_out")
    other = shop.supplier("다른상사")
    shop.direct(other, [{"product_id": product, "qty": 10}])  # 원래 거래처에는 아직 없다
    assert shop.read(product)["hold"]["reason"] == "supplier_out"


def test_wrong_hold(shop):
    """들어오는 날은 물건이 없을 때만, 내일부터 적는다. 새로 미루면 앞의 것은 끝난다."""
    product = shop.product()
    assert hold(shop, product, "later", 422, until_on=day(3))["code"] == "VALIDATION_ERROR"
    assert hold(shop, product, "supplier_out", 422, until_on=day(0))["code"] == "VALIDATION_ERROR"
    hold(shop, product, "later")
    hold(shop, product, "supplier_out", until_on=day(3))
    assert [row.ended_at is None for row in shop.rows(ProductHold)] == [False, True]
