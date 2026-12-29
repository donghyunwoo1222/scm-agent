"""가격부터 묻는 주문: 샀어요, 아직이에요, 안 샀어요(01 문서 6-8절)와 되돌리기."""

import pytest  # 테스트 도구

from app.models import OrderLineEvent, ProductHold, PurchaseOrder, Suggestion  # 표
from tests.shop.conftest import day, refs  # 날짜, 줄 번호


class Asked:
    """정답 예시: 수세미 300개 500원, 행주 100개 1,200원, 텀블러 170개 가격 모름."""

    def __init__(self, shop, asks_price=True):
        self.shop, self.supplier = shop, shop.supplier()
        shop.patch("/api/workspace", {"name": "하루살림"})
        goods = (("수세미", 300, 500), ("행주", 100, 1200), ("텀블러", 170, None))
        self.ids = [shop.product(name, supplier=self.supplier, price=p) for name, _, p in goods]
        seen = shop.items()
        items = [
            {
                "product_id": product,
                "seen_qty": seen[product]["order_qty"],
                "seen_basis": seen[product]["basis"],
                "qty": qty,
            }
            for product, (_, qty, _) in zip(self.ids, goods, strict=True)
        ]
        body = {"supplier_id": self.supplier, "items": items, "asks_price": asks_price}
        self.order = shop.post("/api/orders/approve", body)

    def body(self, *answers, order=None, **values) -> dict:
        """화면이 보내는 답. answers는 줄마다 답이거나 (답, 고친 칸)이다."""
        lines = [ln for ln in (order or self.order)["lines"] if ln["status"] == "approved"]
        pairs = [a if isinstance(a, tuple) else (a, {}) for a in answers]
        return {
            "lines": [
                {"id": line["id"], "version": line["version"], "answer": answer, **changed}
                for line, (answer, changed) in zip(lines, pairs, strict=True)
            ],
            **values,
        }

    def answer(self, *answers, order=None, status=200, **values) -> dict:
        """ "주문했어요"를 누른다."""
        path = f"/api/orders/{(order or self.order)['id']}/ordered"
        return self.shop.post(path, self.body(*answers, order=order, **values), status)

    def coming(self) -> list[int]:
        """상품마다 오는 중인 수량."""
        return [self.shop.read(product)["incoming_qty"] for product in self.ids]

    def rest(self) -> dict:
        """나뉘어 나온 발주서."""
        waiting = [w["order_id"] for w in self.shop.today()["waiting"]]
        return self.shop.get(f"/api/orders/{max(waiting)}")

    def split(self) -> dict:
        """정답 예시의 답: 수세미는 200개로 고쳐 샀고, 행주는 안 샀고, 텀블러는 아직이다."""
        return self.answer(("bought", {"qty": 200}), "skip", "later")


@pytest.fixture
def asked(shop):
    """가격 묻는 글을 만든 가게."""
    return Asked(shop)


def test_asking_is_not_incoming(asked):
    """가격 묻는 글만 보냈으면 오는 중은 0개다."""
    assert asked.order["asks_price"]
    assert asked.order["total"] == {"amount": 270_000, "unknown_count": 1}
    assert asked.order["message"] == (
        "[가격 문의] 하루살림\n\n"
        "1. 수세미 300개 (500원)\n2. 행주 100개 (1,200원)\n3. 텀블러 170개 (얼마예요?)\n\n"
        "바뀐 가격과 도착일 알려 주세요"
    )
    assert asked.coming() == [0, 0, 0]
    assert [w["asks_price"] for w in asked.shop.today()["waiting"]] == [True]


def test_all_bought_with_the_told_price(asked):
    """들은 가격 3,000원과 도착일을 적고 모두 샀다. 한 번에 끝난다."""
    done = asked.answer("bought", "bought", ("bought", {"unit_price": 3000}), due_on=day(3))
    assert (done["status"], done["total"]) == ("ordered", {"amount": 780_000, "unknown_count": 0})
    assert done["lines"][2]["amount"] == 510_000
    assert {(ln["due_on"], ln["due_state"]) for ln in done["lines"]} == {(day(3), "confirmed")}
    assert asked.coming() == [300, 100, 170]
    assert asked.shop.read(asked.ids[2])["unit_price"] == 3000  # 다음 제안부터 쓴다


