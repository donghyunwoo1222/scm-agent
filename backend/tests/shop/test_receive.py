"""도착 적기와 되돌리기. 정답 예시는 01 문서 7-8절."""

import pytest  # 테스트 도구

from app.models import OrderLineEvent, Product, ReceiptDraft, StockEvent, Suggestion  # 표
from tests.shop.conftest import day  # 날짜
from tests.shop.test_access import ROUNDS, together  # 두 기기에서 함께 보내기


@pytest.fixture
def buy(shop):
    """`buy(40)`이면 재고 50인 상품을 40개 직접 주문하고 (발주서, 상품 번호)를 준다."""

    def run(qty: int, stock: int | None = 50, **values) -> tuple[dict, int]:
        supplier = shop.supplier()
        product = shop.product(supplier=supplier, stock=stock)
        return shop.direct(supplier, [{"product_id": product, "qty": qty}], **values), product

    return run


def line_path(order: dict, what: str = "") -> str:
    """발주서 첫 상품 줄의 주소."""
    return f"/api/order-lines/{order['lines'][0]['id']}{what}"


def version(order: dict) -> dict:
    """화면에서 본 첫 줄의 번호."""
    return {"version": order["lines"][0]["version"]}


def test_n16_part_arrived_with_rejects(shop, buy):
    """N16: 40개 주문 중 25개 도착, 2개 불량이면 재고 +23, 오는 중 15."""
    order, product = buy(40)
    done = shop.arrive(order, (25, 2))
    assert shop.stock(product) == (73, 15)
    assert (done["products"][0]["stock"]["expected"], done["products"][0]["incoming_qty"]) == (
        73,
        15,
    )
    line = done["order"]["lines"][0]
    assert (done["order"]["status"], line["remaining_qty"]) == ("ordered", 15)
    assert (line["received_qty"], line["rejected_qty"]) == (25, 2)
    assert (line["due_on"], line["due_state"]) == (None, "unknown")  # 나머지는 이제 묻는다
    assert "텀블러 15개" in done["message"] and "텀블러 2개" in done["message"]
    last = done["order"]["last_receipt"]
    assert last.pop("arrival")["lines"][0]["arrived_qty"] == 25  # 적은 그대로 남는다
    assert last == {
        "batch_id": done["batch_id"],
        "lines": [{"line_id": line["id"], "arrived_qty": 25, "rejected_qty": 2, "in_count": False}],
        "extras": [],
        "message": done["message"],
        "can_undo": True,
    }
    assert shop.arrive(done["order"])["message"] is None  # 다 왔으면 보낼 글이 없다


def test_undo_keeps_what_was_typed(shop, buy):
    """되돌리면 온 날을 몰랐다는 것과 돌려보낼 상품까지 적은 그대로 돌아온다."""
    order, product = buy(40)
    back = {"product_id": None, "name": "잘못 온 컵", "qty": 3, "keep": False}
    done = shop.arrive(order, 25, in_count=True, arrived_on=None, extras=[back])
    typed = done["order"]["last_receipt"]["arrival"]
    assert typed["arrived_on"] is None  # 오늘로 바꾸면 이미 센 물건을 또 더하게 된다
    assert [(e["name"], e["qty"], e["keep"]) for e in typed["extras"]] == [("잘못 온 컵", 3, False)]
    again = shop.undo_receipt(done["batch_id"])["order"]
    shop.arrive(again, 25, in_count=True, arrived_on=typed["arrived_on"])
    assert shop.stock(product) == (50, 15)  # 센 재고에 들어 있던 물건이라 그대로다


@pytest.mark.parametrize("answer", ["왔어요", "몰라요"])
def test_n44_ask_first(shop, buy, set_day, answer):
    """N44: 재고 10, 예정일을 모르는 50개. "왔어요"면 재고 60에 160개, "몰라요"면 170개."""
    order, product = buy(50, due_on=day(1))
    order = shop.patch(line_path(order), {**version(order), "due_state": "unknown"})
    set_day(1)  # 모른다고 답한 다음 날
    shop.count(product, 10)
    today = shop.today()
    assert (today["groups"], [row["qty"] for row in today["ask_due"]]) == ([], [50])
    if answer == "왔어요":
        shop.arrive(order)
        assert shop.stock(product) == (60, 0)
    else:
        shop.patch(line_path(order), {**version(order), "due_state": "unknown"})
    today = shop.today()
    assert today["ask_due"] == []
    expected = 160 if answer == "왔어요" else 170
    assert today["groups"][0]["items"][0]["order_qty"] == expected


