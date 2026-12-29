"""답한 값이 실제와 다르면 한 번 묻기(M16). 01 문서 8-1절. 숫자만 보는 시험은 calc에 있다."""

from datetime import date  # 날짜

import pytest  # 테스트 도구

from app.models import LearnedAnswer, Supplier  # 답 표, 거래처 표
from tests.shop.conftest import Shop, day, refs  # 가게 하나, 날짜, 줄 번호

KEEP = {"qty": 170, "approved": "separate"}  # 직접 적은 주문 한 줄
WEEKDAYS = {"lead_days": 5, "count_weekends": False, "delivers_weekend": False}  # N45 거래처


@pytest.fixture
def sold(shop) -> tuple[Shop, int, int]:
    """주말에도 5일 만에 온다고 답한 가게의 거래처와 상품. 재고 50개, 하루 10개."""
    supplier = shop.supplier()
    return shop, supplier, shop.product(supplier=supplier)


@pytest.fixture
def trip(sold, set_day):
    """`trip(0, 8)`이면 오늘 주문한 것과 온 것을 8일 뒤에 함께 적는다."""
    shop, supplier, product = sold

    def run(ordered: int, arrived: int, *got, **values) -> dict:
        set_day(arrived)
        line = {"product_id": product, **KEEP}
        order = shop.direct(supplier, [line], ordered_on=day(ordered))
        return shop.arrive(order, *got, **values)

    return run


def asked(shop: Shop, order: dict) -> dict | None:
    """이 주문을 보고 묻는 것."""
    return shop.get(f"/api/orders/{order['id']}/question")["question"]


def reply(shop: Shop, question: dict, yes: bool = True, status: int = 200, **target) -> dict:
    """질문에 답한다. target은 order_id나 product_id다."""
    seen = {name: question[name] for name in ("kind", "evidence", "to")}
    return shop.post("/api/questions/answer", {**seen, **target, "yes": yes}, status)


def terms(shop: Shop) -> tuple:
    """거래처 칸에 저장된 값. 비어 있으면 None이다."""
    row = shop.rows(Supplier)[0]
    return row.lead_days, row.count_weekends, row.delivers_weekend, row.span_days


# ----- 걸리는 날과 주말 -----


def test_n46_late_yes_and_undo(sold, trip):
    """N46: "네"면 8일로 계산하고, 계산 보기에 전 값을 남기고, 되돌리면 사업장 값을 다시 쓴다."""
    shop, _, product = sold
    other = shop.product(
        "머그컵", supplier=shop.supplier("바다상사")
    )  # 같은 5일을 쓰던 다른 거래처
    came = trip(0, 8)
    question = asked(shop, came["order"])
    assert question == {
        "kind": "late",
        "evidence": f"batch:{came['batch_id']}",
        "from": 5,
        "to": 8,
        "arrived_on": day(8),
        "skips_weekends": False,
    }
    row = reply(shop, question, order_id=came["order"]["id"])
    assert terms(shop) == (8, False, None, None)  # 세는 방법은 5일일 때 그대로다
    assert shop.read(product)["reorder_point"] == 110
    assert shop.read(other)["reorder_point"] == 80  # 다른 거래처는 그대로다
    assert asked(shop, came["order"]) is None

    shop.count(product, 50)
    item = shop.items()[product]
    assert item["order_qty"] == 170
    assert item["learned"] == {"answer_id": row["id"], "kind": "late", "before_qty": 170}
    shop.count(product, 100)  # 전에는 80개가 되어야 주문했다
    item = shop.items()[product]
    assert (item["order_qty"], item["learned"]["before_qty"]) == (150, None)

    shop.post(f"/api/questions/{row['id']}/undo")
    assert terms(shop) == (None, None, None, None)  # 5가 아니라 빈 칸으로 돌아간다
    assert product not in shop.items()
    error = shop.post(f"/api/questions/{row['id']}/undo", status=409)
    assert error["code"] == "CANNOT_UNDO"


def test_n87_counts_the_same_way(sold, trip):
    """N87: 주말을 빼고 센 11일이다. 날수만 보내면 달력 11일로 바뀌어 품절된다."""
    shop, supplier, _ = sold
    shop.patch(f"/api/suppliers/{supplier}", {**WEEKDAYS, "lead_days": 8})
    came = trip(0, 15)
    question = asked(shop, came["order"])
    assert (question["to"], question["skips_weekends"]) == (11, True)
    reply(shop, question, order_id=came["order"]["id"])
    assert terms(shop) == (11, False, False, None)
    seen = shop.get("/api/suppliers")["suppliers"][0]
    assert seen["wait_days"] == 15


