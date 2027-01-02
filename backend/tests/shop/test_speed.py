"""N35·N36을 파일부터 응답과 실제 제안까지 확인한다."""

from uuid import uuid4  # 요청을 구분한다

import pytest  # 정답 예시를 함께 돌린다

from tests.shop.test_sales import Files, month  # 기존 파일 시험 도구를 쓴다


def prepare(shop, recent=20, stock=130):  # 공통 조건의 판매 파일과 재고다
    product = shop.product(stock=stock, supplier=shop.supplier())  # 5일, 14일치, 3일 여유다
    file = Files(shop).put(  # 오늘 센 재고라 과거 판매를 다시 빼지 않는다
        month(-30, *([10] * 23 + [recent] * 7)), links={"텀블러": product}
    )
    return product, file  # 겹치는 파일을 바꿀 때 되돌릴 번호다


@pytest.mark.parametrize("recent,stock,old_qty,point,qty", [(20, 130, 0, 160, 310), (4, 50, 140, 32, 0)])
def test_n35_n36(shop, recent, stock, old_qty, point, qty):  # 기획서 숫자를 고정한다
    product, _ = prepare(shop, recent, stock)  # 정답 판매 자료다
    assert shop.items().get(product, {}).get("order_qty", 0) == old_qty  # 답하기 전 원래 제안이다
    question = shop.today()["speeds"][0]  # 답하기 전에는 원래 계산을 쓴다
    assert question["original"]["order_qty"] == old_qty
    assert question["adjusted"]["reorder_point"] == point
    assert question["adjusted"]["order_qty"] == qty
    assert shop.today()["speeds"][0]["id"] == question["id"]  # 다시 열어도 같은 질문이다
    path = f"/api/products/{product}/speed"
    body = {"proposal_id": question["id"], "yes": True}
    key = str(uuid4())  # 같은 요청 번호를 두 번 보낸다
    first = shop.post(path, body, key=key)
    assert shop.post(path, body, key=key) == first  # 한 번만 반영한다
    seen = shop.read(product)  # 실제 계산도 바뀐다
    assert seen["reorder_point"] == point
    items = shop.items()  # 오늘 제안의 수량을 확인한다
    assert (items[product]["order_qty"] if product in items else 0) == qty
    applied = shop.today()["speeds"][0]  # 적용 후에도 원래 값을 함께 보여 준다
    assert applied["answer"] == "yes"
    assert applied["original"]["order_qty"] == old_qty


def test_reorder_point_is_whole(shop):  # N150: 98.67개는 셀 수 없어 상품 화면처럼 올린다
    product, _ = prepare(shop)  # 하루 평균이 12.33개다
    point = shop.today()["speeds"][0]["original"]["reorder_point"]
    assert (point, shop.read(product)["reorder_point"]) == (99, 99)


def test_no_waits_fourteen_days(shop, set_day):  # 같은 방향만 14일 쉬고 원래 계산을 지킨다
    product, file = prepare(shop)  # 빨라진 상품이다
    question = shop.today()["speeds"][0]
    shop.post(f"/api/products/{product}/speed", {"proposal_id": question["id"], "yes": False})
    assert shop.today()["speeds"] == []
    set_day(13)  # 13일째에도 새 자료에서 같은 방향이 보인다
    files = Files(shop)  # 겹치는 주문을 더해서 세지 않는다
    files.undo(file)
    files.put(month(-17, *([10] * 23 + [20] * 7), mark="later"), links={"텀블러": product})
    assert shop.today()["speeds"] == []  # 아직 14일이 지나지 않았다
    set_day(14)  # 같은 파일이 아직 새것이다
    assert shop.today()["speeds"][0]["direction"] == "up"


def test_no_does_not_hide_other_direction(shop):  # 반대 방향은 바로 물을 수 있다
    product, file = prepare(shop)  # 먼저 빨라진다
    question = shop.today()["speeds"][0]  # 첫 질문을 찾는다
    shop.post(f"/api/products/{product}/speed", {"proposal_id": question["id"], "yes": False})
    files = Files(shop)  # 정정한 파일로 느려진 경우를 만든다
    files.undo(file)
    files.put(month(-30, *([10] * 23 + [4] * 7), mark="fixed"), links={"텀블러": product})
    assert shop.today()["speeds"][0]["direction"] == "down"


def test_stale_question_cannot_apply(shop, set_day):  # 자료가 8일 묵으면 질문과 적용을 막는다
    product, _ = prepare(shop)  # 질문을 먼저 만든다
    question = shop.today()["speeds"][0]
    set_day(7)  # 마지막 자료는 어제였으므로 이제 8일째다
    assert shop.today()["speeds"] == []
    shop.post(f"/api/products/{product}/speed", {"proposal_id": question["id"], "yes": True}, 409)


def test_stopped_product_hides_accepted_speed(shop):  # 더는 안 파는 상품은 오늘에서 뺀다
    product, _ = prepare(shop)  # N35의 속도를 받아들인다
    question = shop.today()["speeds"][0]
    shop.post(f"/api/products/{product}/speed", {"proposal_id": question["id"], "yes": True})
    shop.post(f"/api/products/{product}/stop")  # 상품을 그만 판다고 적는다
    assert shop.today()["speeds"] == []  # 적용 내역도 오늘 화면에는 나오지 않는다