def test_split(asked):
    """정답 예시: 수세미 200개, 100,000원만 오는 중이다. 텀블러만 다시 묻는다."""
    done = asked.split()
    assert (done["status"], done["total"]["amount"]) == ("ordered", 100_000)
    assert (done["lines"][0]["due_on"], done["lines"][0]["due_state"]) == (day(5), "estimated")
    assert asked.coming() == [200, 0, 0]
    rest = asked.rest()
    assert (rest["id"] != done["id"], rest["asks_price"], rest["approved_on"]) == (
        True,
        True,
        day(0),
    )
    assert [(ln["name"], ln["qty"], ln["status"]) for ln in rest["lines"]] == [
        ("텀블러", 170, "approved")
    ]
    today = asked.shop.today()
    assert (today["groups"], len(today["waiting"])) == ([], 1)  # 행주를 바로 다시 제안하지 않는다
    assert [hold.reason for hold in asked.shop.rows(ProductHold)] == ["skip_once"]
    states = {row.product_id: row.status for row in asked.shop.rows(Suggestion)}
    assert [states[product] for product in asked.ids] == ["approved", "held", "approved"]
    moved = next(e for e in asked.shop.rows(OrderLineEvent) if e.action == "move")
    assert moved.before["order_id"] == done["id"]  # 어디서 옮겨 왔는지 남는다


def test_later_order_keeps_the_first_date(asked, set_day):
    """텀블러를 사흘 뒤에 사도 수세미의 주문한 날은 그대로다. 되돌려도 텀블러는 안 바뀐다."""
    first = asked.split()
    set_day(3)
    second = asked.answer(("bought", {"unit_price": 3000}), order=asked.rest())
    assert (second["ordered_on"], second["total"]["amount"]) == (day(3), 510_000)
    assert asked.shop.get(f"/api/orders/{first['id']}")["ordered_on"] == day(0)
    asked.shop.post(f"/api/orders/{first['id']}/undo-ordered")
    assert asked.coming() == [0, 0, 170]


def test_undo_gives_back_only_what_was_bought(asked):
    """되돌리면 산 상품만 주문 전이 된다. 다시 주문해도 사라지거나 두 번 들어가지 않는다."""
    done = asked.split()
    back = asked.shop.post(f"/api/orders/{done['id']}/undo-ordered")
    assert [ln["status"] for ln in back["lines"]] == ["approved", "cancelled"]
    assert back["message"].startswith(
        "[주문] 하루살림\n\n1. 수세미 200개 (500원)"
    )  # 물을 것이 없다
    assert (asked.coming(), len(asked.shop.today()["waiting"])) == ([0, 0, 0], 2)
    asked.answer("bought", order=back)
    asked.answer("bought", order=asked.rest())
    assert asked.coming() == [200, 0, 170]


def test_skipped_line_can_come_back(asked):
    """안 샀어요를 잘못 눌렀으면, 주문을 되돌린 뒤 그 상품도 되살릴 수 있다."""
    done = asked.split()
    line = done["lines"][1]
    path = f"/api/order-lines/{line['id']}/undo"
    asked.shop.post(path, {"version": line["version"]}, 409)  # 이미 보낸 발주서에는 못 끼운다
    asked.shop.post(f"/api/orders/{done['id']}/undo-ordered")
    back = asked.shop.post(path, {"version": line["version"]})
    assert [ln["status"] for ln in back["lines"]] == ["approved", "approved"]
    assert all(hold.ended_at for hold in asked.shop.rows(ProductHold))
    states = {row.product_id: row.status for row in asked.shop.rows(Suggestion)}
    assert states[asked.ids[1]] == "approved"


@pytest.mark.parametrize(
    ("answers", "status", "waiting"),
    [
        (["later"] * 3, "approved", 1),  # 모두 아직이면 나누지 않는다
        (["skip"] * 3, "cancelled", 0),
        (["later", "skip", "later"], "approved", 1),
    ],
)
def test_nothing_bought(asked, answers, status, waiting):
    """산 것이 없으면 발주서를 나누지 않는다. 상품이 없는 발주서는 지난 주문 목록을 막는다."""
    done = asked.answer(*answers)
    assert (done["status"], done["ordered_on"]) == (status, None)
    assert len(asked.shop.rows(PurchaseOrder)) == 1
    assert len(asked.shop.today()["waiting"]) == waiting
    assert len(asked.shop.get("/api/orders")["orders"]) == 1
    assert asked.coming() == [0, 0, 0]


def test_later_keeps_the_told_price(asked):
    """가격은 들었지만 아직 안 샀다. 적은 가격이 남고, 물을 것이 없어 주문 글이 된다."""
    done = asked.answer("later", "later", ("later", {"unit_price": 3000}))
    assert "3. 텀블러 170개 (3,000원)" in done["message"]
    assert done["message"].startswith("[주문]")


