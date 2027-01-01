"""승인, 주문했어요, 직접 주문의 정답 예시(01 문서 7-8절)와 되돌리기."""

from datetime import date  # 날짜

import pytest  # 테스트 도구
from sqlalchemy import select  # 찾는 문장

from app.models import OrderLineEvent, PurchaseOrder, PurchaseOrderLine, Suggestion  # 표
from tests.shop.conftest import day, refs  # 날짜, 줄 번호


@pytest.fixture
def n1(shop):
    """N1: 재고 50, 제안 170개. (거래처, 상품) 번호를 준다."""
    supplier = shop.supplier()
    return supplier, shop.product(supplier=supplier)


def test_n6_approved_is_not_incoming(shop, n1):
    """N6: 승인만 하면 오는 중 0, 새 제안 없음, "아직 주문 전이에요"."""
    supplier, product = n1
    assert (shop.items()[product]["order_qty"], shop.items()[product]["amount"]) == (170, 510_000)
    order = shop.approve(supplier, product)
    assert (order["status"], order["approved_on"], order["ordered_on"]) == (
        "approved",
        day(0),
        None,
    )
    assert order["total"] == {"amount": 510_000, "unknown_count": 0}
    assert order["message"] == (
        "[주문]\n\n1. 텀블러 170개 (3,000원)\n\n바뀐 가격과 도착일 알려 주세요"
    )
    assert order["letter"]["lines"] == [
        {"line_id": order["lines"][0]["id"], "text": "1. 텀블러 170개 (3,000원)"}
    ]
    assert shop.read(product)["incoming_qty"] == 0
    today = shop.today()
    assert today["groups"] == []
    assert today["waiting"] == [
        {
            "order_id": order["id"],
            "supplier": {"id": supplier, "name": "하늘상사"},
            "line_count": 1,
            "total": {"amount": 510_000, "unknown_count": 0},
            "approved_on": day(0),
            "asks_price": False,
        }
    ]
    saved = shop.rows(Suggestion)[0]  # 왜 170개였는지 나중에 알 수 있다
    assert (saved.status, saved.suggested_qty, saved.final_qty) == ("approved", 170, 170)
    assert (saved.inputs["stock"], saved.inputs["daily"]) == ("50", "10")
    assert saved.inputs["daily_source"] == "assumed"
    assert saved.data_as_of == date(2026, 12, 28)
    assert saved.responded_at is not None


def test_n7_ordered_is_incoming(shop, n1):
    """N7: 주문했어요를 누르면 가용재고 220, 5일 뒤 도착, 새 제안 없음."""
    supplier, product = n1
    order = shop.ordered(shop.approve(supplier, product))
    line = order["lines"][0]
    assert (order["status"], order["ordered_on"]) == ("ordered", day(0))
    assert (line["due_on"], line["due_state"], line["version"]) == (day(5), "estimated", 2)
    seen = shop.read(product)
    assert seen["stock"]["expected"] + seen["incoming_qty"] == 220
    today = shop.today()
    assert (today["groups"], today["waiting"]) == ([], [])
    assert today["arriving"] == [
        {
            "order_id": order["id"],
            "supplier": {"id": supplier, "name": "하늘상사"},
            "ordered_on": day(0),
            "due_on": day(5),
            "overdue": False,
            "due_state": "estimated",
            "closure_delayed": False,  # 쉬는 날이 없으면 늦어지지 않는다
            "line_count": 1,
            "first_item": "텀블러",
            "qty": 170,
        }
    ]
    rule = shop.rows(PurchaseOrder)[0].rule  # 그때의 규칙이 남는다
    assert (rule["supplier_name"], rule["lead_days"]) == ("하늘상사", 5)


