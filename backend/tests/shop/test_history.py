"""재고 내역. 통장처럼 앞 줄의 재고에 바뀐 수량을 더하면 다음 줄의 재고가 된다."""

from itertools import pairwise  # 이웃한 두 줄씩 꺼내는 도구

from tests.shop.conftest import day  # 날짜


def brief(rows: list[dict]) -> list[tuple]:
    """(날짜, 종류, 바뀐 수량, 그때 재고)만 본다."""
    return [(row["on"], row["kind"], row["change"], row["stock_after"]) for row in rows]


def test_history_reads_like_a_bankbook(shop, set_day):
    """세기, 예상 판매, 도착, 정정이 최근 것부터 나오고 마지막 재고가 상품 화면과 같다."""
    supplier = shop.supplier()
    product = shop.product(stock=53, unshipped_qty=3, supplier=supplier)
    order = shop.direct(supplier, [{"product_id": product, "qty": 100}])
    set_day(2)
    batch = shop.arrive(order, (40, 2), arrived_on=day(1))["batch_id"]  # 어제 왔다
    assert shop.stock(product)[0] == 68
    shop.undo_receipt(batch)
    shop.count(product, 25)
    rows = shop.read(product)["history"]
    assert brief(rows) == [
        (day(2), "count", -5, 25),
        (day(2), "void", -38, 30),
        (day(2), "sale_estimate", -10, 68),
        (day(1), "receipt", 38, 78),
        (day(1), "sale_estimate", -10, 40),
        (day(0), "count", None, 50),  # 처음 세기 전 재고는 모른다
    ]
    assert [row["order_id"] for row in rows] == [None, order["id"], None, order["id"], None, None]
    assert (rows[5]["note"], rows[3]["note"]) == ("선반 53개, 안 보낸 주문 3개", "불량 2개")
    assert (rows[0]["product_id"], rows[0]["name"]) == (product, "텀블러")
    assert shop.stock(product)[0] == rows[0]["stock_after"]


def test_history_matches_stock_when_empty_or_fraction(shop, set_day):
    """재고가 0이 되는 상품과 하루 6.7개 팔리는 상품도 줄마다 더하면 맞는다."""
    supplier = shop.supplier()
    cup = shop.product("컵", stock=5, supplier=supplier)
    tea = shop.product("차", stock=30, supplier=supplier)
    shop.patch(f"/api/products/{tea}", {"sales_qty": 47, "sales_days": 7})
    order = shop.direct(supplier, [{"product_id": cup, "qty": 40}])
    batches = [shop.arrive(order, 20)]
    batches.append(shop.arrive(batches[0]["order"], 20))
    set_day(3)
    assert shop.stock(cup)[0] == 15
    for done in reversed(batches):
        shop.undo_receipt(done["batch_id"])
    rows = shop.get("/api/history")["rows"]
    assert [row["on"] for row in rows] == sorted((row["on"] for row in rows), reverse=True)
    for product in (cup, tea):
        mine = shop.get(f"/api/history?product_id={product}")["rows"]
        assert mine == [row for row in rows if row["product_id"] == product]
        for new, old in pairwise(mine):
            assert new["stock_after"] == old["stock_after"] + new["change"]
        assert mine[0]["stock_after"] == shop.stock(product)[0]
    voids = [r for r in shop.get(f"/api/history?product_id={cup}")["rows"] if r["kind"] == "void"]
    # 20개를 되돌리면 이미 다 떨어진 상품이다. 15개만 줄고 나머지는 0개에서 멈춘다
    assert brief(voids) == [(day(3), "void", 0, 0), (day(3), "void", -15, 0)]


def test_history_kinds_and_unknown_stock(shop):
    """종류로 고르고, 안 센 상품의 재고는 0이 아니라 모름이다."""
    supplier = shop.supplier()
    product = shop.product(stock=None, supplier=supplier)
    counted = shop.product("머그컵", supplier=supplier)
    order = shop.direct(supplier, [{"product_id": p, "qty": 40} for p in (product, counted)])
    batch = shop.arrive(order, in_count=True)["batch_id"]
    shop.undo_receipt(batch)

    def rows(kind: str) -> dict[int, list[tuple]]:
        found = shop.get(f"/api/history?kind={kind}")["rows"]
        return {p: brief(r for r in found if r["product_id"] == p) for p in (product, counted)}

    assert rows("receipt") == {  # 정정은 도착과 함께 보인다
        product: [(day(0), "void", -40, None), (day(0), "receipt", 40, None)],
        counted: [(day(0), "void", 0, 50), (day(0), "receipt", 0, 50)],  # 센 재고에 들어 있었다
    }
    assert rows("count") == {product: [], counted: [(day(0), "count", None, 50)]}
    assert rows("sale") == {product: [], counted: []}
    assert shop.get("/api/history?kind=other", 422)["code"] == "VALIDATION_ERROR"


def test_arrival_before_last_count(shop, set_day):
    """세기 전에 온 물건을 나중에 적으면, 내역에서는 온 날에 늘어난 것으로 보인다."""
    supplier = shop.supplier()
    product = shop.product(stock=10, daily=0, supplier=supplier)
    order = shop.direct(supplier, [{"product_id": product, "qty": 5}])
    set_day(2)
    shop.count(product, 15)  # 어제 온 5개가 들어 있다
    shop.arrive(order, 5, arrived_on=day(1))  # 도착은 센 뒤에 적었다
    assert brief(shop.read(product)["history"]) == [
        (day(2), "count", 0, 15),  # 세면서 늘어난 것이 아니다
        (day(1), "receipt", 5, 15),
        (day(0), "count", None, 10),
    ]
    assert shop.stock(product)[0] == 15  # 두 번 더하지 않는다