def test_same_request_twice(asked):
    """같은 요청이 두 번 와도 발주서는 한 번만 나뉜다."""
    body = asked.body("bought", "skip", "later")
    path = f"/api/orders/{asked.order['id']}/ordered"
    answers = [asked.shop.post(path, body, key="same-request") for _ in range(2)]
    assert answers[0] == answers[1]
    assert len(asked.shop.rows(PurchaseOrder)) == 2


def test_old_screens(asked):
    """옛 화면의 요청이 묻지도 않고 모두 '오는 중'으로 만들거나, 옮긴 상품을 바꾸지 못한다."""
    shop, order = asked.shop, asked.order
    assert shop.ordered(order, 422)["code"] == "VALIDATION_ERROR"  # 답이 없는 "보냈어요"
    assert asked.coming() == [0, 0, 0]
    done = asked.split()
    moved = order["lines"][2]
    error = shop.patch(f"/api/order-lines/{moved['id']}", {"version": 1, "qty": 10}, 409)
    assert error["details"]["id"] == asked.rest()["id"]  # 지금 들어 있는 발주서를 알려 준다
    shop.post(f"/api/orders/{done['id']}/undo-ordered")
    for path in ("ordered", "cancel"):  # 옮긴 상품이 아직 든 줄 아는 화면
        body = {"lines": refs(order)}
        error = shop.post(f"/api/orders/{done['id']}/{path}", body, 409)
        assert error["code"] == "CHANGED_ELSEWHERE"
    assert asked.coming() == [0, 0, 0]


def test_order_without_price(shop):
    """가격 없이 주문하기: 주문 글이 나오고 답 없이 "보냈어요"로 끝난다."""
    asked = Asked(shop, asks_price=False)
    assert asked.order["message"].startswith("[주문] 하루살림")
    assert "3. 텀블러 170개\n" in asked.order["message"]
    shop.ordered(asked.order)
    assert asked.coming() == [300, 100, 170]


def test_nothing_to_ask(shop):
    """가격을 모두 알면 물을 것이 없다. 보통 주문이 된다."""
    supplier = shop.supplier()
    product = shop.product(supplier=supplier)
    seen = shop.items()[product]
    item = {"product_id": product, "seen_qty": 170, "seen_basis": seen["basis"], "qty": 170}
    body = {"supplier_id": supplier, "items": [item], "asks_price": True}
    assert not shop.post("/api/orders/approve", body)["asks_price"]


def test_letter_preview(asked):
    """복사할 주문 글: 고친 수량과 가격으로, 산 상품만 담는다. 아무것도 저장하지 않는다."""
    a, _, c = asked.order["lines"]
    body = {"lines": [{"id": a["id"], "qty": 200}, {"id": c["id"], "unit_price": 3000}]}
    made = asked.shop.post(f"/api/orders/{asked.order['id']}/letter", body)
    assert made["message"] == (
        "[주문] 하루살림\n\n1. 수세미 200개 (500원)\n2. 텀블러 170개 (3,000원)\n\n"
        "바뀐 가격과 도착일 알려 주세요"
    )
    assert asked.shop.get(f"/api/orders/{asked.order['id']}") == asked.order


def test_skip_keeps_the_restock_date(shop):
    """원래 거래처에 물건이 없어 다른 곳에 물은 상품: 안 샀어도 다시 들어오는 날은 그대로다."""
    usual, other = shop.supplier(), shop.supplier("바다상사")
    product = shop.product(supplier=usual, price=None)
    hold = {"product_ids": [product], "reason": "supplier_out", "until_on": day(9)}
    shop.post("/api/holds", hold)
    plan = shop.get(f"/api/plans?product_ids={product}&supplier_id={other}")["items"][0]
    qty = plan["order_qty"]
    item = {"product_id": product, "seen_qty": qty, "seen_basis": plan["basis"], "qty": qty}
    body = {"supplier_id": other, "items": [item], "asks_price": True}
    order = shop.post("/api/orders/approve", body)
    lines = [{**refs(order)[0], "answer": "skip"}]
    shop.post(f"/api/orders/{order['id']}/ordered", {"lines": lines})
    alive = [hold for hold in shop.rows(ProductHold) if hold.ended_at is None]
    assert [(h.reason, h.until_on.isoformat()) for h in alive] == [("supplier_out", day(9))]