def test_n14_direct_order_arrived_meanwhile(shop, n1):
    """N14: 제안을 열어 둔 사이 100개를 직접 적고 도착하면 재고 150, 발주서를 만들지 않는다."""
    supplier, product = n1
    seen = shop.items()[product]
    order = shop.direct(supplier, [{"product_id": product, "qty": 100}])
    assert shop.arrive(order, in_count=None, status=409)["code"] == "ASK_IN_COUNT"  # 오늘 센 재고다
    assert shop.arrive(order)["order"]["status"] == "received"  # 도착 주소까지 진짜로 거친다
    item = {"product_id": product, "seen_qty": seen["order_qty"], "seen_basis": "due", "qty": 170}
    body = {"supplier_id": supplier, "items": [item]}
    error = shop.post("/api/orders/approve", body, 409)
    assert (error["code"], error["message"]) == ("PLAN_CHANGED", "이제 주문하지 않아도 돼요")
    assert error["details"] == [{"product_id": product, "before": 170, "now": 0}]
    assert shop.read(product)["stock"]["expected"] == 150
    assert len(shop.rows(PurchaseOrder)) == 1  # 직접 적은 것뿐이다
    assert shop.today()["groups"] == []
    assert [row.status for row in shop.rows(Suggestion)] == ["replaced"]  # 직접 적기와 잇지 않는다


def test_n15_already_ordered(shop, n1):
    """N15: "이미 200개 주문했어요"면 가용재고 250, 새 제안 없음, 제안과 이어진다."""
    supplier, product = n1
    shop.today()
    line = {"product_id": product, "qty": 200, "from_suggestion": True}
    order = shop.direct(supplier, [line])
    assert (order["is_direct"], order["lines"][0]["due_on"]) == (True, day(5))
    seen = shop.read(product)
    assert seen["stock"]["expected"] + seen["incoming_qty"] == 250
    assert shop.today()["groups"] == []
    saved = shop.rows(Suggestion)
    assert [(row.status, row.suggested_qty, row.final_qty) for row in saved] == [
        ("approved", 170, 200)
    ]
    assert shop.rows(PurchaseOrderLine)[0].suggestion_id == saved[0].id


def test_n17_cancel_one_product(shop):
    """N17: A 20개와 B 30개를 주문한 뒤 A만 취소하면 오는 중 A 0, B 30."""
    supplier = shop.supplier()
    a, b = shop.product("A", supplier=supplier), shop.product("B", supplier=supplier)
    order = shop.direct(supplier, [{"product_id": a, "qty": 20}, {"product_id": b, "qty": 30}])
    first = order["lines"][0]
    order = shop.post(f"/api/order-lines/{first['id']}/cancel", {"version": 1})
    assert [line["status"] for line in order["lines"]] == ["cancelled", "ordered"]
    assert (shop.read(a)["incoming_qty"], shop.read(b)["incoming_qty"]) == (0, 30)
    assert "A" not in order["message"]  # 취소한 상품은 글에서 빠진다
    order = shop.post(f"/api/order-lines/{first['id']}/undo", {"version": 2})  # 되돌린다
    assert shop.read(a)["incoming_qty"] == 20
    assert order["lines"][0]["version"] == 3  # 되돌려도 번호는 커진다
    events = [(e.version, e.action, e.reverses_version) for e in shop.rows(OrderLineEvent)]
    assert events == [(1, "order", None), (1, "order", None), (2, "cancel", None), (3, "undo", 2)]


def test_n25_one_open_suggestion(shop, n1, set_day):
    """N25: 어제 제안을 승인하지 않아도 오늘 열린 제안은 1개, 승인하면 발주서 1개."""
    supplier, product = n1
    assert shop.items()[product]["order_qty"] == 170  # 승인하지 않고 하루가 지난다
    set_day(1)
    assert shop.items()[product]["order_qty"] == 170
    shop.today()  # 여러 번 열어도 같다
    assert [row.status for row in shop.rows(Suggestion)] == ["replaced", "open"]
    order = shop.approve(supplier, product)
    assert len(shop.rows(PurchaseOrder)) == 1
    assert shop.rows(PurchaseOrderLine)[0].suggestion_id == shop.rows(Suggestion)[1].id
    assert order["lines"][0]["qty"] == 170


