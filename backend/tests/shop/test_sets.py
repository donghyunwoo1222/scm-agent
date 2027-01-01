"""7-7절의 세트 판매와 재고 단위 시험."""

import pytest  # 여러 경우를 같은 규칙으로 확인한다

from app.models import StockEvent  # 센 기록을 확인한다
from tests.shop import test_sales  # 판매 파일 화면
from tests.shop.conftest import day  # 고정 날짜
from tests.shop.test_sales import Files, month, order, result  # 판매 파일과 계산 결과
from tests.shop.test_sales_todo import answer, asked  # 반품 질문과 답
from tests.shop.test_stock_file import look, put  # 재고 파일 화면

NAME = "컵 2개 세트"  # 만든 상품 이름
files = test_sales.files  # 같은 준비 작업을 쓴다


def selling(shop, name=NAME, *, through_today=False):
    """하루에 다섯 건씩 판 상품을 만든다."""
    product = shop.product(name, stock=None, daily=5)  # 판매 기록이 없을 때의 답
    Files(shop).put(month(-30, *[5] * (30 + through_today), name=name))  # 넉넉한 실측 기간
    return product  # 센 재고를 넣을 상품


def count_set(shop, product, stock, unit, per_sale=None, **values):
    """센 줄에서 재고 단위를 함께 답한다."""
    answer = {"unit": unit, "per_sale": per_sale}  # 재고 단위와 판매 한 건의 수
    row = {"product_id": product, "shelf_qty": stock, "unshipped_qty": 0, "set_answer": answer}
    return shop.post("/api/stock/counts", {"items": [row], **values})  # 센 재고를 적는다


@pytest.mark.parametrize(
    ("unit", "daily", "point", "qty"),
    [("piece", "하루 10개", 80, 170), ("set", "하루 5세트", 40, None)],
)  # N32와 N34의 정답
def test_n32_n34(shop, unit, daily, point, qty):
    """같은 50이라도 낱개와 세트는 결과가 다르다."""
    product = selling(shop)  # 하루 다섯 건
    waiting = shop.read(product)  # 재고를 세기 전
    assert waiting["set_rule"]["pending"] is True  # 이름에서 질문을 찾는다
    assert waiting["set_rule"]["hint"] == 2  # 이름에 적힌 개수
    assert waiting["daily_text"] == "자료 없음"  # 답하기 전은 계산하지 않는다
    assert product not in shop.items()  # 제안도 만들지 않는다
    count_set(shop, product, 50, unit)  # 같은 수량을 다른 단위로 센다
    assert result(shop, product) == (daily, 50, qty)  # 판매와 재고, 제안
    assert shop.read(product)["reorder_point"] == point  # 주문할 때의 수량
    if qty is not None:  # 제안 화면에서도 수량의 단위를 알 수 있다
        assert shop.items()[product]["stock_unit"] == unit


def test_n33_and_dated_correction(shop, set_day):
    """지난 판매 전체 또는 바뀐 날부터 다시 곱한다."""
    set_day(1)  # 판매가 끝난 다음 날에 파일을 받는다
    product = selling(shop, through_today=True)  # 기준일 판매까지 파일에 들어간다
    set_day(0)  # 같은 기준일의 재고를 비교한다
    count_set(shop, product, 100, "piece", 1, counted_on=day(-5))  # 처음에는 1이라고 답한다
    assert result(shop, product) == ("하루 5개", 75, None)  # 5일 동안 25개 판매
    path = f"/api/products/{product}/set-rule"  # 구성만 고치는 주소
    same = {"per_sale": 2, "effective_on": None}  # 지난 판매도 다시 계산
    one = shop.post(path, same, key="set-rule-first")  # 한 번 바꾼다
    assert shop.post(path, same, key="set-rule-first") == one  # 같은 요청을 다시 보낸다
    assert result(shop, product) == ("하루 10개", 50, 170)  # N33
    saved = shop.rows(StockEvent)  # 원래 센 기록을 읽는다
    assert [(row.quantity, row.happened_on.isoformat()) for row in saved] == [(100, day(-5))]  # 날짜의 형태를 맞춘다
    shop.post(path, {"per_sale": 3, "effective_on": day(-1)})  # 어제와 오늘의 배송만 세 개씩이다
    assert shop.read(product)["stock"]["expected"] == 40  # 100 - 3×10 - 2×15