def test_n78_draft_then_finish_once(shop):
    """N78: 3가지 중 1가지만 세고 닫으면 재고는 그대로, '끝내기'를 두 번 눌러도 한 번만 는다."""
    supplier = shop.supplier()
    products = [shop.product(name, supplier=supplier) for name in "가나다"]
    order = shop.direct(supplier, [{"product_id": p, "qty": 40} for p in products])
    path = f"/api/orders/{order['id']}/receiving"
    assert shop.get(path) == {"order": order, "draft": None}
    draft = shop.arrival(order, 38, 40, 40)
    for line in draft["lines"][1:]:
        line["checked"] = False  # 아직 안 셌다
    draft["extras"] = [{"name": "머그컵", "qty": 1, "keep": False}]
    for _ in range(2):  # 다시 저장하면 앞의 것을 고친다
        assert (
            shop.http.put(path, json={"draft": draft}).status_code == 200
        )  # 요청 번호가 없어도 된다
    assert [shop.stock(p) for p in products] == [(50, 40)] * 3
    again = shop.get(path)["draft"]
    assert [(row["arrived_qty"], row["checked"]) for row in again["lines"]] == [
        (38, True),
        (40, False),
        (40, False),
    ]
    assert (again["arrived_on"], again["extras"][0]["name"]) == (day(0), "머그컵")
    answers = [shop.arrive(order, 38, 40, 40, key="finish-1") for _ in range(2)]
    assert answers[0] == answers[1]
    assert [shop.stock(p) for p in products] == [(88, 2), (90, 0), (90, 0)]
    assert shop.arrive(order, 38, 40, 40, status=409)["code"] == "ALREADY_RECEIVED"
    assert shop.stock(products[0]) == (88, 2)
    assert (shop.get(path)["draft"], shop.rows(ReceiptDraft)) == (None, [])  # 끝낸 것은 비운다


def test_stale_draft_is_dropped(shop, buy):
    """세던 사이 줄이 바뀌면 낡은 초안은 주지 않고, 낡은 번호로는 저장하지 못한다."""
    order, _ = buy(40)
    path = f"/api/orders/{order['id']}/receiving"
    body = {"draft": shop.arrival(order, 38)}
    shop.send("PUT", path, body)
    shop.patch(line_path(order), {**version(order), "qty": 50})
    assert shop.get(path)["draft"] is None
    error = shop.send("PUT", path, body, 409)
    assert (error["code"], error["details"]["lines"][0]["qty"]) == ("CHANGED_ELSEWHERE", 50)
    assert shop.arrive(order, 38, status=409)["code"] == "CHANGED_ELSEWHERE"


def test_n92_already_in_counted_stock(shop, buy):
    """N92: 오늘 50개를 셈. 온 170개가 들어 있으면 재고 50, 아니면 220. 둘 다 오는 중 0."""
    order, product = buy(170, ordered_on=day(-3))
    error = shop.arrive(order, in_count=None, status=409)
    count = shop.rows(StockEvent)[-1].id
    asked = {"line_id": order["lines"][0]["id"], "product_id": product, "counted": 50}
    assert (error["code"], error["details"]) == ("ASK_IN_COUNT", [{**asked, "count_id": count}])
    done = shop.arrive(order, in_count=True)
    assert shop.stock(product) == (50, 0)
    order = shop.undo_receipt(done["batch_id"])["order"]
    assert shop.stock(product) == (50, 170)
    shop.arrive(order, in_count=False)
    assert shop.stock(product) == (220, 0)


def test_counted_again_before_answering(shop, buy):
    """답하는 사이 다시 셌으면 또 묻는다. 다른 상품을 센 번호로도 답할 수 없다."""
    order, product = buy(40)
    body = shop.arrival(order, in_count=True)
    shop.count(product, 60)
    path = f"/api/orders/{order['id']}/receive"
    error = shop.post(path, body, 409)
    assert (error["code"], error["details"][0]["counted"]) == ("ASK_IN_COUNT", 60)
    shop.product("머그컵", stock=5)
    body["lines"][0]["count_id"] = shop.rows(StockEvent)[-1].id  # 머그컵을 센 번호
    assert shop.post(path, body, 409)["code"] == "ASK_IN_COUNT"
    shop.arrive(order, in_count=True)
    assert shop.stock(product) == (60, 0)