def test_yesterdays_screen_saves_todays_values(shop, n1, set_day):
    """어제 화면에서 눌러도 저장하는 제안은 오늘 새로 계산한 값이다."""
    supplier, product = n1
    shop.today()
    set_day(1)  # 재고 40, 오기 전에 떨어지므로 그대로 170개
    item = {"product_id": product, "seen_qty": 170, "seen_basis": "due", "qty": 170}
    shop.post("/api/orders/approve", {"supplier_id": supplier, "items": [item]})
    old, new = shop.rows(Suggestion)
    assert (old.status, new.status, new.computed_on) == ("replaced", "approved", date(2026, 12, 29))
    assert new.inputs["stock"] == "40"


@pytest.mark.parametrize(
    ("answer", "waiting", "already"), [("same", 0, []), ("separate", 170, [170])]
)
def test_n90_is_it_the_same_order(shop, n1, answer, waiting, already):
    """N90: 170개를 승인하고 전화로 170개를 주문해 적으면 같은 주문인지 묻는다."""
    supplier, product = n1
    approved = shop.approve(supplier, product)
    line = {"product_id": product, "qty": 170}
    error = shop.direct(supplier, [line], 409)
    assert error["code"] == "APPROVED_EXISTS"
    assert error["details"] == [{"product_id": product, "order_id": approved["id"], "qty": 170}]
    assert shop.read(product)["incoming_qty"] == 0  # 답하기 전에는 아무것도 저장하지 않는다
    shop.direct(supplier, [{**line, "approved": answer}])
    assert shop.read(product)["incoming_qty"] == 170
    assert sum(w["total"]["amount"] for w in shop.today()["waiting"]) == waiting * 3000
    order = shop.get(f"/api/orders/{approved['id']}")
    assert [row["qty"] for row in order["already_incoming"]] == already
    old, new = shop.rows(PurchaseOrderLine)
    linked = shop.rows(Suggestion)[0].id  # 같은 주문이면 제안이 새 줄로 옮겨 간다
    expected = (None, linked) if answer == "same" else (linked, None)
    assert (old.suggestion_id, new.suggestion_id) == expected


def test_n91_supplier_is_out(shop, set_day):
    """N91: 보낸 뒤 B는 물건이 없대요 → 오는 중 A 20, B 0. B는 9일째까지 제안 없음."""
    supplier = shop.supplier()
    a, b = shop.product("A", supplier=supplier), shop.product("B", supplier=supplier)
    order = shop.direct(supplier, [{"product_id": a, "qty": 20}, {"product_id": b, "qty": 30}])
    line = order["lines"][1]
    path = f"/api/order-lines/{line['id']}"
    order = shop.post(f"{path}/supplier-out", {"version": 1, "until_on": day(10)})
    assert order["lines"][1]["status"] == "cancelled"
    assert (shop.read(a)["incoming_qty"], shop.read(b)["incoming_qty"]) == (20, 0)
    assert shop.read(b)["hold"] == {"reason": "supplier_out", "until_on": day(10)}
    set_day(9)
    assert b not in shop.items()
    set_day(10)
    assert b in shop.items()


def test_supplier_out_undo_and_partly_received(shop, n1):
    """물건이 없대요를 되돌리면 보류도 끝난다. 일부를 받았으면 취소가 아니라 마감이다."""
    supplier, product = n1
    order = shop.ordered(shop.approve(supplier, product))
    line = order["lines"][0]
    path = f"/api/order-lines/{line['id']}"
    shop.post(f"{path}/supplier-out", {"version": 2})
    assert shop.read(product)["hold"]["until_on"] == day(7)  # 날을 모르면 7일 뒤
    assert shop.rows(Suggestion)[0].status == "held"
    shop.post(f"{path}/undo", {"version": 3})
    seen = shop.read(product)
    assert (seen["hold"], seen["incoming_qty"]) == (None, 170)
    assert shop.rows(Suggestion)[0].status == "approved"
    shop.arrive(shop.get(f"/api/orders/{order['id']}"), 100)  # 되돌려서 번호가 4다
    order = shop.post(f"{path}/supplier-out", {"version": 5})
    assert (order["status"], order["lines"][0]["remaining_qty"]) == ("closed", 0)
    seen = shop.read(product)
    assert (seen["stock"]["expected"], seen["incoming_qty"]) == (150, 0)


