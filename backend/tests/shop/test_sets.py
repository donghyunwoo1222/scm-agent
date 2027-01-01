"""7-7절의 세트 판매와 재고 단위 시험."""

import pytest  # 여러 경우를 같은 규칙으로 확인한다

from app.models import StockEvent  # 센 기록을 확인한다
from tests.shop.conftest import day  # 고정 날짜
from tests.shop.test_sales import Files, month, result  # 판매 파일과 계산 결과
from tests.shop.test_stock_file import look, put  # 재고 파일 화면

NAME = "컵 2개 세트"  # 만든 상품 이름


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
    body = {"unit": "piece", "per_sale": 2, "shelf_qty": 100, "unshipped_qty": 0, "unit_price": 1500}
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