def test_n45_n47_n49_not_asked(sold, trip):
    """예정대로 왔거나, 하루 늦었거나, 나눠 왔으면 묻지 않는다."""
    shop, supplier, _ = sold
    assert asked(shop, trip(0, 6)["order"]) is None  # N47
    first = trip(10, 15, 100)["order"]  # N49: 5일 만에 100개, 나머지는 11일 만에
    assert asked(shop, first) is None
    assert asked(shop, trip_rest(shop, first)) is None
    shop.patch(f"/api/suppliers/{supplier}", WEEKDAYS)
    assert asked(shop, trip(21, 28)["order"]) is None  # N45


def trip_rest(shop: Shop, order: dict) -> dict:
    """남은 것이 더 늦게 왔다."""
    return shop.arrive(shop.get(f"/api/orders/{order['id']}"))["order"]


def test_unknown_day_is_not_learned(sold, trip):
    """온 날을 모르면 배우지 않는다."""
    shop, _, _ = sold
    assert asked(shop, trip(0, 9, arrived_on=None)["order"]) is None


def test_closed_rest_is_learned(sold, trip):
    """[임시] 나머지를 "안 와요"로 끝낸 주문도 한 번에 왔으면 배운다."""
    shop, _, _ = sold
    order = trip(0, 8, 100)["order"]
    assert asked(shop, order) is None  # 아직 더 올 것이 있다
    line = order["lines"][0]
    shop.post(f"/api/order-lines/{line['id']}/close", {"version": line["version"]})
    assert asked(shop, order)["to"] == 8


def test_n48_early_twice_skips_split_order(sold, trip):
    """N48: 3일, 나눠서 옴, 2일이면 연속 두 번이다. 긴 쪽인 3일을 묻는다."""
    shop, _, _ = sold
    assert asked(shop, trip(0, 3)["order"]) is None
    trip_rest(shop, trip(4, 6, 100)["order"])
    order = trip(10, 12)["order"]
    question = asked(shop, order)
    assert (question["kind"], question["to"]) == ("early", 3)
    reply(shop, question, order_id=order["id"])
    assert terms(shop) == (3, False, None, None)


def test_n50_weekend(sold, trip):
    """N50: 토요일에 왔다. 주말만 바꾸고 날수는 사업장 값 그대로 둔다."""
    shop, _, _ = sold
    shop.patch("/api/workspace", {"delivers_weekend": False})
    order = trip(0, 5)["order"]
    question = asked(shop, order)
    assert (question["kind"], question["from"], question["to"]) == ("weekend", 5, 5)
    row = reply(shop, question, order_id=order["id"])
    assert terms(shop) == (None, None, True, None)
    shop.post(f"/api/questions/{row['id']}/undo")
    assert terms(shop) == (None, None, None, None)


def test_weekend_never_shortens_the_wait(sold, trip):
    """[임시] 금요일 주문이 다음 주 토요일에 왔다. 달력 8일로 세야 재주문점이 80으로 줄지 않는다."""
    shop, supplier, product = sold
    shop.patch(f"/api/suppliers/{supplier}", WEEKDAYS)
    order = trip(4, 12)["order"]  # 1월 1일(금) → 9일(토)
    question = asked(shop, order)
    assert (question["kind"], question["from"], question["to"]) == ("weekend", 5, 8)
    row = reply(shop, question, order_id=order["id"])
    assert terms(shop) == (8, True, True, None)
    assert shop.read(product)["reorder_point"] == 110
    shop.post(f"/api/questions/{row['id']}/undo")
    assert terms(shop) == (5, False, False, None)


def test_n54_refused_twice(sold, trip, set_day):
    """N54: "이번만" 뒤에 두 번 더 늦으면 한 번만 다시 묻고, 또 거절하면 끝이다."""
    shop, _, _ = sold
    order = trip(0, 8)["order"]
    reply(shop, asked(shop, order), yes=False, order_id=order["id"])
    assert terms(shop) == (None, None, None, None)
    set_day(9)
    assert asked(shop, order) is None  # 같은 도착으로 다시 묻지 않는다
    assert asked(shop, trip(2, 9)["order"]) is None  # 7일: 한 번 더
    assert asked(shop, trip(5, 10)["order"]) is None  # 예정대로
    order = trip(3, 11)["order"]  # 8일: 두 번째
    reply(shop, asked(shop, order), yes=False, order_id=order["id"])
    for start in (4, 5, 6):
        assert asked(shop, trip(start, start + 8)["order"]) is None