def test_cancel_approval(shop, n1):
    """승인을 취소하면 제안이 다시 대기가 되고, 다시 승인할 수 있다."""
    supplier, product = n1
    order = shop.approve(supplier, product)
    line = order["lines"][0]
    assert shop.cancel(order)["status"] == "cancelled"
    assert [row.status for row in shop.rows(Suggestion)] == ["open"]
    assert shop.cancel(order, 409)["code"] == "CHANGED_ELSEWHERE"  # 이미 취소했다
    again = shop.approve(supplier, product)
    assert [row.status for row in shop.rows(Suggestion)] == ["approved"]  # 같은 제안을 이어 쓴다
    undo = f"/api/order-lines/{line['id']}/undo"
    error = shop.post(undo, {"version": 2}, 409)  # 되살리면 발주서가 둘이 된다
    assert error["code"] == "ALREADY_APPROVED"
    assert error["details"] == [{"product_id": product, "order_id": again["id"]}]
    shop.ordered(again)
    order = shop.post(undo, {"version": 2})  # 주문한 뒤에는 되살릴 수 있다. 제안은 새 줄의 것이다
    assert (order["status"], order["already_incoming"][0]["qty"]) == ("approved", 170)
    assert [row.suggestion_id is None for row in shop.rows(PurchaseOrderLine)] == [True, False]


def test_cancel_from_old_screen(shop, n1):
    """휴대폰의 옛 화면에서 취소해도 PC에서 이미 보낸 주문은 남는다."""
    supplier, product = n1
    old = shop.approve(supplier, product)  # 휴대폰에 열려 있는 화면
    sent = shop.ordered(old)  # 그 사이 PC에서 "보냈어요"를 눌렀다
    error = shop.cancel(old, 409)
    assert (error["code"], error["details"]["status"]) == ("CHANGED_ELSEWHERE", "ordered")
    assert shop.read(product)["incoming_qty"] == 170  # 오는 중이 그대로다
    assert shop.cancel(sent)["status"] == "cancelled"  # 지금 상태를 보고 누르면 취소된다


def test_undo_line_cancel_restores_approval(shop, n1):
    """주문 전 줄의 취소를 바로 되돌리면 제안도 승인으로 돌아간다."""
    supplier, product = n1
    line = shop.approve(supplier, product)["lines"][0]
    shop.post(f"/api/order-lines/{line['id']}/cancel", {"version": 1})
    assert product in shop.items()
    order = shop.post(f"/api/order-lines/{line['id']}/undo", {"version": 2})
    assert order["status"] == "approved"
    assert shop.items() == {}
    assert [(r.status, r.final_qty) for r in shop.rows(Suggestion)] == [("approved", 170)]


def test_undo_ordered(shop, n1):
    """주문했어요를 되돌리면 오는 중도 함께 돌아온다. 받은 뒤에는 막는다."""
    supplier, product = n1
    order = shop.ordered(shop.approve(supplier, product))
    path = f"/api/orders/{order['id']}/undo-ordered"
    back = shop.post(path)
    line = back["lines"][0]
    assert (back["status"], back["ordered_on"], line["due_on"]) == ("approved", None, None)
    assert line["version"] == 3
    assert shop.read(product)["incoming_qty"] == 0
    assert shop.today()["waiting"][0]["order_id"] == order["id"]
    assert shop.post(path, status=409)["code"] == "CHANGED_ELSEWHERE"  # 되돌릴 주문이 없다
    empty = select(PurchaseOrder.id).where(PurchaseOrder.rule.is_(None))
    assert shop.db.scalars(empty).all() == [order["id"]]  # 주문할 때의 규칙도 빈 칸으로 돌아간다
    order = shop.ordered(back)  # 다시 주문할 수 있다
    order = shop.arrive(order, 10)["order"]
    error = shop.post(path, status=409)
    assert (error["code"], error["details"]) == ("BELOW_RECEIVED", {"received": 10})
    assert shop.cancel(order, 409)["code"] == "BELOW_RECEIVED"