def test_unknown_size_and_file_gate(shop):
    """재고 파일도 답을 요구하며, 낱개로 세면 수가 필요하다."""
    name = "젓가락 세트"  # 수가 적혀 있지 않다
    product = selling(shop, name)  # 파일과 상품을 잇는다
    check = look(shop, ["상품명", "재고"], [name, 50])  # 파일을 확인한다
    assert check["rows"][0]["product_id"] == product  # 넣을 상품을 확인한다
    put(shop, 0, (product, 50, 0), status=409)  # 답하지 않은 파일은 막는다
    row = {"product_id": product, "shelf_qty": 50, "unshipped_qty": 0}  # 파일의 재고 줄
    row["set_answer"] = {"unit": "piece"}  # 몇 개인지 아직 모른다
    shop.post("/api/stock/counts", {"items": [row], "counted_on": day(0)}, status=422)
    assert shop.rows(StockEvent) == []  # 두 번 모두 기록을 만들지 않는다
    count_set(shop, product, 50, "piece", 3, counted_on=day(0))  # 세 개로 확인한다
    assert result(shop, product) == ("하루 15개", 50, 255)  # 답한 뒤부터 계산한다


def test_change_unit_checks_stock_incoming_and_price(shop):
    """발주서를 그대로 두고 세는 단위를 새 기록으로 바꾼다."""
    product = selling(shop)  # 하루 다섯 건
    count_set(shop, product, 50, "set")  # 처음에는 50세트
    shop.patch(f"/api/products/{product}", {"box_size": 5})  # 한 상자에 다섯 세트
    supplier = shop.supplier()  # 주문할 곳
    order = shop.direct(supplier, [{"product_id": product, "qty": 10, "unit_price": 3000}])
    assert "10세트 (3,000원)" in order["message"]  # 거래처에 주문 당시 단위를 알려 준다
    line = order["lines"][0]  # 원래 발주서의 수량과 단가
    path = f"/api/products/{product}/set-unit"  # 단위를 바꾸는 주소
    body = {"unit": "piece", "per_sale": 2, "shelf_qty": 100, "unshipped_qty": 0, "unit_price": 1500,
            "sales_qty": 10}  # 하루 5세트를 낱개 10개로 확인한다
    shop.post(path, {**body, "incoming": []}, status=409)  # 오는 중을 빠뜨리면 막는다
    assert shop.read(product)["stock"]["expected"] == 50  # 원래 단위는 그대로 남는다
    body["incoming"] = [{"id": line["id"], "quantity": 20}]  # 20낱개가 올 것을 확인한다
    first = shop.post(path, body, key="set-unit-first")  # 한 묶음으로 저장한다
    assert shop.post(path, body, key="set-unit-first") == first  # 다시 보내도 기록은 하나다
    seen = shop.read(product)  # 바뀐 상품을 읽는다
    assert (seen["stock"]["expected"], seen["incoming_qty"], seen["unit_price"]) == (100, 20, 1500)
    assert seen["box_size"] is None  # 다섯 낱개짜리 상자로 잘못 계산하지 않는다
    kept = shop.get(f"/api/orders/{order['id']}")  # 발주서 원본
    assert kept["message"] == order["message"]  # 단위를 바꿔도 보낸 글은 같아야 한다
    saved = kept["lines"][0]  # 한 줄의 원래 수량과 단가
    assert (saved["qty"], saved["unit_price"], saved["remaining_qty"]) == (10, 3000, 20)
    assert len(shop.rows(StockEvent)) == 2  # 예전 기록과 새 기록을 함께 둔다
    shop.arrive(order, 8, status=409)  # 예전 단위 화면의 도착 저장을 막는다
    shop.arrive(kept, 8)  # 새 단위로 여덟 개를 받는다
    seen = shop.read(product)  # 새 단위로 다시 읽는다
    assert (seen["stock"]["expected"], seen["incoming_qty"]) == (108, 12)
    # 옛 단위로 적은 주문의 수량은 고칠 수 없고, 도착일만 고치는 것은 된다
    now = shop.get(f"/api/orders/{order['id']}")["lines"][0]  # 받은 뒤의 주문 줄
    shop.patch(f"/api/order-lines/{now['id']}", {"version": now["version"], "qty": 12}, status=409)
    shop.patch(f"/api/order-lines/{now['id']}", {"version": now["version"], "due_on": day(3)})
    assert shop.read(product)["incoming_qty"] == 12  # 날짜만 바뀐다


def change_to_piece(shop, product, stock, sales_qty=None, status=200):
    """세트로 세던 상품을 낱개로 바꾼다."""
    body = {"unit": "piece", "per_sale": 2, "shelf_qty": stock, "unshipped_qty": 0, "unit_price": None,
            "sales_qty": sales_qty, "incoming": []}  # 다시 확인한 값
    return shop.post(f"/api/products/{product}/set-unit", body, status)