def test_other_place_does_not_get_the_usual_price(shop):
    """다른 거래처에 보내는 글에 원래 거래처의 가격을 적지 않는다."""
    usual, other = shop.supplier(), shop.supplier("바다상사")
    shop.patch("/api/workspace", {"name": "하루살림"})
    product = shop.product("컵", supplier=usual, price=3000)
    plan = shop.get(f"/api/plans?product_ids={product}&supplier_id={other}")["items"][0]
    qty = plan["order_qty"]
    item = {"product_id": product, "seen_qty": qty, "seen_basis": plan["basis"], "qty": qty}
    body = {"supplier_id": other, "items": [item], "asks_price": True}
    order = shop.post("/api/orders/approve", body)
    assert (order["asks_price"], order["total"]["unknown_count"]) == (True, 1)
    assert f"1. 컵 {qty}개 (얼마예요?)" in order["message"]
    assert shop.read(product)["unit_price"] == 3000  # 원래 거래처의 가격은 그대로다


@pytest.mark.parametrize(("place", "price"), [("하늘상사", 3000), ("바다상사", None)])
def test_direct_order_price(shop, place, price):
    """직접 적은 주문도 늘 사는 곳일 때만 적어 둔 가격을 쓴다."""
    shops = {name: shop.supplier(name) for name in ("하늘상사", "바다상사")}
    product = shop.product("컵", supplier=shops["하늘상사"], price=3000)
    order = shop.direct(shops[place], [{"product_id": product, "qty": 10}])
    assert order["lines"][0]["unit_price"] == price


def test_skip_on_the_restock_day(shop, set_day):
    """다시 들어오는 날이 된 뒤에 "안 샀어요"라고 하면 바로 다시 제안하지 않는다."""
    usual, other = shop.supplier(), shop.supplier("바다상사")
    product = shop.product(supplier=usual)
    hold = {"product_ids": [product], "reason": "supplier_out", "until_on": day(1)}
    shop.post("/api/holds", hold)
    plan = shop.get(f"/api/plans?product_ids={product}&supplier_id={other}")["items"][0]
    qty = plan["order_qty"]
    item = {"product_id": product, "seen_qty": qty, "seen_basis": plan["basis"], "qty": qty}
    body = {"supplier_id": other, "items": [item], "asks_price": True}
    order = shop.post("/api/orders/approve", body)
    set_day(1)  # 다시 들어오는 날. 오늘 화면은 아직 열지 않았다
    lines = [{**refs(order)[0], "answer": "skip"}]
    shop.post(f"/api/orders/{order['id']}/ordered", {"lines": lines})
    alive = [hold.reason for hold in shop.rows(ProductHold) if hold.ended_at is None]
    assert alive == ["skip_once"]
    assert product not in shop.items()


def test_split_counts_as_one_order(shop, set_day):
    """한 달치를 한 번 정해 나눠 샀으면 한 번이다. "늘 한 달치씩 사시나요?"를 묻지 않는다."""
    supplier = shop.supplier()
    products = [shop.product(name, supplier=supplier, price=None) for name in ("가컵", "나컵")]

    def approve(**values) -> dict:
        """제안보다 160개(16일치) 더 산다."""
        seen = shop.items()
        items = [
            {
                "product_id": p,
                "seen_qty": seen[p]["order_qty"],
                "seen_basis": seen[p]["basis"],
                "qty": seen[p]["order_qty"] + 160,
            }
            for p in products
            if p in seen
        ]
        body = {"supplier_id": supplier, "items": items, **values}
        return shop.post("/api/orders/approve", body)

    def send(order: dict, *answers) -> dict:
        """상품마다 답하고 물어볼 것이 있는지 본다."""
        lines = [{**ref, "answer": a} for ref, a in zip(refs(order), answers, strict=True)]
        done = shop.post(f"/api/orders/{order['id']}/ordered", {"lines": lines})
        return done, shop.get(f"/api/orders/{done['id']}/question")["question"]

    first, question = send(approve(asks_price=True), "bought", "later")
    assert question is None
    set_day(1)
    rest = shop.get(f"/api/orders/{shop.today()['waiting'][0]['order_id']}")
    second, question = send(rest, "bought")
    assert question is None  # 두 번째 주문이 아니라 나머지 절반이다
    set_day(6)
    shop.arrive(shop.get(f"/api/orders/{first['id']}"))
    shop.arrive(shop.get(f"/api/orders/{second['id']}"))
    for product in products:
        shop.count(product, 50)
    _, question = send(approve(), "bought", "bought")
    assert question["kind"] == "span"  # 이번이 진짜 두 번째다