def test_when_in_count_is_not_asked(shop, buy, set_day):
    """센 날보다 뒤에 왔으면 더하고, 앞에 왔으면 더하지 않는다. 온 날을 모르면 주문한 날을 본다."""
    order, product = buy(40, ordered_on=day(-3))
    quiet = {"in_count": None}  # 답을 보내지 않는다
    batch = shop.arrive(order, arrived_on=day(-1), **quiet)["batch_id"]
    assert shop.stock(product) == (50, 0)  # 세기 전에 왔다
    order = shop.undo_receipt(batch)["order"]
    error = shop.arrive(order, arrived_on=None, status=409, **quiet)
    assert error["code"] == "ASK_IN_COUNT"  # 온 날을 모르고 세기 전에 주문했다
    set_day(1)
    batch = shop.arrive(order, **quiet)["batch_id"]
    assert shop.stock(product) == (80, 0)  # 50 - 10 + 40
    shop.undo_receipt(batch)
    late = shop.direct(
        shop.supplier("바다상사"), [{"product_id": product, "qty": 7}], ordered_on=day(1)
    )
    shop.arrive(late, arrived_on=None, **quiet)  # 센 뒤에 주문했다
    assert shop.stock(product) == (47, 40)
    event = shop.rows(StockEvent)[-1]
    assert (event.happened_on.isoformat(), event.date_known) == (day(1), False)
    assert shop.get(f"/api/orders/{late['id']}")["received_on"] is None  # 모르는 날은 모른다고 둔다


def test_arrival_before_order_is_refused(shop, buy):
    """주문한 날보다 앞에 왔다고 적으면 막는다. 그대로 두면 온 수량이 조용히 사라진다."""
    order, product = buy(170)
    error = shop.arrive(order, arrived_on=day(-1), status=422)
    assert error["details"][0]["field"] == "arrived_on"
    assert shop.stock(product) == (50, 170)


def test_never_counted_product(shop, buy):
    """한 번도 안 센 상품은 도착해도 재고를 모른다. 오는 중만 줄고, 세면 그 수량부터다."""
    order, product = buy(40, stock=None)
    shop.arrive(order, 25, in_count=None)
    seen = shop.read(product)
    assert (seen["stock"], seen["incoming_qty"]) == (None, 15)
    shop.count(product, 30)
    assert shop.stock(product) == (30, 15)


def test_rest_is_not_coming_and_undo(shop, buy):
    """6개 중 5개를 받고 "나머지 안 와요"를 되돌리면 받은 5개는 그대로다."""
    order, product = buy(6)
    done = shop.arrive(order, 5)
    order = shop.post(line_path(order, "/close"), version(done["order"]))
    assert (order["status"], order["lines"][0]["remaining_qty"]) == ("closed", 0)
    assert order["last_receipt"]["can_undo"] is False
    assert shop.stock(product) == (55, 0)
    assert shop.undo_receipt(done["batch_id"], 409)["code"] == "UNDO_LATER_FIRST"  # 안 와요부터
    order = shop.post(line_path(order, "/undo"), version(order))
    assert (order["status"], order["lines"][0]["received_qty"]) == ("ordered", 5)
    assert order["last_receipt"]["can_undo"] is True
    assert shop.stock(product) == (55, 1)
    assert shop.post(line_path(order, "/undo"), version(order), 409)["code"] == "USE_RECEIPT_UNDO"
    shop.undo_receipt(done["batch_id"])
    assert shop.stock(product) == (50, 6)


def test_close_needs_an_ordered_line(shop):
    """주문 전 줄은 "안 와요"가 아니라 취소한다. 이미 끝난 줄도 마감하지 않는다."""
    supplier = shop.supplier()
    order = shop.approve(supplier, shop.product(supplier=supplier))
    path = line_path(order, "/close")
    assert shop.post(path, version(order), 422)["code"] == "VALIDATION_ERROR"
    order = shop.post(path, version(shop.ordered(order)))
    assert shop.post(path, version(order), 409)["code"] == "LINE_DONE"