def test_refusal_is_forgotten_when_the_value_changes(sold, trip):
    """거절한 뒤에 걸리는 날을 직접 고쳤으면 그 거절은 세지 않는다."""
    shop, supplier, _ = sold
    order = trip(0, 8)["order"]
    reply(shop, asked(shop, order), yes=False, order_id=order["id"])
    shop.patch(f"/api/suppliers/{supplier}", {"lead_days": 6})
    assert asked(shop, trip(10, 18)["order"])["from"] == 6


def test_one_question_a_day(sold, trip, set_day):
    """하루에 하나만 묻는다. 늦은 것과 주말이 겹치면 늦은 것이 먼저다."""
    shop, supplier, _ = sold
    shop.patch(f"/api/suppliers/{supplier}", WEEKDAYS)
    order = trip(0, 12)["order"]  # 1월 9일(토)
    question = asked(shop, order)
    assert question["kind"] == "late"
    reply(shop, question, yes=False, order_id=order["id"])
    assert asked(shop, order) is None
    set_day(13)
    assert asked(shop, order)["kind"] == "weekend"


def test_only_the_last_trip_is_asked(sold, trip):
    """그 뒤에 온 주문이 있으면 지난 주문으로 묻지 않는다."""
    shop, _, _ = sold
    late = trip(0, 8)["order"]
    trip(10, 15)
    assert asked(shop, late) is None


# ----- 근거가 없던 일이 되었을 때 -----


def test_undo_receipt_gives_the_value_back(sold, trip):
    """ "네" 뒤에 그 도착을 되돌리면 배운 값도 돌아가고, 다시 적으면 또 물을 수 있다."""
    shop, _, _ = sold
    came = trip(0, 8)
    reply(shop, asked(shop, came["order"]), order_id=came["order"]["id"])
    back = shop.undo_receipt(came["batch_id"])
    assert (back["unlearned"], terms(shop)) == (True, (None, None, None, None))
    again = shop.arrive(back["order"], arrived_on=day(7))
    assert asked(shop, again["order"])["to"] == 7
    assert shop.undo_receipt(again["batch_id"])["unlearned"] is False  # 답하지 않았다


def test_undo_receipt_keeps_a_newer_value(sold, trip):
    """그 뒤에 직접 고친 값은 도착을 되돌려도 건드리지 않는다."""
    shop, supplier, _ = sold
    came = trip(0, 8)
    row = reply(shop, asked(shop, came["order"]), order_id=came["order"]["id"])
    shop.patch(f"/api/suppliers/{supplier}", {"lead_days": 10})
    assert shop.post(f"/api/questions/{row['id']}/undo", status=409)["code"] == "CANNOT_UNDO"
    assert shop.undo_receipt(came["batch_id"])["unlearned"] is False
    assert terms(shop)[0] == 10


def test_two_answers_from_one_arrival_go_back_together(sold, trip, set_day):
    """한 도착으로 날수와 주말을 모두 바꿨으면 나중 것부터 돌려 처음 값이 남는다."""
    shop, supplier, _ = sold
    shop.patch(f"/api/suppliers/{supplier}", WEEKDAYS)
    came = trip(0, 12)
    order = came["order"]
    reply(shop, asked(shop, order), order_id=order["id"])
    set_day(13)
    reply(shop, asked(shop, order), order_id=order["id"])
    assert terms(shop) == (12, True, True, None)
    assert shop.undo_receipt(came["batch_id"])["unlearned"] is True
    assert terms(shop) == (5, False, False, None)


@pytest.mark.parametrize("days", [(10, 8), (8,)])
def test_directly_saved_value_is_kept(sold, trip, days):
    """직접 저장하면 배운 값과 같은 8일이어도 직접 저장한 것이다. 도착을 되돌려도 그대로다."""
    shop, supplier, _ = sold
    came = trip(0, 8)
    row = reply(shop, asked(shop, came["order"]), order_id=came["order"]["id"])
    for lead in days:
        shop.patch(f"/api/suppliers/{supplier}", {"lead_days": lead})
    assert shop.post(f"/api/questions/{row['id']}/undo", status=409)["code"] == "CANNOT_UNDO"
    assert shop.undo_receipt(came["batch_id"])["unlearned"] is False
    assert terms(shop)[0] == 8