def test_undo_direct_order(shop, n1):
    """직접 적은 주문은 되돌아갈 승인이 없어 취소로 지운다."""
    supplier, product = n1
    order = shop.direct(supplier, [{"product_id": product, "qty": 200}])
    error = shop.post(f"/api/orders/{order['id']}/undo-ordered", status=409)
    assert error["code"] == "USE_CANCEL"
    assert shop.cancel(order)["status"] == "cancelled"
    assert shop.read(product)["incoming_qty"] == 0


def test_undo_ordered_when_approved_again(shop, n1):
    """그 사이 같은 상품을 새로 승인했으면 되돌리지 않는다."""
    supplier, product = n1
    order = shop.approve(supplier, product, qty=10)  # 조금만 주문해서
    shop.ordered(order)
    again = shop.approve(supplier, product)  # 또 제안이 나온다
    error = shop.post(f"/api/orders/{order['id']}/undo-ordered", status=409)
    assert error["code"] == "ALREADY_APPROVED"
    assert error["details"] == [{"product_id": product, "order_id": again["id"]}]
    shop.cancel(again)
    shop.post(f"/api/orders/{order['id']}/undo-ordered")  # 새 승인을 취소하면 된다
    assert shop.today()["groups"] == []
    assert [row.status for row in shop.rows(Suggestion)] == ["approved", "replaced"]


def test_confirm_after_sending(shop, n1):
    """도착일과 합계를 함께 확인한다. 고친 단가는 다음 제안부터 쓴다."""
    supplier, product = n1
    order = shop.ordered(shop.approve(supplier, product))
    path = f"/api/orders/{order['id']}/confirm"
    body = {"due_state": "estimated", "lines": refs(order)}  # 아직 답을 못 받았어요
    order = shop.post(path, body)
    line = order["lines"][0]
    assert (line["due_on"], line["due_state"], line["unit_price"]) == (day(5), "estimated", 3000)
    body = {
        "due_on": day(7),
        "due_state": "confirmed",
        "lines": [{**refs(order)[0], "qty": 180, "unit_price": 3100}],
    }
    order = shop.post(path, body)
    line = order["lines"][0]
    assert (line["due_on"], line["due_state"], line["qty"]) == (day(7), "confirmed", 180)
    assert order["total"]["amount"] == 558_000
    assert shop.read(product)["unit_price"] == 3100
    error = shop.post(path, body, 409)  # 낡은 화면
    assert (error["code"], error["details"]["lines"][0]["version"]) == ("CHANGED_ELSEWHERE", 4)
    body["due_on"] = day(366)
    assert shop.post(path, body, 422)["code"] == "VALIDATION_ERROR"  # 1년을 넘는 날


def test_line_qty_cannot_go_below_received(shop, n1):
    """N26: 40개 중 25개(2개 불량)를 받았으면 25개까지만 줄인다. 25개면 오는 중 0."""
    supplier, product = n1
    order = shop.direct(supplier, [{"product_id": product, "qty": 40}])
    void = shop.arrive(order, 10)["batch_id"]  # 잘못 적어 되돌린 도착은 세지 않는다
    order = shop.arrive(shop.undo_receipt(void)["order"], (25, 2))["order"]
    line = order["lines"][0]
    assert shop.stock(product) == (73, 15)  # 재고 +23, 오는 중 15
    path = f"/api/order-lines/{line['id']}"
    error = shop.patch(path, {"version": 4, "qty": 20}, 409)
    assert (error["code"], error["details"]) == ("BELOW_RECEIVED", {"received": 25})
    assert shop.post(f"{path}/cancel", {"version": 4}, 409)["code"] == "BELOW_RECEIVED"
    order = shop.patch(path, {"version": 4, "qty": 25})
    row = order["lines"][0]
    assert (order["status"], row["received_qty"], row["rejected_qty"]) == ("received", 25, 2)
    assert (row["remaining_qty"], shop.read(product)["incoming_qty"]) == (0, 0)
    assert order["received_on"] == day(0)
    error = shop.patch(path, {"version": 5, "qty": 30}, 409)
    assert error["code"] == "LINE_DONE"