def test_undo_close_keeps_the_answer(shop):
    """ "안 와요"를 되돌려도, 제안에 남긴 "사용자가 정한 수량"은 처음 승인한 그대로다."""
    supplier = shop.supplier()
    order = shop.ordered(shop.approve(supplier, shop.product(supplier=supplier)))
    order = shop.patch(line_path(order), {**version(order), "qty": 100})
    order = shop.post(line_path(order, "/close"), version(order))
    shop.post(line_path(order, "/undo"), version(order))
    row = shop.rows(Suggestion)[0]
    assert (row.status, row.final_qty) == ("approved", 170)


def test_undo_restores_stock_incoming_and_due(shop, buy):
    """도착을 되돌리면 재고, 오는 중, 예정일이 함께 돌아오고 옛 기록은 그대로 남는다."""
    order, product = buy(40)
    first = shop.arrive(order, (15, 1))
    second = shop.arrive(first["order"], 10)
    assert shop.undo_receipt(first["batch_id"], 409)["code"] == "UNDO_LATER_FIRST"
    old = [(e.id, e.kind, e.quantity, e.rejected_qty) for e in shop.rows(StockEvent)]
    back = shop.undo_receipt(second["batch_id"])
    assert (
        back["order"]["last_receipt"]["batch_id"] == first["batch_id"]
    )  # 앞의 도착이 다시 마지막이다
    assert shop.stock(product) == (64, 25)
    back = shop.undo_receipt(first["batch_id"])
    line = back["order"]["lines"][0]
    assert (line["due_on"], line["due_state"], line["version"]) == (day(5), "estimated", 5)
    assert (back["order"]["last_receipt"], back["products"][0]["incoming_qty"]) == (None, 40)
    assert shop.stock(product) == (50, 40)
    assert shop.undo_receipt(first["batch_id"], 409)["code"] == "CANNOT_UNDO"  # 이미 되돌렸다
    rows = shop.rows(StockEvent)
    assert [(e.id, e.kind, e.quantity, e.rejected_qty) for e in rows[: len(old)]] == old
    by_id = {e.id: e for e in rows}
    voids = rows[len(old) :]
    assert [e.kind for e in voids] == ["void", "void"]
    for void in voids:  # 정정이 가리키는 도착과 상품, 주문 줄이 같다
        receipt = by_id[void.reverses_id]
        assert receipt.kind == "receipt"
        assert (void.product_id, void.order_line_id) == (receipt.product_id, receipt.order_line_id)
    actions = [e.action for e in shop.rows(OrderLineEvent)]
    assert actions == ["order", "receive", "receive", "undo", "undo"]


def test_undo_after_editing(shop, buy):
    """ "곧 와요"로 날짜를 적거나 수량을 줄인 뒤에도 도착을 되돌릴 수 있다. 고친 수량은 남는다."""
    order, product = buy(40)
    done = shop.arrive(order, 25)
    order = shop.patch(line_path(order), {**version(done["order"]), "due_on": day(2)})
    order = shop.patch(line_path(order), {**version(order), "qty": 25, "unit_price": 3100})
    assert (order["status"], order["last_receipt"]["can_undo"]) == ("received", True)
    line = shop.undo_receipt(done["batch_id"])["order"]["lines"][0]
    assert (line["status"], line["due_on"], line["due_state"]) == ("ordered", day(5), "estimated")
    assert (line["qty"], line["unit_price"]) == (25, 3100)
    assert shop.stock(product) == (50, 25)


def test_undo_to_already_complete_line(shop, buy):
    """0개 온 도착을 되돌릴 때, 그 사이 받은 만큼으로 줄인 주문은 도착으로 남는다."""
    order, product = buy(40)
    order = shop.arrive(order, 25)["order"]
    done = shop.arrive(order, 0)
    assert done["order"]["lines"][0]["version"] == order["lines"][0]["version"] + 1  # 0개도 올린다
    shop.patch(line_path(order), {**version(done["order"]), "qty": 25})
    assert shop.undo_receipt(done["batch_id"])["order"]["status"] == "received"
    assert shop.stock(product) == (75, 0)


def test_undo_after_counting_again(shop, buy, set_day):
    """도착 뒤에 다시 셌으면, 되돌려도 센 재고는 그대로고 오는 중만 돌아온다."""
    order, product = buy(40)
    batch = shop.arrive(order)["batch_id"]
    set_day(1)
    shop.count(product, 77)
    shop.undo_receipt(batch)
    assert shop.stock(product) == (77, 40)


