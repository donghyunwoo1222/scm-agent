"""오늘 화면, 미리 보기, 승인 직전 확인."""

import pytest  # 테스트 도구
from sqlalchemy import event  # DB에 보내는 문장을 엿보는 도구

from app.db import engine  # DB 연결
from app.models import Suggestion  # 표
from tests.shop.conftest import day  # 날짜

WEEKDAYS = {"count_weekends": False, "delivers_weekend": False}  # 주말에 안 오는 거래처


def test_item_has_everything_before_approval(shop):
    """승인 전에 상품, 수량, 금액, 이유, 자료 기준일이 모두 보인다."""
    supplier = shop.supplier(min_order_amount=600_000)
    product = shop.product("아주 긴 이름의 텀블러 세트", supplier=supplier, option_name="검정",  # 옵션이 있는 상품
                           set_answer={"unit": "piece", "per_sale": 1})  # 재고는 낱개로 센다
    today = shop.today()
    group = today["groups"][0]
    assert {k: group[k] for k in ("supplier", "arrival_on", "order_by", "urgent", "due_count")} == {
        "supplier": {"id": supplier, "name": "하늘상사"},
        "arrival_on": day(5),
        "order_by": day(0),  # 재고 50개, 5일 걸리면 오늘이 마지막 날이다
        "urgent": False,
        "due_count": 1,
    }
    assert group["minimum"] == {"amount": 600_000, "short_by": 90_000}  # N74
    item = group["items"][0]
    assert item.pop("lines") == [
        {"kind": "until_arrival", "days": 5, "qty": 50},
        {"kind": "after_arrival", "days": 14, "qty": 140},
        {"kind": "safety", "days": 3, "qty": 30},
        {"kind": "stock", "days": None, "qty": -50},
    ]
    assert item.pop("group_id") > 0
    assert item == {
        "product_id": product,
        "name": "아주 긴 이름의 텀블러 세트",
        "needs_short_name": True,
        "option_name": "검정",
        "basis": "due",
        "suggested_qty": 170,
        "order_qty": 170,
        "stock_unit": "piece",  # 재고와 주문 수량의 단위
        "unit_price": 3000,
        "amount": 510_000,
        "box_size": None,
        "stock_expected": 50,
        "daily_text": "하루 10개",
        "source": "assumed",
        "places": [],  # 판매 파일이 없다
        "data_as_of": day(0),
        "stockout_on": day(5),
        "days_left": 5,
        "arrival_on": day(5),
        "wait_today": 5,
        "wait_tomorrow": 5,
        "empty_days": 0,
        "urgent": False,
        "shortage": None,
        "unconfirmed_qty": 0,
        "recount": None,
        "last_order": None,
        "span_days": 14,
        "safety_days": 3,
        "incoming_qty": 0,
        "learned": None,  # 배운 값이 없다
    }


def test_groups_are_in_urgent_order(shop):
    """급한 거래처가 먼저 오고, 거래처를 모르는 상품은 한 묶음이다."""
    calm, hurry = shop.supplier("느긋상사"), shop.supplier("급한상사")
    shop.product("A", 60, supplier=calm)
    shop.product("B", 20, supplier=hurry)
    shop.product("C", 40)
    shop.product("D", 130, supplier=calm)  # N59: 곧 주문할 상품으로 90개
    shop.product("E", 131, supplier=calm)
    groups = shop.today()["groups"]
    names = [group["supplier"] and group["supplier"]["name"] for group in groups]
    assert names == ["급한상사", None, "느긋상사"]
    assert [group["urgent"] for group in groups] == [True, True, False]
    soon = groups[2]["soon"]
    assert [(item["name"], item["order_qty"], item["basis"]) for item in soon] == [
        ("D", 90, "soon")
    ]


def test_soon_item_can_be_added(shop):
    """곧 주문할 상품을 넣어 승인해도 "주문하지 않아도 돼요"로 빠지지 않는다."""
    supplier = shop.supplier()
    due, soon = shop.product("A", supplier=supplier), shop.product("B", 130, supplier=supplier)
    items = [
        {"product_id": due, "seen_qty": 170, "seen_basis": "due", "qty": 170},
        {"product_id": soon, "seen_qty": 90, "seen_basis": "soon", "qty": 90},
    ]
    order = shop.post("/api/orders/approve", {"supplier_id": supplier, "items": items})
    assert [line["qty"] for line in order["lines"]] == [170, 90]
    assert [row.basis for row in shop.rows(Suggestion)] == ["due", "soon"]
    shop.cancel(order)  # 때가 아닌 상품은 대기로 열어 두지 않는다
    assert [row.status for row in shop.rows(Suggestion)] == ["open", "replaced"]