def test_old_version_gets_current_order(shop, n1):
    """두 기기가 같은 줄을 고치면 늦은 쪽은 지금 발주서를 받는다."""
    supplier, product = n1
    order = shop.approve(supplier, product)
    path = f"/api/order-lines/{order['lines'][0]['id']}"
    shop.patch(path, {"version": 1, "qty": 100})
    for answer in (
        shop.patch(path, {"version": 1, "qty": 90}, 409),
        shop.post(f"{path}/cancel", {"version": 1}, 409),
        shop.post(f"{path}/supplier-out", {"version": 1}, 409),
        shop.post(f"{path}/undo", {"version": 1}, 409),
        shop.ordered(order, 409),
    ):
        assert answer["code"] == "CHANGED_ELSEWHERE"
        assert answer["details"]["lines"][0]["qty"] == 100
    assert shop.post(f"{path}/undo", {"version": 2}, 409)["code"] == "CANNOT_UNDO"  # 취소가 아니다


def test_receipt_is_undone_elsewhere(shop, n1):
    """마지막 변경이 도착이면 도착 기록에서 되돌리라고 알린다."""
    supplier, product = n1
    line = shop.direct(supplier, [{"product_id": product, "qty": 40}])["lines"][0]
    from app.shop.lines import change_line  # 7번의 도착도 쓰는 함수

    change_line(shop.db, shop.me, shop.rows(PurchaseOrderLine)[0], "receive")
    shop.db.commit()
    error = shop.post(f"/api/order-lines/{line['id']}/undo", {"version": 2}, 409)
    assert error["code"] == "USE_RECEIPT_UNDO"


def test_box_and_price_are_remembered(shop, n1):
    """승인하며 적은 단가와 박스는 비교가 끝난 뒤 기억한다. 박스에 안 맞으면 막는다."""
    supplier, product = n1
    shop.approve(supplier, product, status=422, box_size=50)  # 170개는 50개들이에 안 맞는다
    order = shop.approve(supplier, product, qty=200, box_size=50, unit_price=2900)
    assert order["total"]["amount"] == 580_000
    seen = shop.read(product)
    assert (seen["box_size"], seen["unit_price"]) == (50, 2900)
    shop.cancel(order)
    assert shop.items()[product]["order_qty"] == 200  # N67: 다음 제안부터 박스에 맞춘다


def test_unknown_price_is_not_zero(shop):
    """단가를 모르는 상품은 0원이 아니라 "가격 모름"으로 센다(N9)."""
    supplier = shop.supplier()
    known = shop.product("A", supplier=supplier)
    unknown = shop.product("B", supplier=supplier, price=None)
    total = {"amount": 510_000, "unknown_count": 1}
    group = shop.today()["groups"][0]
    assert group["total"] == total
    assert [item["amount"] for item in group["items"]] == [510_000, None]
    order = shop.approve(supplier, known, unknown)
    assert order["total"] == total
    assert order["lines"][1]["amount"] is None
    assert shop.today()["waiting"][0]["total"] == total
    summary = shop.get("/api/orders")["orders"][0]
    assert (summary["total"], summary["first_item"], summary["line_count"]) == (total, "A", 2)