def test_old_count_is_kept_after_answer(shop, db):
    """전에 50을 센 상품은 단위만 답하면 그 50으로 계산한다. 답하기 전에는 제안하지 않는다."""
    product = shop.product("컵", stock=50, daily=10)  # 세트를 묻기 전에 센 상품
    shop.patch(f"/api/products/{product}", {"name": NAME})  # 이름에서 세트를 알아본다
    seen = shop.read(product)  # 답하기 전
    assert (seen["stock"], seen["daily_text"]) == (None, "자료 없음")  # 0개로 채우지 않는다
    assert seen["set_rule"]["counted"] == {"quantity": 50, "on": day(0)}  # 전에 센 수를 보여 준다
    assert product not in shop.items()  # 제안도 멈춘다
    path = f"/api/products/{product}/set-answer"  # 단위만 답하는 주소
    first = shop.post(path, {"unit": "piece"}, key="set-answer-first")  # 낱개였다고 답한다
    assert shop.post(path, {"unit": "piece"}, key="set-answer-first") == first  # 다시 보내도 한 번이다
    assert shop.read(product)["stock"]["expected"] == 50  # 다시 세지 않는다
    assert len(shop.rows(StockEvent)) == 1  # 재고 기록도 늘지 않는다
    assert shop.items()[product]["order_qty"] == 170  # 하루 10개의 제안이 돌아온다
    shop.post(path, {"unit": "set"}, status=409)  # 이미 답했으면 단위 바꾸기로 해야 한다


def test_answer_needs_a_count(shop):
    """센 적이 없는 상품은 단위만 답할 수 없다."""
    product = shop.product(NAME, stock=None)  # 재고를 적지 않았다
    shop.post(f"/api/products/{product}/set-answer", {"unit": "set"}, status=422)


def test_unit_change_checks_typed_sales(shop):
    """하루 5세트라고 직접 답한 상품은 새 단위의 판매량도 확인해야 한다."""
    product = shop.product(NAME, stock=50, daily=5, set_answer={"unit": "set"})  # 50세트, 하루 5세트
    change_to_piece(shop, product, 100, status=422)  # 판매량을 빠뜨리면 막는다
    assert shop.read(product)["daily_text"] == "하루 5세트"  # 하나도 바뀌지 않았다
    change_to_piece(shop, product, 100, sales_qty=10)  # 하루 낱개 10개로 확인한다
    seen = shop.read(product)  # 바뀐 상품
    assert (seen["daily_text"], seen["stock"]["expected"], seen["reorder_point"]) == ("하루 10개", 100, 80)


def test_returned_set_counts_every_piece(shop, files):
    """2개 세트 1건이 돌아오면 낱개로는 2개, 세트로는 1세트를 묻는다."""
    product = selling(shop)  # 하루 다섯 건
    files.put([order(901, -3, 1, NAME, status="반품완료"), order(902, -1, 1, "다른 컵")])
    count_set(shop, product, 50, "set")  # 세트로 센다
    assert asked(shop) == [("return", 1)]  # 1세트
    answer(shop, good_qty=1)  # 한 세트를 다시 판다
    change_to_piece(shop, product, 102, sales_qty=10)  # 낱개로 바꾼다
    assert asked(shop) == []  # 1세트라고 답한 것은 2개에 답한 것이다. 다시 묻지 않는다
    files.put([order(903, -2, 1, NAME, status="반품완료"), order(904, -1, 1, "다른 컵")])
    assert asked(shop) == [("return", 2)]  # 새로 돌아온 1건은 2개다


def test_history_keeps_each_unit(shop, set_day):
    """단위를 바꾸기 전의 내역은 그때의 단위로 남고, 바꾼 줄은 늘어난 것으로 보이지 않는다."""
    set_day(-2)  # 이틀 전에 세트로 센다
    product = shop.product(NAME, stock=50, daily=5, set_answer={"unit": "set"})
    set_day(0)  # 오늘 낱개로 바꾼다
    change_to_piece(shop, product, 80, sales_qty=10)
    rows = shop.read(product)["history"]  # 최근 것이 먼저다
    seen = [(row["kind"], row["stock_unit"], row["change"], row["stock_after"]) for row in rows]
    assert seen == [
        ("count", "piece", None, 80),  # 40세트에서 40개 늘었다고 하지 않는다
        ("sale_estimate", "set", -5, 40),  # 오늘 아침까지는 세트로 센다
        ("sale_estimate", "set", -5, 45),
        ("count", "set", None, 50),
    ]


def test_recount_question_ignores_old_unit(shop, set_day):
    """50세트와 낱개 100개를 견주어 판매량을 잘못 묻지 않는다."""
    set_day(-20)  # 20일 전에 세트로 센다
    product = shop.product(NAME, stock=50, daily=1, set_answer={"unit": "set"})
    set_day(0)  # 오늘 낱개로 바꾼다
    change_to_piece(shop, product, 60, sales_qty=2)
    assert shop.get(f"/api/products/{product}/question")["question"] is None