def test_more_than_ordered(shop, buy):
    """주문보다 많이 와도 온 만큼 재고에 넣고 도착으로 끝낸다."""
    order, product = buy(40)
    done = shop.arrive(order, 45)
    assert (done["order"]["status"], done["message"]) == ("received", None)
    assert shop.stock(product) == (95, 0)


def test_goods_not_ordered(shop, buy):
    """주문하지 않은 상품은 팔 것만 재고에 넣고, 돌려보낼 것은 글에 넣는다."""
    order, product = buy(40)
    mug, cup = shop.product("머그컵", stock=5), shop.product("유리컵", stock=5)
    keep = {"product_id": mug, "qty": 3, "keep": True}
    back = [{"product_id": cup, "qty": 2, "keep": False}, {"name": "수저", "qty": 1, "keep": False}]
    values = {"extras": [keep, *back], "in_count": False}
    error = shop.arrive(order, status=409, **values)  # 오늘 센 상품이라 똑같이 묻는다
    asked = {"line_id": None, "product_id": mug, "counted": 5}
    count = error["details"][0].pop("count_id")
    assert (error["code"], error["details"]) == ("ASK_IN_COUNT", [asked])
    keep |= {"in_count": False, "count_id": count}
    done = shop.arrive(order, **values)
    assert (shop.stock(mug), shop.stock(cup), shop.stock(product)) == ((8, 0), (5, 0), (90, 0))
    assert {row["id"] for row in done["products"]} == {product, mug}
    for text in ("유리컵 2개", "수저 1개"):
        assert text in done["message"]
    assert "머그컵" not in done["message"]
    last = done["order"]["last_receipt"]
    assert last["message"] == done["message"]  # 다시 열어도 글이 남아 있다
    assert [(e["name"], e["qty"], e["in_count"]) for e in last["extras"]] == [("머그컵", 3, False)]
    shop.undo_receipt(done["batch_id"])  # 주문하지 않은 상품도 함께 되돌린다
    assert (shop.stock(mug), shop.stock(product)) == ((5, 0), (50, 40))


def test_option_is_shown_without_its_label(shop):
    """ "색상: 검정"은 어디에서나 "검정"으로 보인다. 저장한 원래 이름은 그대로다."""
    supplier = shop.supplier()
    product = shop.product(supplier=supplier, option_name="색상: 검정")
    assert shop.today()["groups"][0]["items"][0]["option_name"] == "검정"
    assert shop.read(product)["option_name"] == shop.read(product)["history"][0]["option_name"]
    order = shop.direct(supplier, [{"product_id": product, "qty": 40}])
    assert shop.today()["arriving"][0]["first_item"] == "텀블러 검정"
    assert shop.get("/api/orders")["orders"][0]["first_item"] == "텀블러 검정"
    done = shop.arrive(order, 25, in_count=True)
    assert (done["products"][0]["option_name"], order["lines"][0]["option_name"]) == ("검정",) * 2
    assert "텀블러 검정 15개" in done["message"]  # 덜 온 물건을 알리는 글
    assert done["order"]["last_receipt"]["lines"][0]["in_count"] is True  # 재고에 더하지 않았다
    assert shop.rows(Product)[0].option_name == "색상: 검정"


def test_wrong_content_is_refused(shop, buy, open_shop):
    """빠진 줄, 앞으로 올 날짜, 온 것보다 많은 불량, 겹친 상품, 남의 상품은 막는다."""
    order, product = buy(40)
    supplier = order["supplier"]["id"]
    mug = shop.product("머그컵", supplier=supplier)
    two = shop.direct(supplier, [{"product_id": p, "qty": 5} for p in (product, mug)])
    path = f"/api/orders/{two['id']}/receive"
    body = shop.arrival(two)
    first = body["lines"][0]
    extra = {"product_id": mug, "qty": 1, "keep": True}
    for wrong in (
        {"lines": [first]},  # 한 줄이 빠졌다
        {"lines": [first, first]},
        {"arrived_on": day(1)},
        {"lines": [{**first, "rejected_qty": 6}, body["lines"][1]]},
        {"extras": [extra, extra]},
        {
            "extras": [{"name": "머그컵", "qty": 1, "keep": True}]
        },  # 팔 것은 어느 상품인지 알아야 한다
        {"extras": [{"qty": 1, "keep": False}]},
    ):
        assert shop.post(path, {**body, **wrong}, 422)["code"] == "VALIDATION_ERROR", wrong
    theirs = open_shop(2).product("남의 컵")
    for keep in (True, False):
        extras = [{"product_id": theirs, "qty": 1, "keep": keep}]
        assert shop.post(path, {**body, "extras": extras}, 404)["code"] == "NOT_FOUND"
    done = shop.post(path, {**body, "lines": [{**first, "arrived_qty": 4}, body["lines"][1]]})
    again = shop.arrival(done["order"], 1)
    again["lines"].append({**body["lines"][1], "version": 2})  # 이미 다 온 줄
    assert shop.post(path, again, 422)["code"] == "VALIDATION_ERROR"