def test_order_list_is_newest_first(shop, n1):
    """지난 주문은 날짜순이고, 일부만 온 주문을 구분한다."""
    supplier, product = n1
    line = {"product_id": product, "qty": 40}
    old = shop.direct(supplier, [line], ordered_on=day(-3))
    new = shop.direct(supplier, [line], due_on=day(9))
    path = f"/api/order-lines/{new['lines'][0]['id']}"
    shop.arrive(new, 5)
    shop.patch(path, {"version": 2, "due_on": day(9)})  # 나머지는 곧 와요
    rows = shop.get("/api/orders")["orders"]
    assert [row["id"] for row in rows] == [new["id"], old["id"]]
    assert [row["on"] for row in rows] == [day(0), day(-3)]
    assert [row["due_on"] for row in rows] == [day(9), day(2)]
    assert [row["partly_received"] for row in rows] == [True, False]
    for wrong in ({"ordered_on": day(1)}, {"due_on": day(366)}, {"due_on": day(-1)}):
        assert shop.direct(supplier, [line], 422, **wrong)["code"] == "VALIDATION_ERROR"


def test_same_request_twice_and_repeated_rows(shop, n1):
    """같은 요청 번호로 두 번 보내면 답도 발주서도 하나다. 같은 상품을 두 번 적으면 막는다."""
    supplier, product = n1
    line = {"product_id": product, "qty": 40}
    body = {"supplier_id": supplier, "ordered_on": day(0), "lines": [line]}
    answers = [shop.post("/api/orders/direct", body, key="same-key-1") for _ in range(2)]
    assert answers[0] == answers[1]
    assert len(shop.rows(PurchaseOrder)) == 1
    assert shop.direct(supplier, [line, line], 422)["code"] == "VALIDATION_ERROR"


def test_letter_has_shop_name_and_options(shop):
    """보낼 글: 가게 이름과 묶은 옵션, 한 개 가격이 들어가고 합계는 없다. 뺀 옵션은 글에서도 빠진다."""
    supplier = shop.supplier()
    shop.patch("/api/workspace", {"name": "봄날상점"})
    items = [
        shop.product("[무료배송] 텀블러", supplier=supplier, option_name=f"색상: {color}")
        for color in ("검정", "흰색")
    ]
    order = shop.approve(supplier, *items)
    assert order["message"] == (
        "[주문] 봄날상점\n\n"
        "1. 텀블러\n- 검정 170개 (3,000원)\n- 흰색 170개 (3,000원)\n\n"
        "바뀐 가격과 도착일 알려 주세요"
    )
    line = order["lines"][0]
    left = shop.post(f"/api/order-lines/{line['id']}/cancel", {"version": line["version"]})
    assert "텀블러 흰색 170개" in left["message"]
    assert "검정" not in left["message"]


def two_lines(shop) -> tuple[dict, dict, dict]:
    """상품 두 개를 함께 승인한 발주서와 그 줄 두 개."""
    supplier = shop.supplier()
    a, b = shop.product("A", supplier=supplier), shop.product("B", supplier=supplier)
    order = shop.approve(supplier, a, b)
    return order, *order["lines"]


def test_cannot_revive_line_after_sending(shop):
    """뺀 상품을 보낸 발주서에 되살리지 않는다. 보낼 글에 주문한 상품이 또 들어가지 않게 한다."""
    _, a, b = two_lines(shop)
    left = shop.post(f"/api/order-lines/{b['id']}/cancel", {"version": 1})
    shop.ordered(left)  # A만 보냈다
    error = shop.post(f"/api/order-lines/{b['id']}/undo", {"version": 2}, 409)
    assert error["code"] == "CANNOT_UNDO"
    assert b["product_id"] in shop.items()  # B는 새로 제안하므로 다시 주문할 수 있다
    assert a["product_id"] not in shop.items()


