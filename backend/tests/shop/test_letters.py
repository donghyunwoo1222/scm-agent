"""보낼 글 이력과 금액 없는 발주서의 정답 시험."""

from app.models import Receipt  # 저장한 도착 글
from tests.shop.conftest import day  # 고정한 시험 날짜


def test_receipt_letters_survive_later_arrival(shop):  # 나머지가 와도 앞 글은 다시 연다
    shop.patch("/api/workspace", {"name": "시험 가게"})  # 로그인한 가게 이름
    supplier = shop.supplier()  # 거래처 준비
    product = shop.product(supplier=supplier, option_name="검정")  # 옵션 있는 상품
    order = shop.direct(supplier, [{"product_id": product, "qty": 40}], ordered_on=day(-2))  # 받은 날보다 먼저 주문했다
    body = shop.arrival(order, (25, 2), arrived_on=day(-1))  # 실제 받은 날로 적는다
    first = shop.post(f"/api/orders/{order['id']}/receive", body, key="receipt-letter-once")  # 첫 도착
    again = shop.post(f"/api/orders/{order['id']}/receive", body, key="receipt-letter-once")  # 같은 요청 재전송
    assert first == again  # 글과 재고를 한 번만 만든다
    expected = (  # N16의 40개 주문, 25개 도착, 불량 2개
        "[도착 확인] 시험 가게\n12월 27일에 받은 물건이에요\n\n"
        "덜 온 상품이에요\n텀블러 검정 15개\n\n"
        "불량이 있어요\n텀블러 검정 2개\n\n확인 부탁드려요"
    )
    assert first["message"] == expected  # 오늘 대신 받은 날을 쓴다
    saved = [{"batch_id": first["batch_id"], "arrived_on": day(-1), "message": expected}]  # 보관한 글
    assert first["order"]["receipt_letters"] == saved  # 바로 다시 열 수 있다
    last = shop.arrive(first["order"], 15)  # 나머지는 정상 도착
    shop.patch("/api/workspace", {"name": "바뀐 가게"})  # 가게 이름이 바뀌어도
    assert shop.get(f"/api/orders/{order['id']}")["receipt_letters"] == saved  # 원문을 보존한다
    shop.undo_receipt(last["batch_id"])  # 나중 도착을 되돌린다
    shop.undo_receipt(first["batch_id"])  # 앞 도착도 되돌린다
    assert shop.get(f"/api/orders/{order['id']}")["receipt_letters"] == []  # 되돌린 글은 보내지 않는다
    assert len(shop.rows(Receipt)) == 2  # 저장한 이력은 지우지 않는다


def test_print_order_only_contains_allowed_fields(shop):  # 돈과 거래처 정보는 내려주지 않는다
    shop.patch("/api/workspace", {"name": "시험 가게"})  # 가게 이름
    supplier = shop.supplier()  # 거래처
    product = shop.product(supplier=supplier, option_name="검정", price=3000)  # 가격도 있는 상품
    order = shop.approve(supplier, product, qty=170)  # 승인한 발주서
    want = {"shop_name": "시험 가게", "date": day(0), "lines": [  # 허용한 칸만 비교한다
        {"name": "텀블러", "option": "검정", "qty": 170},
    ]}
    assert shop.get(f"/api/orders/{order['id']}/print") == want  # 승인 직후 인쇄
    sent = shop.ordered(order)  # 주문 뒤에도 같은 발주서
    assert shop.get(f"/api/orders/{order['id']}/print") == want  # 다시 인쇄
    shop.cancel(sent)  # 취소한 발주서는 만들지 않는다
    shop.get(f"/api/orders/{order['id']}/print", status=409)  # 서버가 막는다


def test_print_order_requires_approval(shop):  # 직접 입력은 승인을 거치지 않았다
    supplier = shop.supplier()  # 거래처
    product = shop.product(supplier=supplier)  # 상품
    order = shop.direct(supplier, [{"product_id": product, "qty": 40}])  # 미승인 주문
    shop.get(f"/api/orders/{order['id']}/print", status=409)  # 주소로 열어도 거절한다


def test_return_letter_without_known_date(shop):  # 반품만 있어도 저장하고 날짜를 지어내지 않는다
    supplier = shop.supplier()  # 거래처
    product = shop.product(supplier=supplier)  # 상품
    order = shop.direct(supplier, [{"product_id": product, "qty": 40}])  # 주문
    got = shop.arrive(order, 40, arrived_on=None, extras=[  # 주문한 것은 다 받고 다른 것은 돌려보낸다
        {"product_id": None, "name": "행주", "qty": 3, "keep": False},
    ])
    expected = (  # 모르는 가게와 날짜를 0이나 오늘로 채우지 않는다
        "[도착 확인]\n\n"
        "주문하지 않은 상품이라 돌려보낼게요\n행주 3개\n\n확인 부탁드려요"
    )
    assert got["message"] == expected  # 반품 글 원문
    assert shop.get(f"/api/orders/{order['id']}")["receipt_letters"] == [  # 정상 수량이어도 글은 남는다
        {"batch_id": got["batch_id"], "arrived_on": None, "message": expected},
    ]


def test_print_omits_cancelled_line_and_missing_values_stay_unknown(shop):  # 빠진 상품을 PDF에 넣지 않는다
    supplier = shop.supplier()  # 거래처
    first = shop.product(supplier=supplier)  # 옵션과 가격이 없는 상품
    second = shop.product(supplier=supplier, name="행주")  # 뺄 상품
    order = shop.approve(supplier, first, second, qty=170)  # 승인
    line = order["lines"][1]  # 두 번째 줄
    shop.post(f"/api/order-lines/{line['id']}/cancel", {"version": line["version"]})  # 한 줄 취소
    assert shop.get(f"/api/orders/{order['id']}/print") == {  # 돈과 취소한 줄은 없다
        "shop_name": None, "date": day(0), "lines": [{"name": "텀블러", "option": None, "qty": 170}],
    }