def test_other_columns_do_not_settle_the_answer(sold, trip):
    """거래처 이름만 고쳤으면 배운 값은 아직 되돌릴 수 있다."""
    shop, supplier, _ = sold
    came = trip(0, 8)
    reply(shop, asked(shop, came["order"]), order_id=came["order"]["id"])
    shop.patch(f"/api/suppliers/{supplier}", {"name": "새이름상사"})
    assert shop.undo_receipt(came["batch_id"])["unlearned"] is True


def test_newer_yes_settles_the_older_one(sold, trip):
    """8일로 배운 뒤 3일로, 다시 8일로 배웠다. 첫 도착을 되돌려도 지금 8일은 세 번째 것이다."""
    shop, _, _ = sold
    first = trip(0, 8)
    reply(shop, asked(shop, first["order"]), order_id=first["order"]["id"])
    trip(9, 12)
    fast = trip(13, 16)["order"]
    reply(shop, asked(shop, fast), order_id=fast["id"])
    assert terms(shop)[0] == 3
    late = trip(17, 25)["order"]
    reply(shop, asked(shop, late), order_id=late["id"])
    assert shop.undo_receipt(first["batch_id"])["unlearned"] is False
    assert terms(shop)[0] == 8


@pytest.mark.parametrize("which", [0, 1])
def test_early_needs_both_arrivals(sold, trip, which):
    """연속 두 번 빨라서 배웠으면 둘 중 어느 도착을 되돌려도 배운 값이 돌아간다."""
    shop, _, _ = sold
    trips = [trip(0, 3), trip(4, 6)]
    reply(shop, asked(shop, trips[1]["order"]), order_id=trips[1]["order"]["id"])
    assert terms(shop)[0] == 3
    assert shop.undo_receipt(trips[which]["batch_id"])["unlearned"] is True
    assert terms(shop) == (None, None, None, None)


# ----- 며칠치 -----


def big_order(shop: Shop, supplier: int, *products: int, more: int = 160) -> dict:
    """제안보다 more개 더 주문한다. 하루 10개라 160개면 16일치다."""
    seen = shop.items()
    items = [
        {
            "product_id": p,
            "seen_qty": seen[p]["order_qty"],
            "seen_basis": seen[p]["basis"],
            "qty": seen[p]["order_qty"] + (more if n == 0 else 0),  # 첫 상품만 더 산다
        }
        for n, p in enumerate(products)
    ]
    order = shop.post("/api/orders/approve", {"supplier_id": supplier, "items": items})
    return shop.ordered(order)


def two_months(shop: Shop, set_day, supplier: int, *products: int, last: int = 130) -> dict:
    """한 달치쯤을 두 번 주문한다. 재고 50개에서 330개, 다음에는 300개다."""
    first = big_order(shop, supplier, *products)
    assert asked(shop, first) is None  # 한 번으로는 묻지 않는다
    set_day(5)
    shop.arrive(first)
    set_day(6)
    for product in products:
        shop.count(product, 50)
    return big_order(shop, supplier, *products, more=last)


def test_n51_a_month(sold, set_day):
    """N51: 330개와 300개. "네"면 거래처의 며칠치가 30일이 된다."""
    shop, supplier, product = sold
    order = two_months(shop, set_day, supplier, product)
    assert [line["qty"] for line in order["lines"]] == [300]
    question = asked(shop, order)
    assert question == {"kind": "span", "evidence": f"order:{order['id']}", "from": 14, "to": 30}
    reply(shop, question, order_id=order["id"])
    assert terms(shop) == (None, None, None, 30)
    order = shop.get(f"/api/orders/{order['id']}")
    assert order["lines"][0]["due_on"] == day(11)  # 이미 보낸 주문은 그대로다
    set_day(11)
    shop.arrive(order)
    shop.count(product, 50)
    item = shop.items()[product]
    assert (item["order_qty"], item["learned"]["before_qty"]) == (330, 170)


@pytest.mark.parametrize(
    ("names", "asks"), [(("가컵", "나컵", "다컵"), False), (("가컵", "나컵"), True)]
)
def test_n53_half_of_the_products(shop, set_day, names, asks):
    """N53: 3개 가운데 1개만 한 달치면 묻지 않는다. 절반이면 묻는다."""
    supplier = shop.supplier()
    products = [shop.product(name, supplier=supplier) for name in names]
    order = two_months(shop, set_day, supplier, *products)
    assert (asked(shop, order) is not None) == asks