def test_no_order_day(shop):
    """주문할 것이 없는 날에는 곧 주문할 상품 3개를 보여 준다(N68)."""
    for name, stock in (("A", 130), ("B", 81), ("C", 200), ("D", 300)):
        shop.product(name, stock)
    shop.product("E", None)  # 안 센 상품은 넣지 않는다
    today = shop.today()
    assert (today["groups"], today["calm_count"], today["data_as_of"]) == ([], 4, day(0))
    assert [(u["name"], u["days"], u["stock_expected"]) for u in today["upcoming"]] == [
        ("B", 1, 81),
        ("A", 5, 130),
        ("C", 12, 200),
    ]


def test_counted_so_far(shop):
    """N77: 재고를 다 넣을 때까지 몇 개 중 몇 개를 셌는지 알린다. 하루 몫은 없다."""
    ids = [shop.product(f"상품{n}", None, daily=n) for n in range(8)]  # 0개 팔리는 것은 넣지 않는다
    assert shop.today()["count"] == {"total": 7, "counted": 0}
    for product in ids[2:]:  # 하루에 5개를 넘게 세어도 남은 수가 그대로 나온다
        shop.count(product, 50)
    assert shop.today()["count"] == {"total": 7, "counted": 6}
    shop.count(ids[1], 50)
    assert shop.today()["count"] == {"total": 7, "counted": 7}


def test_n69_friday_suggestion_survives_approval(shop, set_day):
    """N69: 금요일에 미리 제안한 120개가 승인 직전에 다시 계산해도 사라지지 않는다."""
    set_day(4)  # 2027-01-01 금요일
    supplier = shop.supplier(lead_days=5, **WEEKDAYS)
    ahead, later = shop.product("A", 120, supplier=supplier), shop.product("B", 121)
    shop.patch(f"/api/products/{later}", {"supplier_id": supplier})
    group = shop.today()["groups"][0]
    item = group["items"][0]
    assert (item["product_id"], item["basis"], item["order_qty"]) == (ahead, "weekend_ahead", 120)
    assert [row["product_id"] for row in group["soon"]] == [later]
    assert shop.approve(supplier, ahead)["lines"][0]["qty"] == 120


def test_n73_other_place_this_time(shop):
    """N73: 이번만 다른 곳(2일)에서 사면 170개가 140개로 바뀌고, 원래 거래처는 그대로다."""
    usual, quick = shop.supplier(), shop.supplier("빠른상사", lead_days=2)
    product = shop.product(supplier=usual)
    assert shop.items()[product]["order_qty"] == 170
    plan = shop.get(f"/api/plans?product_ids={product}&supplier_id={quick}")
    item = plan["items"][0]
    assert (item["order_qty"], item["basis"], plan["wait_days"]) == (140, "moved", 2)
    assert plan["total"]["unknown_count"] == 1  # 3,000원은 원래 거래처의 가격이다
    seen = {"product_id": product, "seen_qty": 140, "seen_basis": "due", "qty": 140}
    body = {"supplier_id": quick, "items": [seen]}
    error = shop.post("/api/orders/approve", body, 409)  # 옮긴 것이 아니면 다른 기기에서 바꾼 것
    assert error["code"] == "CHANGED_ELSEWHERE"
    order = shop.post(
        "/api/orders/approve",
        {**body, "items": [{**seen, "seen_basis": "moved", "unit_price": 9900}]},
    )
    assert (order["supplier"]["id"], order["total"]["amount"]) == (quick, 1_386_000)
    after = shop.read(product)
    assert (after["supplier"]["id"], after["unit_price"]) == (usual, 3000)  # 기억하지 않는다
    assert [row.status for row in shop.rows(Suggestion)] == ["replaced", "approved"]
    assert shop.ordered(order)["lines"][0]["due_on"] == day(2)


def test_plan_before_saving_supplier(shop):
    """N22: 거래처를 저장하기 전에 5일을 2일로 고치면 255개가 210개로 바뀐다. N66: 며칠치."""
    product = shop.product(stock=75, daily=15)
    plans = f"/api/plans?product_ids={product}"
    plan = shop.get(plans)
    assert (plan["items"][0]["order_qty"], plan["items"][0]["basis"]) == (255, "due")
    assert shop.get(f"{plans}&lead_days=2")["items"][0]["order_qty"] == 210
    shop.count(product, 50)
    shop.patch(f"/api/products/{product}", {"sales_qty": 10, "sales_days": 1})
    amounts = [shop.get(f"{plans}&span_days={n}")["items"][0]["order_qty"] for n in (7, 14, 30)]
    assert amounts == [100, 170, 330]
    assert shop.rows(Suggestion) == []  # 아무것도 저장하지 않는다
    for wrong in ("", "1,x", "9" * 30):
        assert shop.get(f"/api/plans?product_ids={wrong}", 422)["code"] == "VALIDATION_ERROR"
    unknown = shop.product("안 센 상품", None)
    assert shop.get(f"/api/plans?product_ids={unknown}", 409)["code"] == "CANNOT_PLAN"