def test_cannot_revive_line_after_undoing_order(shop):
    """주문을 통째로 되돌린 뒤에는, 주문일 없이 '오는 중'이 되는 줄을 만들지 않는다."""
    order, _, b = two_lines(shop)
    shop.ordered(order)
    shop.post(f"/api/order-lines/{b['id']}/cancel", {"version": 2})
    shop.post(f"/api/orders/{order['id']}/undo-ordered")
    error = shop.post(f"/api/order-lines/{b['id']}/undo", {"version": 3}, 409)
    assert error["code"] == "CHANGED_ELSEWHERE"  # 되돌릴 때 번호가 올라 옛 화면은 여기서 막힌다
    assert shop.read(b["product_id"])["incoming_qty"] == 0


def test_undo_ordered_with_stopped_product(shop, n1):
    """보낸 뒤 그만 팔기로 한 상품은 보낼 글에 다시 넣지 않는다."""
    supplier, product = n1
    order = shop.ordered(shop.approve(supplier, product))
    shop.post(f"/api/products/{product}/stop")
    path = f"/api/orders/{order['id']}/undo-ordered"
    assert shop.post(path, status=409)["code"] == "PRODUCT_STOPPED"
    shop.post(f"/api/products/{product}/restart")
    assert shop.post(path)["status"] == "approved"


def test_undo_ordered_after_nothing_arrived(shop, n1):
    """"0개 왔어요"도 도착 기록이다. 그것부터 되돌려야 주문을 되돌릴 수 있다."""
    supplier, product = n1
    order = shop.ordered(shop.approve(supplier, product))
    batch = shop.arrive(order, 0)["batch_id"]
    path = f"/api/orders/{order['id']}/undo-ordered"
    assert shop.post(path, status=409)["code"] == "USE_RECEIPT_UNDO"
    shop.undo_receipt(batch)
    assert shop.post(path)["status"] == "approved"
    assert shop.read(product)["incoming_qty"] == 0


@pytest.mark.parametrize("how", ["cancel", "close"])
def test_dropped_line_stays_out_after_undoing_order(shop, how):
    """보낸 뒤 뺀 상품은 다시 보낼 글에 없고, 다시 보낸 뒤 옛 화면에서 되살릴 수도 없다."""
    order, _, b = two_lines(shop)
    shop.ordered(order)
    shop.post(f"/api/order-lines/{b['id']}/{how}", {"version": 2})
    back = shop.post(f"/api/orders/{order['id']}/undo-ordered")
    assert len(back["message"].split(b["name"])) == 1  # 글에 이름이 없다
    assert back["total"]["amount"] == back["lines"][0]["amount"]  # 합계에서도 빠진다
    shop.ordered({**back, "lines": back["lines"][:1]})
    shop.post(f"/api/order-lines/{b['id']}/undo", {"version": 3}, 409)
    now = shop.get(f"/api/orders/{order['id']}")["lines"][1]["version"]
    error = shop.post(f"/api/order-lines/{b['id']}/undo", {"version": now}, 409)
    assert error["code"] == "CANNOT_UNDO"
    assert shop.read(b["product_id"])["incoming_qty"] == 0


def test_undo_cancel_ends_later(shop, n1):
    """취소한 뒤 미뤘다가 취소를 되돌리면, 승인할 때처럼 미룬 것도 끝난다."""
    supplier, product = n1
    line = shop.approve(supplier, product)["lines"][0]
    shop.post(f"/api/order-lines/{line['id']}/cancel", {"version": 1})
    shop.post("/api/holds", {"product_ids": [product], "reason": "later"})
    shop.post(f"/api/order-lines/{line['id']}/undo", {"version": 2})
    assert shop.read(product)["hold"] is None


def test_due_over_a_year_is_unknown(shop):
    """규칙으로 센 도착일이 1년을 넘으면 모르는 날로 두고, 화면은 계속 열린다."""
    supplier = shop.supplier(lead_days=365, count_weekends=False, delivers_weekend=False)
    product = shop.product(supplier=supplier)
    order = shop.direct(supplier, [{"product_id": product, "qty": 200}])
    line = order["lines"][0]
    assert (line["due_on"], line["due_state"]) == (None, "unknown")
    shop.today()  # 오류 없이 열린다
    assert shop.read(product)["incoming_qty"] == 200