@pytest.mark.parametrize("how", ["undo-ordered", "cancel", "line-cancel", "supplier-out"])
def test_order_gone_gives_the_span_back(sold, set_day, how):
    """주문했어요를 되돌리거나 취소하면 그 주문을 보고 바꾼 며칠치도 돌아간다."""
    shop, supplier, product = sold
    order = two_months(shop, set_day, supplier, product)
    reply(shop, asked(shop, order), order_id=order["id"])
    line = order["lines"][0]
    path, body = {
        "undo-ordered": (f"/api/orders/{order['id']}/undo-ordered", None),
        "cancel": (f"/api/orders/{order['id']}/cancel", {"lines": refs(order)}),
        "line-cancel": (f"/api/order-lines/{line['id']}/cancel", {"version": line["version"]}),
        "supplier-out": (
            f"/api/order-lines/{line['id']}/supplier-out",
            {"version": line["version"]},
        ),
    }[how]
    assert shop.post(path, body)["unlearned"] is True
    assert terms(shop) == (None, None, None, None)


def test_span_needs_both_orders(shop, set_day):
    """며칠치도 앞 주문을 취소하면 돌아간다. 취소를 되돌리면 배운 값도 되살아난다."""
    supplier = shop.supplier()
    products = [shop.product(name, supplier=supplier) for name in ("가컵", "나컵")]
    first = big_order(shop, supplier, products[0])
    set_day(1)
    last = big_order(shop, supplier, products[1])
    reply(shop, asked(shop, last), order_id=last["id"])
    gone = shop.cancel(first)
    assert (gone["unlearned"], terms(shop)) == (True, (None, None, None, None))
    later = shop.cancel(last)  # 근거 둘이 모두 없어졌다
    undo_line(shop, gone)
    assert terms(shop)[3] is None  # 하나만 살아나면 아직 연속 두 번이 아니다
    undo_line(shop, later)
    assert terms(shop)[3] == 30


def test_partial_cancel_checks_the_rest(shop, set_day):
    """2개 가운데 한 달치인 상품만 취소하면 남은 것은 14일치뿐이라 며칠치가 돌아간다."""
    supplier = shop.supplier()
    products = [shop.product(name, supplier=supplier) for name in ("가컵", "나컵")]
    order = two_months(shop, set_day, supplier, *products)
    reply(shop, asked(shop, order), order_id=order["id"])
    month, usual = sorted(order["lines"], key=lambda line: -line["qty"])

    def cancel(line: dict) -> dict:
        body = {"version": line["version"]}
        return shop.post(f"/api/order-lines/{line['id']}/cancel", body)

    def back(line: dict) -> None:
        now = {row["id"]: row for row in shop.get(f"/api/orders/{order['id']}")["lines"]}
        body = {"version": now[line["id"]]["version"]}
        shop.post(f"/api/order-lines/{line['id']}/undo", body)

    assert (cancel(usual)["unlearned"], terms(shop)[3]) == (False, 30)  # 한 달치인 것은 남았다
    back(usual)
    assert (cancel(month)["unlearned"], terms(shop)[3]) == (True, None)
    back(month)
    assert terms(shop)[3] == 30


def undo_line(shop: Shop, order: dict) -> dict:
    """첫 상품의 취소를 되돌린다."""
    line = order["lines"][0]
    return shop.post(f"/api/order-lines/{line['id']}/undo", {"version": line["version"]})


@pytest.mark.parametrize("how", ["cancel", "supplier-out"])
@pytest.mark.parametrize("between", ["nothing", "changed", "same", "undone"])
def test_undo_cancel_brings_the_span_back(sold, set_day, how, between):
    """취소 때문에 돌아간 답만, 지금 값이 전 값과 같을 때만 되살린다."""
    shop, supplier, product = sold
    order = two_months(shop, set_day, supplier, product)
    row = reply(shop, asked(shop, order), order_id=order["id"])
    if between == "undone":  # 취소하기 전에 사용자가 직접 되돌렸다
        shop.post(f"/api/questions/{row['id']}/undo")
    line = order["lines"][0]
    gone = shop.post(f"/api/order-lines/{line['id']}/{how}", {"version": line["version"]})
    assert terms(shop)[3] is None
    if between == "changed":
        shop.patch(f"/api/suppliers/{supplier}", {"span_days": 7})
    if between == "same":  # 전 값과 같게 직접 저장했다
        shop.patch(f"/api/suppliers/{supplier}", {"span_days": None})
    undo_line(shop, gone)
    want = {"nothing": 30, "changed": 7, "same": None, "undone": None}[between]
    assert terms(shop)[3] == want
    if between == "nothing":  # 되살아난 답은 다시 되돌릴 수 있다
        shop.post(f"/api/questions/{row['id']}/undo")
        assert terms(shop)[3] is None