def test_arrivals_around_unit_change_add_up(shop):
    """단위를 바꾸기 전에 온 3세트와 바꾼 뒤에 온 10개는 13개가 아니라 16개다."""
    product = shop.product(NAME, stock=50, daily=5, set_answer={"unit": "set"})
    sent = shop.direct(shop.supplier(), [{"product_id": product, "qty": 10, "unit_price": 3000}])
    left = shop.arrive(sent, 3)["order"]["lines"][0]  # 3세트가 먼저 왔다
    assert (left["received_qty"], left["remaining_qty"]) == (3, 7)  # 아직 세트로 센다
    body = {"unit": "piece", "per_sale": 2, "shelf_qty": 106, "unshipped_qty": 0, "unit_price": None,
            "sales_qty": 10, "incoming": [{"id": left["id"], "quantity": 14}]}  # 남은 7세트는 14개다
    shop.post(f"/api/products/{product}/set-unit", body)
    got = shop.arrive(shop.get(f"/api/orders/{sent['id']}"), 10)["order"]["lines"][0]  # 낱개로 10개가 왔다
    assert (got["received_qty"], got["remaining_qty"]) == (16, 4)  # 6 + 10, 14 - 10
    assert shop.read(product)["stock"]["expected"] == 116  # 새로 센 106개에 10개


def test_unanswered_set_does_not_break_todo(shop):
    """전에 센 상품이 단위를 기다려도 판매 확인 화면은 열린다."""
    product = shop.product("컵", stock=50, daily=10)  # 세트를 묻기 전에 셌다
    shop.patch(f"/api/products/{product}", {"name": NAME})  # 이제 단위를 물어야 한다
    assert shop.get("/api/sales/todo")["returns"] == []  # 이 상품은 답한 뒤에 묻는다


def test_direct_order_checks_seen_unit(shop):
    """10세트를 적는 동안 낱개로 바뀌었으면 10개로 저장하지 않는다."""
    product = shop.product(NAME, stock=50, daily=5, set_answer={"unit": "set"})
    change_to_piece(shop, product, 100, sales_qty=10)  # 다른 기기에서 바꿨다
    line = {"product_id": product, "qty": 10, "unit_price": 3000}
    supplier = shop.supplier()
    refused = shop.direct(supplier, [{**line, "seen_unit": "set"}], status=409)
    assert refused["code"] == "SET_UNIT_CHANGED"  # 다시 열어 확인하게 한다
    shop.direct(supplier, [{**line, "seen_unit": "piece"}])  # 본 단위가 같으면 저장한다
    assert shop.read(product)["incoming_qty"] == 10


def test_late_written_arrival_uses_that_days_unit(shop, set_day):
    """낱개로 바꾼 뒤에 지난날 도착 4개를 적으면, 세트로 세던 날의 내역에는 2세트다."""
    product = shop.product(NAME, stock=10, daily=0, set_answer={"unit": "set"})
    sent = shop.direct(shop.supplier(), [{"product_id": product, "qty": 5, "unit_price": 3000}])
    set_day(2)  # 이틀 뒤
    line = sent["lines"][0]  # 오는 중인 5세트
    body = {"unit": "piece", "per_sale": 2, "shelf_qty": 24, "unshipped_qty": 0, "unit_price": None,
            "sales_qty": 0, "incoming": [{"id": line["id"], "quantity": 10}]}
    shop.post(f"/api/products/{product}/set-unit", body)
    shop.arrive(shop.get(f"/api/orders/{sent['id']}"), 4, arrived_on=day(1), in_count=True)
    rows = [row for row in shop.read(product)["history"] if row["kind"] == "receipt"]
    assert [(row["stock_unit"], row["change"], row["stock_after"]) for row in rows] == [("set", 2, 12)]
    assert shop.read(product)["stock"]["expected"] == 24  # 새로 센 24개에 이미 들어 있다


def test_old_arrival_cannot_be_undone(shop):
    """단위를 바꾸기 전의 도착은 되돌리지 못한다. 10세트를 낱개 재고에서 뺄 수 없다."""
    product = shop.product(NAME, stock=50, daily=5, set_answer={"unit": "set"})
    sent = shop.direct(shop.supplier(), [{"product_id": product, "qty": 10, "unit_price": 3000}])
    batch = shop.arrive(sent, 10)["batch_id"]  # 10세트가 왔다
    change_to_piece(shop, product, 120, sales_qty=10)  # 낱개로 바꾼다
    seen = shop.get(f"/api/orders/{sent['id']}")["last_receipt"]  # 그때의 도착을 다시 본다
    assert (seen["lines"][0]["stock_unit"], seen["can_undo"]) == ("set", False)  # 10세트로 보이고 버튼은 없다
    assert shop.undo_receipt(batch, status=409)["code"] == "SET_UNIT_MOVED"
    assert shop.read(product)["stock"]["expected"] == 120  # 새로 센 재고가 그대로다
