"""쉬는 날 저장, 이력, 알림, 주문 날짜 보존."""

from datetime import date  # 시험 날짜


def test_closure_history_and_replay(shop, set_day):
    """적기·고치기·지우기·되돌리기는 새 이력으로 남긴다."""
    set_day(date(2027, 1, 24))  # 알림 하루 전
    supplier = shop.supplier(lead_days=5, count_weekends=False, delivers_weekend=False)
    path = f"/api/suppliers/{supplier}/closures"  # 이 거래처의 쉬는 날
    body = {"start_on": "2027-02-05", "end_on": "2027-02-10"}
    preview = shop.get(f"{path}?start_on={body['start_on']}&end_on={body['end_on']}")["preview"]  # 저장 전에 마감일을 볼 수 있다
    saved = shop.post(path, body, key="closure-create")  # 첫 저장
    assert shop.post(path, body, key="closure-create") == saved  # 같은 요청은 한 번만
    first = saved["closures"][0]
    assert first["last_order_on"] == "2027-01-28"
    assert preview["last_order_on"] == first["last_order_on"]  # 미리 볼 때와 저장 결과가 같다
    assert first["notify_on"] == "2027-01-25"
    assert first["alerting"] is False
    edited = shop.patch(f"{path}/{first['id']}", {**body, "end_on": "2027-02-11"})
    second = edited["closures"][0]
    assert second["id"] != first["id"]  # 옛 줄을 덮어쓰지 않는다
    shop.patch(f"{path}/{first['id']}", body, status=409)  # 오래된 화면은 덮어쓰지 않는다
    deleted = shop.patch(f"{path}/{second['id']}", {**body, "deleted": True})
    assert deleted["closures"] == []
    tombstone = deleted["deleted"][0]
    restored = shop.patch(f"{path}/{tombstone['id']}", {**body, "deleted": False})
    assert len(restored["closures"]) == 1
    assert restored["history_count"] == 4  # 삭제도 되돌리기도 남긴다
    set_day(date(2027, 1, 25))  # 사흘 전부터 알린다
    assert shop.get(path)["closures"][0]["alerting"] is True


def test_saved_closure_changes_arrival_and_preserves_order(open_shop, set_day):  # 주문 날짜에 로그인한다
    """이미 주문한 날짜는 그대로 두고 늦어질 수 있다고 알려 준다."""
    set_day(date(2027, 1, 29))  # 쉬는 날을 모르고 주문한 날
    shop = open_shop(1)  # 시험 날짜에 맞는 쿠키를 받는다
    supplier = shop.supplier(lead_days=5, count_weekends=False, delivers_weekend=False)
    product = shop.product(stock=100, daily=10, supplier=supplier)
    order = shop.direct(supplier, [{"product_id": product, "qty": 20}], ordered_on="2027-01-29")
    before = shop.get(f"/api/orders/{order['id']}")  # 원래 예상일은 2월 5일
    saved = shop.post(f"/api/suppliers/{supplier}/closures", {"start_on": "2027-02-05", "end_on": "2027-02-10"})
    assert saved["delayed"][0]["order_id"] == order["id"]
    assert saved["delayed"][0]["due_on"] == "2027-02-05"
    after = shop.get(f"/api/orders/{order['id']}")
    assert after["lines"][0]["due_on"] == before["lines"][0]["due_on"]
    supplier_view = next(row for row in shop.get("/api/suppliers")["suppliers"] if row["id"] == supplier)
    assert supplier_view["arrival_on"] == "2027-02-11"
    preview = shop.get(f"/api/arrival?lead_days=5&supplier_id={supplier}")  # 거래처 설정을 고르는 중에도 쉬는 날을 뺀다
    assert preview["arrival_on"] == supplier_view["arrival_on"]  # 저장했을 때와 같은 날에 온다


def test_advance_products_and_early_notice(shop, set_day):
    """아직 알릴 때가 아니어도 저장 결과에는 미리 주문할 상품을 보인다."""
    set_day(date(2027, 1, 23))  # 전날 마감에 재고 160개를 센다
    supplier = shop.supplier(lead_days=5, count_weekends=False, delivers_weekend=False)
    product = shop.product(stock=160, daily=10, supplier=supplier)
    set_day(date(2027, 1, 24))  # 10개를 팔아 남은 150개는 2월 8일까지 간다
    saved = shop.post(f"/api/suppliers/{supplier}/closures", {"start_on": "2027-02-05", "end_on": "2027-02-10"})
    assert saved["advance"][0]["product_id"] == product
    assert saved["advance"][0]["stockout_on"] == "2027-02-08"
    assert not shop.today()["closure_notices"]  # 하루 전에는 오늘 알림을 내지 않는다
    set_day(date(2027, 1, 25))
    assert shop.today()["closure_notices"][0]["supplier_id"] == supplier
    assert product in shop.items()  # 실제 주문 제안까지 이어진다


def test_invalid_range(shop):
    """끝이 시작보다 빠르면 저장하지 않는다."""
    supplier = shop.supplier()
    shop.post(f"/api/suppliers/{supplier}/closures", {"start_on": "2027-02-10", "end_on": "2027-02-05"}, status=422)