def test_direct_orders_are_skipped(sold, set_day):
    """제안 없이 직접 적은 주문은 며칠치인지 몰라 건너뛴다. 사이에 끼어도 연속 두 번이다."""
    shop, supplier, product = sold
    first = big_order(shop, supplier, product)
    set_day(5)
    shop.arrive(first)
    set_day(6)
    shop.count(product, 200)
    direct = shop.direct(supplier, [{"product_id": product, "qty": 1}], ordered_on=day(6))
    assert asked(shop, direct) is None
    shop.cancel(direct)
    direct = shop.direct(supplier, [{"product_id": product, "qty": 1}], ordered_on=day(6))
    shop.arrive(direct)
    shop.count(product, 50)
    assert asked(shop, big_order(shop, supplier, product, more=130))["kind"] == "span"


# ----- 하루 판매량 -----


def sales(shop: Shop, product: int) -> dict | None:
    """다시 센 재고를 보고 묻는 것."""
    return shop.get(f"/api/products/{product}/question")["question"]


def test_n75_counted_again(sold, set_day):
    """N75: 하루 10개를 4개로. 제안은 58개, 전 값이면 170개다."""
    shop, _, product = sold
    assert sales(shop, product) is None  # 처음 센 것은 견줄 것이 없다
    set_day(5)
    shop.count(product, 30)
    question = sales(shop, product)
    count = question.pop("evidence")
    assert count.startswith("count:")
    assert question == {
        "kind": "sales",
        "from": [10, 1],
        "to": [4, 1],
        "from_text": "하루 10개",
        "to_text": "하루 4개",
    }
    row = reply(shop, {**question, "evidence": count}, product_id=product)
    seen = shop.read(product)
    assert (seen["sales_qty"], seen["sales_days"]) == (4, 1)
    item = shop.items()[product]
    assert (item["order_qty"], item["learned"]["before_qty"]) == (58, 170)
    shop.post(f"/api/questions/{row['id']}/undo")
    item = shop.items()[product]
    assert (item["order_qty"], item["learned"]) == (170, None)


def test_n75_arrival_between(sold, set_day):
    """N75: 그 사이 20개가 왔으면 하루 8개라 묻지 않는다. 그 도착을 다시 센 뒤에 적어도 같다."""
    shop, supplier, product = sold
    line = {"product_id": product, "qty": 20}
    order = shop.direct(supplier, [line])
    set_day(3)
    came = shop.arrive(order)
    set_day(5)
    shop.count(product, 30)
    assert sales(shop, product) is None
    order = shop.undo_receipt(came["batch_id"])["order"]
    assert sales(shop, product)["to"] == [4, 1]
    shop.arrive(order, arrived_on=day(3))  # 센 재고에 이미 들어 있던 도착
    assert sales(shop, product) is None


def test_undone_arrival_gives_the_sales_back(shop, set_day):
    """100개, 50개 도착, 5일째 50개면 하루 20개다. 도착을 되돌리면 50 ÷ 5 = 10개라 전 값이 맞다."""
    supplier = shop.supplier()
    product = shop.product("컵", supplier=supplier, stock=100)
    order = shop.direct(supplier, [{"product_id": product, "qty": 50}])
    set_day(3)
    batch = shop.arrive(order)["batch_id"]
    set_day(5)
    shop.count(product, 50)
    question = sales(shop, product)
    assert question["to"] == [20, 1]
    reply(shop, question, product_id=product)
    assert shop.read(product)["sales_qty"] == 20
    assert shop.undo_receipt(batch)["unlearned"] is True
    assert (shop.read(product)["sales_qty"], shop.read(product)["sales_days"]) == (10, 1)