def finishing(device, order: dict, qty: int):
    """이미 열어 둔 도착 화면에서 '끝내기'를 누르는 일. 요청 번호는 기기마다 다르다."""
    body = device.arrival(order, qty)
    headers = {"Idempotency-Key": f"device-{id(body)}-{order['lines'][0]['version']}"}
    path = f"/api/orders/{order['id']}/receive"
    return lambda: device.http.post(path, json=body, headers=headers)


def test_n93_two_devices_different_qty(shop, open_shop, buy):
    """N93: 재고 50, 오는 중 40. 휴대폰 40개, PC 38개면 먼저 끝낸 것만 들어간다."""
    order, product = buy(40)
    pc = open_shop(1)
    batch = shop.arrive(order, 40)["batch_id"]  # 휴대폰이 먼저 끝냈다
    error = pc.arrive(order, 38, status=409)
    line = order["lines"][0]["id"]
    assert (error["code"], error["message"][:7]) == ("ALREADY_RECEIVED", "이미 적었어요")
    assert error["details"]["lines"] == [{"id": line, "received_qty": 40, "just_received_qty": 40, "just_rejected_qty": 0}]
    assert error["details"]["order"]["status"] == "received"
    assert shop.stock(product) == (90, 0)
    for _ in range(ROUNDS):  # 이번에는 정말 동시에
        order = shop.undo_receipt(batch)["order"]
        answers = together(finishing(shop, order, 40), finishing(pc, order, 38))
        assert sorted(answer.status_code for answer in answers) == [200, 409]
        won = 40 if answers[0].status_code == 200 else 38  # 먼저 끝낸 쪽
        late = next(a.json()["error"] for a in answers if a.status_code == 409)
        assert (late["code"], late["details"]["lines"][0]["just_received_qty"]) == (
            "ALREADY_RECEIVED",
            won,
        )
        assert shop.stock(product) == (50 + won, 40 - won)
        batch = next(a.json()["batch_id"] for a in answers if a.status_code == 200)


def test_n94_two_devices_same_part(shop, open_shop, buy):
    """N94: 두 기기가 똑같이 15개를 적으면 재고 65, 오는 중 25. 새로 열어 10개를 더 적으면 75, 15."""
    order, product = buy(40)
    pc = open_shop(1)
    for _ in range(ROUNDS):
        answers = together(finishing(shop, order, 15), finishing(pc, order, 15))
        assert sorted(answer.status_code for answer in answers) == [200, 409]
        late = next(a.json()["error"] for a in answers if a.status_code == 409)
        assert late["code"] == "ALREADY_RECEIVED"
        assert shop.stock(product) == (65, 25)
        fresh = pc.get(f"/api/orders/{order['id']}/receiving")["order"]  # 화면을 새로 연다
        more = pc.arrive(fresh, 10)
        assert shop.stock(product) == (75, 15)
        shop.undo_receipt(more["batch_id"])
        order = shop.undo_receipt(fresh["last_receipt"]["batch_id"])["order"]


def test_already_received_counts_only_new_and_alive(shop, buy):
    """화면을 연 뒤에 적은 것만 "방금 적은 수량"이고, 되돌린 도착은 "이미 적었어요"가 아니다."""
    order, _ = buy(40)
    seen = shop.arrive(order, 10)["order"]  # 이 화면을 열어 둔 채
    second = shop.arrive(seen, (15, 1))  # 다른 곳에서 더 적었다
    line = {
        "id": order["lines"][0]["id"],
        "received_qty": 25,
        "just_received_qty": 15,  # 불량 1개도 넣은 수량
        "just_rejected_qty": 1,
    }
    assert shop.arrive(seen, 15, status=409)["details"]["lines"] == [line]
    shop.undo_receipt(second["batch_id"])
    assert shop.arrive(seen, 15, status=409)["code"] == "CHANGED_ELSEWHERE"