def test_changed_qty_is_shown_again(shop):
    """승인 직전에 수량이 달라졌으면 저장하지 않고 바뀐 수량을 알려 준다."""
    supplier = shop.supplier()
    a, b = shop.product("A", 60, supplier=supplier), shop.product("B", supplier=supplier)
    seen = shop.items()
    shop.count(a, 70)  # 다른 기기에서 다시 셌다
    items = [
        {"product_id": p, "seen_qty": seen[p]["order_qty"], "seen_basis": "due", "qty": 1}
        for p in (a, b)
    ]
    error = shop.post("/api/orders/approve", {"supplier_id": supplier, "items": items}, 409)
    assert error["code"] == "PLAN_CHANGED"
    assert error["details"] == [{"product_id": a, "before": 160, "now": 150}]
    assert shop.today()["waiting"] == []


def test_approve_needs_supplier(shop):
    """거래처를 정하지 않은 상품은 먼저 정해야 승인할 수 있다. 정하면 그 거래처로 묶인다."""
    supplier, product = shop.supplier(), shop.product()
    assert shop.today()["groups"][0]["supplier"] is None
    assert shop.approve(supplier, product, status=409)["code"] == "ASSIGN_FIRST"
    shop.post("/api/products/assign", {"supplier_id": supplier, "product_ids": [product]})
    assert shop.today()["groups"][0]["supplier"]["id"] == supplier
    shop.approve(supplier, product)


def test_late_goods_are_asked_first(shop, set_day):
    """예정일이 지난 물건이 있으면 제안 대신 "아직 안 왔나요?"를 묻는다(N44)."""
    supplier = shop.supplier()
    product = shop.product(stock=20, supplier=supplier)
    seen = {"product_id": product, "seen_qty": 170, "seen_basis": "due", "qty": 170}
    order = shop.direct(supplier, [{"product_id": product, "qty": 50}], due_on=day(1))
    line = order["lines"][0]
    set_day(1)
    shop.count(product, 10)
    assert shop.today()["ask_due"] == []  # 오늘 오기로 했으면 아직 묻지 않는다
    set_day(2)
    shop.count(product, 10)
    today = shop.today()
    assert today["groups"] == []
    assert today["ask_due"] == [
        {
            "order_id": order["id"],
            "line_id": line["id"],
            "version": 1,
            "product_id": product,
            "product_name": "텀블러",
            "option_name": None,
            "qty": 50,
            "due_on": day(1),
        }
    ]
    assert today["arriving"][0]["overdue"] is True
    body = {"supplier_id": supplier, "items": [seen]}
    error = shop.post("/api/orders/approve", body, 409)
    assert (error["code"], error["details"][0]["line_id"]) == ("ASK_DUE", line["id"])
    path = f"/api/order-lines/{line['id']}"
    order = shop.patch(path, {"version": 1, "due_state": "unknown"})  # 언제 올지 몰라요
    assert (order["lines"][0]["due_on"], order["lines"][0]["due_state"]) == (None, "unknown")
    today = shop.today()
    item = today["groups"][0]["items"][0]
    assert (item["order_qty"], item["unconfirmed_qty"], today["ask_due"]) == (170, 50, [])
    set_day(3)  # 다음 날 다시 묻는다
    assert [row["due_on"] for row in shop.today()["ask_due"]] == [None]
    shop.patch(path, {"version": 2, "due_on": day(4)})  # 아직이요, 내일 와요
    today = shop.today()
    assert (today["ask_due"], today["arriving"][0]["due_state"]) == ([], "confirmed")


def test_recount_after_two_weeks(shop, set_day):
    """센 지 14일이 넘은 상품만 "지금 60개 맞나요?"를 묻는다."""
    product = shop.product(stock=210)
    set_day(14)
    assert shop.items()[product]["recount"] is None
    set_day(15)
    assert shop.items()[product]["recount"] == {
        "expected": 60, "days_since": 15, "mismatch": False
    }
    assert shop.read(product)["stock"]["needs_count"] is True


def test_old_counts_are_asked_three_a_day(shop, set_day):
    """N147: 넉넉해 보여도 센 지 14일이 넘으면 하루 3개까지 다시 세어 달라고 한다."""
    a, b, c, d = (shop.product(name, 500) for name in "가나다라")
    shop.product("안 센 상품", None)  # 안 센 상품이 남아 있어도 묻는다
    set_day(14)
    assert shop.today()["recounts"] == []
    set_day(15)
    assert shop.today()["recounts"] == [a, b, c]
    shop.count(a, 400)
    shop.count(a, 390)  # 같은 상품을 두 번 세도 하나다
    assert shop.today()["recounts"] == [b, c]
    shop.count(b, 400)
    shop.count(c, 400)
    assert shop.today()["recounts"] == []  # 오늘 몫은 끝났다
    shop.count(d, 400)
    assert shop.today()["recounts"] == []  # 더 세어도 0개보다 적어지지 않는다
    set_day(16)
    assert shop.today()["recounts"] == []