def test_unrelated_arrival_keeps_the_sales(shop, set_day):
    """20개로 배운 날 90개로 다시 적으면 어림은 22개가 된다. 다음 날의 도착은 그 어림과 상관없다."""
    supplier = shop.supplier()
    product = shop.product("컵", supplier=supplier, stock=200)
    set_day(5)
    shop.count(product, 100)
    reply(shop, sales(shop, product), product_id=product)
    shop.count(product, 90)
    set_day(6)
    order = shop.direct(supplier, [{"product_id": product, "qty": 50}])
    assert shop.undo_receipt(shop.arrive(order)["batch_id"])["unlearned"] is False
    assert shop.read(product)["sales_qty"] == 20


def test_empty_days_do_not_lower_the_sales(sold, set_day):
    """5일째 다 팔려 18일째까지 비어 있었다. 25일로 나눈 하루 4.8개는 판매량이 아니다."""
    shop, supplier, product = sold
    order = shop.direct(supplier, [{"product_id": product, "qty": 170}])
    set_day(18)
    shop.arrive(order)
    set_day(25)
    shop.count(product, 100)
    assert sales(shop, product) is None


def test_slow_sales_without_arrival_are_asked(sold, set_day):
    """10일 동안 온 물건이 없는데 남아 있으면 비었던 적이 없다. (50 - 10) ÷ 10 = 하루 4개."""
    shop, _, product = sold
    set_day(10)
    shop.count(product, 10)
    assert sales(shop, product)["to"] == [4, 1]


def test_same_day_counts_are_one(sold, set_day):
    """거절한 다음 날 두 번 세도 "두 번 더"가 아니다. 셋째 날에 또 다르면 다시 묻는다."""
    shop, _, product = sold
    shop.patch(f"/api/products/{product}", {"sales_qty": 3, "sales_days": 1})
    shop.count(product, 200)
    set_day(5)
    shop.count(product, 150)
    reply(shop, sales(shop, product), yes=False, product_id=product)
    shop.count(product, 149)  # 거절한 날에 다시 세어도 그 거절은 남는다
    set_day(6)
    for left in (141, 140):
        shop.count(product, left)
        assert sales(shop, product) is None
    set_day(7)
    shop.count(product, 130)
    assert sales(shop, product)["kind"] == "sales"


def test_recounted_sales_are_named_apart(sold, set_day):
    """다시 센 재고로 배운 판매량이면 걸리는 날을 나중에 배워도 그렇다고 알린다."""
    shop, supplier, product = sold
    assert shop.items()[product]["source"] == shop.read(product)["source"] == "assumed"
    set_day(5)
    shop.count(product, 30)
    reply(shop, sales(shop, product), product_id=product)
    set_day(14)
    order = shop.direct(supplier, [{"product_id": product, "qty": 1}], ordered_on=day(6))
    late = shop.arrive(order)["order"]
    reply(shop, asked(shop, late), order_id=late["id"])
    shop.count(product, 5)
    item = shop.items()[product]
    assert (item["learned"]["kind"], item["source"]) == ("late", "recounted")
    assert shop.read(product)["source"] == "recounted"
    shop.patch(f"/api/products/{product}", {"sales_qty": 4, "sales_days": 1})  # 같은 값이어도
    assert shop.items()[product]["source"] == shop.read(product)["source"] == "assumed"


def test_arrival_inside_the_first_count_is_not_added(sold, set_day):
    """앞에 센 재고 50개에 들어 있던 20개는 다시 더하지 않는다. 온 날을 모르면 배우지 않는다."""
    shop, supplier, product = sold
    order = shop.direct(supplier, [{"product_id": product, "qty": 20}])
    came = shop.arrive(order, in_count=True)  # 센 날에 왔고 이미 세었다
    set_day(5)
    shop.count(product, 30)
    assert sales(shop, product)["to"] == [4, 1]
    order = shop.undo_receipt(came["batch_id"])["order"]
    shop.arrive(order, arrived_on=None, in_count=True)
    assert sales(shop, product) is None


def test_missing_arrival_is_not_saved(sold, set_day):
    """팔렸을 텐데 줄지 않았으면 안 적은 도착이 있는지만 묻는다. 답을 받는 질문이 아니다."""
    shop, _, product = sold
    set_day(5)
    shop.count(product, 60)
    question = sales(shop, product)
    assert (question["kind"], question["to"], question["to_text"]) == ("missing", None, None)
    reply(shop, question, product_id=product, status=422)
    assert shop.rows(LearnedAnswer) == []


def test_zero_or_too_soon_is_not_asked(sold, set_day):
    """다시 센 재고가 0개거나 5일이 안 됐으면 묻지 않는다."""
    shop, _, product = sold
    set_day(4)
    shop.count(product, 45)
    assert sales(shop, product) is None
    set_day(5)
    shop.count(product, 0)
    assert sales(shop, product) is None


# ----- 답을 보낼 때 -----


def test_answer_must_match_what_was_seen(sold, trip):
    """화면을 본 뒤에 값이 바뀌었으면 저장하지 않는다. 두 번 눌러도 한 번만 바뀐다."""
    shop, supplier, _ = sold
    order = trip(0, 8)["order"]
    question = asked(shop, order)
    error = reply(shop, {**question, "to": 9}, order_id=order["id"], status=409)
    assert error["code"] == "QUESTION_CHANGED"
    shop.patch(f"/api/suppliers/{supplier}", {"lead_days": 8})
    reply(shop, question, order_id=order["id"], status=409)  # 이미 8일로 고쳤다
    shop.patch(f"/api/suppliers/{supplier}", {"lead_days": 5})
    body = {k: question[k] for k in ("kind", "evidence", "to")}
    body |= {"order_id": order["id"], "yes": True}
    answers = [shop.post("/api/questions/answer", body, key="same-key-1") for _ in range(2)]
    assert answers[0] == answers[1]
    assert len(shop.rows(LearnedAnswer)) == 1
    reply(shop, question, order_id=order["id"], status=409)  # 다른 기기에서 또 눌렀다
    shop.post("/api/questions/answer", {**body, "product_id": 1}, 422)


def test_old_screen_cannot_approve_the_old_quantity(sold, trip):
    """ "네" 뒤에 옛 화면의 수량으로 승인하면 막힌다."""
    shop, supplier, product = sold
    order = trip(0, 8)["order"]
    shop.count(product, 60)
    old = shop.items()[product]
    assert old["order_qty"] == 160
    reply(shop, asked(shop, order), order_id=order["id"])
    # 5일 뒤 재고 10개였던 것이 8일 뒤에는 0개라 170개가 된다
    item = {"product_id": product, "seen_qty": 160, "seen_basis": "due", "qty": 160}
    error = shop.post("/api/orders/approve", {"supplier_id": supplier, "items": [item]}, 409)
    assert error["code"] == "PLAN_CHANGED"


# ----- 보낸 날 -----


def test_sent_yesterday(sold, set_day):
    """다음 날 "보냈어요"를 누르며 어제를 고르면 어제부터 센다. 비우면 오늘이다."""
    shop, supplier, product = sold
    order = shop.approve(supplier, product)
    set_day(2)
    path = f"/api/orders/{order['id']}/ordered"
    for wrong in (-1, 3):  # 글을 만들기 전, 내일
        error = shop.post(path, {"lines": refs(order), "ordered_on": day(wrong)}, 422)
        assert error["details"][0]["field"] == "ordered_on"
    sent = shop.post(path, {"lines": refs(order), "ordered_on": day(1)})
    assert (sent["ordered_on"], sent["lines"][0]["due_on"]) == (day(1), day(6))
    back = shop.post(f"/api/orders/{order['id']}/undo-ordered")
    assert shop.ordered(back)["ordered_on"] == day(2)


def test_sent_long_ago_can_still_be_confirmed(sold, set_day):
    """예정일이 이미 지났어도 "둘 다 맞아요"를 누를 수 있다. 날짜를 비우면 채워 둔 날 그대로다."""
    shop, supplier, product = sold
    order = shop.approve(supplier, product)
    set_day(8)
    path = f"/api/orders/{order['id']}"
    sent = shop.post(f"{path}/ordered", {"lines": refs(order), "ordered_on": day(0)})
    assert sent["lines"][0]["due_on"] == day(5)
    body = {"due_state": "confirmed", "lines": refs(sent)}
    assert shop.post(f"{path}/confirm", body)["lines"][0]["due_on"] == day(5)
    assert [row["order_id"] for row in shop.today()["ask_due"]] == [
        order["id"]
    ]  # "왔나요?"를 묻는다


def test_dates_are_what_we_think():
    """시험에 쓴 날의 요일."""
    names = [date.fromisoformat(day(n)).weekday() for n in (0, 4, 5, 12)]
    assert names == [0, 4, 5, 5]  # 월, 금, 토, 토