def test_oldest_count_is_asked_first(shop, set_day):
    """먼저 센 상품부터 묻는다."""
    later = shop.product("가", 500)
    first = shop.product("나", 500)
    set_day(1)
    shop.count(later, 490)
    set_day(16)
    assert shop.today()["recounts"] == [first, later]


def test_old_count_is_not_asked_twice(shop, set_day):
    """다른 데서 묻거나, 미뤘거나, 안 파는 상품은 묻지 않고 오는 중인 상품은 묻는다."""
    supplier = shop.supplier(**WEEKDAYS)
    due, letter, held, stopped, coming, late = (
        shop.product(name, stock, supplier=supplier)
        for name, stock in zip("가나다라마바", (160, 180, 220, 500, 500, 500), strict=True)
    )
    shop.product("안 팔리는 상품", 50, daily=0)
    shop.post(f"/api/products/{stopped}/stop")
    shop.direct(supplier, [{"product_id": late, "qty": 10}])  # 예정일이 지나면 왔는지부터 묻는다
    set_day(14)
    shop.direct(supplier, [{"product_id": coming, "qty": 10}], ordered_on=day(14))
    set_day(15)
    wanted = shop.items()
    assert {due, letter} <= wanted.keys()
    shop.approve(supplier, letter)
    shop.post("/api/holds", {"product_ids": [held], "reason": "later", "until_on": None})
    assert shop.today()["recounts"] == [coming]


@pytest.fixture
def queries():
    """DB에 보낸 문장을 모은다."""
    seen = []

    def note(conn, cursor, statement, parameters, context, executemany):
        seen.append(statement)

    event.listen(engine, "before_cursor_execute", note)
    yield seen
    event.remove(engine, "before_cursor_execute", note)


def test_query_count_does_not_grow(shop, set_day, queries):
    """상품이 3개든 200개든 오늘 화면이 DB에 묻는 횟수는 같다."""
    supplier = shop.supplier()

    def add(names: range) -> None:
        """재고 50개인 상품을 한 번에 넣는다."""
        one = {"sales_qty": 10, "sales_days": 1, "shelf_qty": 50}
        items = [{"name": f"상품{n}", **one} for n in names]
        ids = [row["id"] for row in shop.post("/api/products", {"items": items})["products"]]
        shop.post("/api/products/assign", {"supplier_id": supplier, "product_ids": ids})

    def measure() -> list[int]:
        """처음 열 때, 다시 열 때의 횟수."""
        counts = []
        for _ in range(2):
            queries.clear()
            shop.today()
            counts.append(len(queries))
        return counts

    add(range(3))
    small = [measure()]
    set_day(1)  # 날이 바뀌면 어제 제안을 닫고 새로 넣는다
    small.append(measure())
    set_day(0)
    for row in shop.rows(Suggestion):  # 처음 상태로 돌린다
        shop.db.delete(row)
    shop.db.commit()
    add(range(3, 200))
    large = [measure()]
    assert shop.today()["groups"][0]["due_count"] == 200
    set_day(1)
    large.append(measure())
    assert small == large


def test_basis_day_is_the_oldest(shop, set_day):
    """센 날이 상품마다 다르면 가장 오래된 날을 자료 기준일로 보여 준다."""
    shop.product("A", 300)
    later = shop.product("B", 300)
    set_day(3)
    shop.count(later, 300)
    assert shop.today()["data_as_of"] == day(0)  # 하나를 오늘 셌다고 모두 오늘 자료는 아니다


def test_empty_product_is_not_calm(shop):
    """주문해서 오는 중이라도 다 떨어진 상품은 "아직 넉넉해요"에 넣지 않는다."""
    supplier = shop.supplier()
    empty = shop.product("A", 0, supplier=supplier)
    shop.product("B", 300, supplier=supplier)
    shop.direct(supplier, [{"product_id": empty, "qty": 300}])
    assert shop.today()["calm_count"] == 1  # B만 넉넉하다


def test_same_deadline_empties_first(shop):
    """주문할 마지막 날이 같으면 먼저 떨어지는 상품이 위에 온다."""
    supplier = shop.supplier()
    shop.product("가", 50, supplier=supplier)  # 5일 뒤 떨어진다
    shop.product("나", 30, supplier=supplier)  # 3일 뒤 떨어진다
    assert [i["name"] for i in shop.today()["groups"][0]["items"]] == ["나", "가"]
