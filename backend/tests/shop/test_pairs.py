"""두 쇼핑몰의 같은 상품: 짝 권하기, 쇼핑몰 상품 이름을 다른 상품으로 옮기기."""

import pytest  # 테스트 도구

from app.models import MallItem, Product, SalesLine  # 표
from tests.shop import test_sales  # 판매 파일 화면
from tests.shop.conftest import Shop  # 가게 화면
from tests.shop.test_sales import bases, month, order, stock  # 주문 줄, 결과
from tests.shop.test_sales_todo import answer, asked  # 반품에 답하기

files, counted = test_sales.files, test_sales.counted  # 같은 준비 작업을 쓴다
BOTH = ["smartstore", "coupang"]  # 두 곳에서 판다


def alike(files, rows, channel="coupang") -> dict:
    """처음 보는 상품마다 같은 것 같은 우리 상품."""
    items = files.check(rows, channel)["items"]
    return {(i["name"], i["option_name"]): i["like_id"] for i in items}


def result(shop: Shop, product: int) -> tuple:
    """(하루 판매량, 예상 재고, 제안 수량). 안 센 상품은 재고도 제안도 없다."""
    seen = shop.read(product)
    if seen["stock"] is None:
        assert product not in shop.items()
        return seen["daily_text"], None, None
    return test_sales.result(shop, product)


UNKNOWN = "하루 10개", None, None  # 재고를 모르면 제안도 없다


def named(shop: Shop, product: int) -> list[tuple]:
    """상품 화면에 보이는 (쇼핑몰, 쇼핑몰의 상품 이름)."""
    return [(i["channel"], i["name"]) for i in shop.read(product)["mall_items"]]


def move(shop: Shop, start: int, to: int | None, status=200, name=None, sure=False, **counts):
    """start에 이어진 쿠팡 이름을 to로 옮긴다. counts는 p번호=센 재고다."""
    items = [i for i in shop.read(start)["mall_items"] if i["channel"] == "coupang"]
    item = next(i for i in items if name in (None, i["name"]))
    rows = [
        {
            "product_id": int(k[1:]),
            "shelf_qty": n,
            "unshipped_qty": 0,
            "confirm_unusual": sure,
        }
        for k, n in counts.items()
    ]
    body = {"from_id": start, "to_id": to, "counts": rows}
    return shop.post(f"/api/sales/items/{item['id']}/move", body, status)


@pytest.fixture
def apart(shop, files, counted) -> tuple[int, int]:
    """스마트스토어 "스텐 텀블러"(재고 50)와, 쿠팡 파일로 따로 생긴 "보온 텀블러"."""
    one = counted(0, 50, name="스텐 텀블러")
    files.put(month(name="스텐 텀블러"), sells=BOTH)
    files.put(month(name="보온 텀블러"), "coupang")
    two = next(p["id"] for p in shop.get("/api/products")["products"] if p["id"] != one)
    return one, two


# ----- 짝 권하기 -----


def test_n123_pair_is_offered(shop, files, counted):
    """N123: 이름이 비슷하면 권하기만 하고, 답하기 전에는 합치지 않는다."""
    one = counted(0, 50, name="스텐 텀블러")
    files.put(month(name="스텐 텀블러"), sells=BOTH)
    rows = month(name="보온 텀블러")
    assert alike(files, rows) == {("보온 텀블러", ""): one}
    done = files.put(rows, "coupang")  # 답하지 않았다
    assert (done["new_products"], result(shop, one)) == (1, ("하루 10개", 50, 170))
    files.undo(done)
    files.put(rows, "coupang", links={"보온 텀블러": one})
    assert result(shop, one) == ("하루 20개", 50, 340)
    assert alike(files, [*rows, order("z", -1, name="보온 텀블러")]) == {}  # 다시 안 묻는다


def test_n124_numbers_and_options_must_match(shop, files):
    """N124: 숫자나 옵션이 다르면 아무리 비슷해도 권하지 않는다."""
    big = shop.product("스텐 텀블러 500ml")
    black = shop.product("머그컵", option_name="검정")
    rows = [
        order(1, -1, name="보온 텀블러 350ml"),
        order(2, -1, name="도자기 머그컵", option="흰색"),
    ]
    assert set(alike(files, rows).values()) == {None}
    tape = shop.product("포장 테이프 20m 30개")
    rows = [order(1, -1, name="포장 테이프 30m 20개")]  # 길이와 개수가 뒤바뀌었다
    assert set(alike(files, rows).values()) == {None}
    rows = [order(1, -1, name="투명 포장 테이프 20m 30개")]
    assert set(alike(files, rows).values()) == {tape}
    rows = [
        order(1, -1, name="보온 텀블러 500ml"),
        order(2, -1, name="도자기 머그컵", option="색상: 검정"),
    ]
    assert list(alike(files, rows).values()) == [black, big]


def test_n125_one_to_one(shop, files):
    """N125: 하나에 하나씩, 서로 가장 비슷할 때만 권한다. 똑같이 비슷하면 권하지 않는다."""
    one = shop.product("스텐 텀블러")
    rows = [order(1, -1, name="보온 텀블러"), order(2, -1, name="스텐 텀블러 신형")]
    assert alike(files, rows) == {("보온 텀블러", ""): None, ("스텐 텀블러 신형", ""): one}
    rows = [order(1, -1, name="가죽 텀블러"), order(2, -1, name="보온 텀블러")]
    assert set(alike(files, rows).values()) == {None}
    # 광고 문구만 다른 두 줄은 같은 상품이라 함께 권한다
    rows = [order(1, -1, name="보온 텀블러"), order(2, -1, name="[무료배송] 보온 텀블러")]
    assert set(alike(files, rows).values()) == {one}


def test_not_offered_twice(shop, files):
    """이 쇼핑몰에 이미 이었거나, 이 파일에서 이름이 같은 상품이 있거나, 안 파는 상품은 권하지 않는다."""
    one = shop.product("스텐 텀블러")
    new = order(9, -1, name="보온 텀블러")
    same = order(1, -1, name="스텐 텀블러")
    assert alike(files, [same, new])["보온 텀블러", ""] is None
    done = files.put([same], "coupang")
    assert alike(files, [new]) == {("보온 텀블러", ""): None}
    files.undo(done)
    assert alike(files, [new]) == {("보온 텀블러", ""): one}
    shop.post(f"/api/products/{one}/stop")
    assert alike(files, [new]) == {("보온 텀블러", ""): None}


def test_n57_total_after_the_file(shop, files, counted):
    """N57: 쿠팡 파일 없이 두 곳을 더한 하루 20개를 적으면 340개를 제안한다."""
    product = counted(0, 50)
    files.put(month(), sells=BOTH)
    assert result(shop, product) == ("하루 10개", 50, 170)
    shop.patch(f"/api/products/{product}", {"sales_qty": 20, "sales_days": 1})
    assert result(shop, product) == ("하루 20개", 50, 340)
    assert bases(shop, product) == {"smartstore": "measured", "coupang": "answered"}


# ----- 옮기기 -----


def test_n126_merge_uncounted(shop, files, apart):
    """N126: 파일로만 생긴 상품을 합치면 판매를 더하고 빈 상품은 지운다. 파일을 다시 올려도 한 번만 센다."""
    one, two = apart
    assert named(shop, two) == [("coupang", "보온 텀블러")]
    assert move(shop, two, one)["product_id"] == one  # 센 재고가 한쪽뿐이라 다시 안 묻는다
    assert result(shop, one) == ("하루 20개", 50, 340)
    assert [p.id for p in shop.rows(Product)] == [one]
    assert sorted(named(shop, one)) == [("coupang", "보온 텀블러"), ("smartstore", "스텐 텀블러")]
    seen = files.check(month(name="보온 텀블러"), "coupang")
    assert (seen["changed"], seen["items"]) == (False, [])


def test_n127_merge_both_counted(shop, files, apart):
    """N127: 양쪽을 셌으면 더하지 않고 다시 세게 한다. 답하기 전에는 아무것도 안 바뀐다."""
    one, two = apart
    shop.count(two, 50)
    error = move(shop, two, one, 409)
    assert (error["code"], [d["product_id"] for d in error["details"]]) == ("COUNT_NEEDED", [one])
    assert (result(shop, one), named(shop, two)[0][0]) == (("하루 10개", 50, 170), "coupang")
    move(shop, two, one, **{f"p{one}": 60})
    assert (shop.read(one)["daily_text"], stock(shop, one)) == ("하루 20개", 60)
    assert shop.read(two)["status"] == "stopped"  # 센 기록이 있어 지우지 않는다
    assert set(shop.items()) == {one}


def test_unusual_count_changes_nothing(shop, apart):
    """잘못 적은 것 같은 재고는 한 번 묻고, 그동안은 옮기지 않는다."""
    one, two = apart
    shop.count(two, 50)
    assert move(shop, two, one, 409, **{f"p{one}": 5000})["code"] == "UNUSUAL_STOCK"
    assert named(shop, two)[0][0] == "coupang"
    move(shop, two, one, sure=True, **{f"p{one}": 5000})
    assert stock(shop, one) == 5000


def test_n128_take_back(shop, files, apart):
    """N128: 다시 떼면 두 상품 모두 안 센 상품이 되고, 하루 판매량이 합치기 전으로 돌아간다."""
    one, two = apart
    shop.count(two, 50)
    move(shop, two, one, **{f"p{one}": 100})
    assert move(shop, one, None)["product_id"] == two  # "새 상품이에요"
    assert (shop.read(two)["status"], shop.read(one)["status"]) == ("active", "active")
    assert (result(shop, one), result(shop, two)) == (UNKNOWN, UNKNOWN)
    shop.count(one, 45)
    shop.count(two, 55)
    assert (stock(shop, one), stock(shop, two)) == (45, 55)


def test_wrong_pair_becomes_a_new_product(shop, files, counted):
    """잘못 이은 이름을 떼면 새 상품이 되고, 적어 둔 상품은 계속 판다."""
    one = shop.product("스텐 텀블러", stock=None, daily=10)
    files.put(month(name="접시"), "coupang", links={"접시": one})
    new = move(shop, one, None)["product_id"]
    assert (shop.read(new)["name"], shop.read(new)["daily_text"]) == ("접시", "하루 10개")
    assert (shop.read(one)["status"], shop.read(one)["places"]) == ("active", [])


def test_own_name_cannot_leave_as_new(shop, files):
    """이름이 같은 상품에서는 새 상품으로 뗄 수 없다."""
    one = shop.product("접시")
    files.put(month(name="접시"), "coupang")
    assert move(shop, one, None, 409)["code"] == "SAME_NAME"


def test_n129_order_must_be_finished_first(shop, files, apart):
    """N129: 사라질 상품에 안 보낸 글이나 오는 물건이 있으면 먼저 끝내라고 한다."""
    one, two = apart
    supplier = shop.supplier()
    shop.patch(f"/api/products/{two}", {"supplier_id": supplier})
    shop.count(two, 50)
    sent = shop.approve(supplier, two)
    error = move(shop, two, one, 409, **{f"p{one}": 60})
    assert (error["code"], error["details"]) == (
        "ORDER_LEFT",
        [{"product_id": two, "order_id": sent["id"], "approved": True}],
    )
    sent = shop.ordered(sent)
    error = move(shop, two, one, 409, **{f"p{one}": 60})
    assert error["details"][0]["approved"] is False
    shop.arrive(sent)
    move(shop, two, one, **{f"p{one}": 230})
    assert stock(shop, one) == 230


def test_n130_returns_are_not_asked_again(shop, files, counted):
    """N130: 이미 답한 반품은 옮긴 뒤 다시 묻지 않고, 새로 센 재고에 또 더하지 않는다."""
    one, two = (
        counted(-1, qty, daily=0, name=name)
        for qty, name in ((50, "스텐 텀블러"), (47, "보온 텀블러"))
    )
    rows = [order(1, -5, 3, "보온 텀블러", "반품완료"), order(2, -4, 1, "보온 텀블러")]
    files.put(rows, "coupang")
    answer(shop, good_qty=2)
    assert stock(shop, two) == 49
    move(shop, two, one, sure=True, **{f"p{one}": 90})
    assert (stock(shop, one), asked(shop)) == (90, [])
    more = order(3, -3, 1, "보온 텀블러", "반품완료")
    files.put([*rows, more], "coupang")
    assert (stock(shop, one), asked(shop)) == (90, [("return", 1)])  # 새 반품만 묻는다


def test_n131_put_again_after_merge(shop, files, apart):
    """N131: 합친 뒤 쿠팡 파일을 되돌리고 다시 올리면, 멈춘 상품에 몰래 잇지 않고 묻는다."""
    one, two = apart
    shop.count(two, 50)
    move(shop, two, one, **{f"p{one}": 50})
    files.undo({"file_id": 2})
    assert result(shop, one)[0] == "하루 10개"
    assert alike(files, month(name="보온 텀블러")) == {("보온 텀블러", ""): one}
    files.put(month(name="보온 텀블러"), "coupang", links={"보온 텀블러": one})
    assert result(shop, one) == ("하루 20개", 50, 340)


def test_renamed_names_move_together(shop, files, apart):
    """이름이 바뀐 쿠팡 상품은 옛 이름과 새 이름을 함께 옮기고, 같은 주문을 두 번 세지 않는다."""
    one, two = apart
    files.put([order(1, -1, name="새 이름")], "coupang", links={"새 이름": two})
    move(shop, two, one)
    assert {row.product_id for row in shop.rows(MallItem)} == {one}
    assert files.check([order(1, -1, name="새 이름")], "coupang")["counts"]["same"] == 1
    assert named(shop, one) == [("smartstore", "스텐 텀블러"), ("coupang", "새 이름")]


def test_moved_on_another_device(shop, apart):
    """다른 기기에서 먼저 옮겼으면 다시 보라고 한다. 자기 자신으로는 못 옮긴다."""
    one, two = apart
    item = shop.read(two)["mall_items"][0]["id"]
    assert move(shop, two, two, 422)["code"] == "VALIDATION_ERROR"
    move(shop, two, one)
    body = {"from_id": two, "to_id": one, "counts": []}
    assert shop.post(f"/api/sales/items/{item}/move", body, 409)["code"] == "CHANGED_ELSEWHERE"


def test_not_into_another_workspace(open_shop):
    """다른 사업장의 상품으로는 옮길 수 없다."""
    a, b = open_shop(1), open_shop(2)
    theirs = b.product("남의 컵")
    test_sales.Files(a).put(month(name="보온 텀블러"), "coupang")
    mine = a.get("/api/products")["products"][0]["id"]
    assert move(a, mine, theirs, 404)["code"] == "NOT_FOUND"
    assert named(a, mine) == [("coupang", "보온 텀블러")]


# ----- 다른 기능과 겹칠 때 -----


def lines(shop: Shop) -> int:
    """되돌리지 않은 파일의 주문을 한 번씩만 센 판매 수."""
    return sum({row.order_key: row.sold_qty for row in shop.rows(SalesLine)}.values())


@pytest.fixture
def two_names(shop, files) -> int:
    """쿠팡에서 이름이 다른 두 상품을 합친 상품. 주문 번호는 상품마다 붙지 않는다."""
    files.put([order("a", -9, 1, "접시")], "coupang")
    files.put([order("b", -8, 5, "수저")], "coupang")
    plate, spoon = (row.product_id for row in shop.rows(MallItem))
    move(shop, plate, spoon)
    return spoon


def test_n132_renamed_after_merge(shop, files, two_names):
    """N132: 합친 상품의 이름이 바뀌면 바뀌기 전 이름의 주문에 이어, 같은 주문을 두 번 세지 않는다."""
    rows = [order("b", -8, 5, "수저 신형"), order("c", -2, 1, "수저 신형")]
    done = files.put(rows, "coupang", links={"수저 신형": two_names})
    assert (done["counts"]["same"], done["counts"]["new"], lines(shop)) == (1, 1, 7)
    assert [row.same_as_id for row in shop.rows(MallItem)] == [None, None, 2]


def test_first_name_renamed_after_merge(shop, files, two_names):
    """먼저 넣은 이름이 바뀌어도 그 이름의 주문에 잇는다."""
    rows = [
        order("a", -9, 1, "접시 신형"),
        order("b", -8, 5, "수저"),
        order("c", -2, 1, "접시 신형"),
    ]
    files.put(rows, "coupang", links={"접시 신형": two_names})
    assert lines(shop) == 7
    assert [row.same_as_id for row in shop.rows(MallItem)] == [None, None, 1]


def test_renamed_without_shared_orders(shop, files, two_names):
    """겹치는 주문이 없으면 이 파일에 안 나온 이름이 바뀐 것으로 본다."""
    rows = [order("d", -3, 2, "접시"), order("c", -2, 1, "수저 신형")]
    files.put(rows, "coupang", links={"수저 신형": two_names})
    assert [row.same_as_id for row in shop.rows(MallItem)] == [None, None, 2]
    files.put([order("b", -8, 5, "수저 신형")], "coupang")  # 옛 주문은 나중 파일에서 겹친다
    assert lines(shop) == 9


def test_shared_order_comes_first(shop, files, two_names):
    """옛 이름이 둘 다 안 나온 파일에서는 같은 주문이 있는 이름에 잇는다."""
    rows = [order("a", -9, 1, "접시 신형"), order("c", -2, 1, "접시 신형")]
    files.put(rows, "coupang", links={"접시 신형": two_names})
    assert (lines(shop), shop.rows(MallItem)[-1].same_as_id) == (7, 1)


def test_missing_name_comes_next(shop, files, two_names):
    """겹치는 주문이 없으면, 먼저 넣은 이름이라도 이 파일에서 사라진 이름에 잇는다."""
    rows = [order("d", -3, 2, "수저"), order("c", -2, 1, "접시 신형")]
    files.put(rows, "coupang", links={"접시 신형": two_names})
    assert shop.rows(MallItem)[-1].same_as_id == 1


def test_undo_after_merge_and_rename(shop, files, two_names):
    """합치고 이름이 바뀐 파일을 되돌리고 다시 넣어도 같은 주문은 한 번만 센다."""
    rows = [order("b", -8, 5, "수저 신형"), order("c", -2, 1, "수저 신형")]
    links = {"수저 신형": two_names}
    files.undo(files.put(rows, "coupang", links=links))
    done = files.put(rows, "coupang", links=links)
    assert (done["counts"]["same"], done["counts"]["new"]) == (1, 1)


@pytest.fixture
def part_answered(shop, files, counted) -> tuple[int, int]:
    """쿠팡 반품 1개는 답하고 스마트스토어 반품 1개는 안 답한 컵과, 옮길 접시."""
    cup, plate = (counted(-1, 50, daily=0, name=name) for name in ("컵", "접시"))
    files.put([order(1, -5, 1, "쿠팡 컵", "반품완료")], "coupang", links={"쿠팡 컵": cup})
    answer(shop, good_qty=1)
    files.put([order(2, -4, 1, "컵", "반품완료")])
    return cup, plate


def who(shop: Shop) -> list[tuple]:
    """묻고 있는 (상품, 수량)."""
    return sorted((r["product_id"], r["qty"]) for r in shop.get("/api/sales/todo")["returns"])


def split(shop: Shop, start: int, to: int | None) -> int:
    """이름을 떼고, 상품 화면에서 두 상품을 40개와 60개로 센다."""
    to = move(shop, start, to)["product_id"]
    assert (shop.read(start)["stock"], shop.read(to)["stock"], who(shop)) == (None, None, [])
    shop.count(start, 40, sure=True)
    shop.count(to, 60, sure=True)
    return to


def test_n133_part_answered_returns(shop, part_answered):
    """N133: 반품을 일부만 답했으면 어느 이름의 답인지 몰라, 세고 나면 두 상품 모두 다시 묻는다."""
    cup, plate = part_answered
    assert who(shop) == [(cup, 1)]
    split(shop, cup, plate)
    assert who(shop) == [(cup, 1), (plate, 1)]
    assert (stock(shop, cup), stock(shop, plate)) == (
        40,
        60,
    )  # 되돌린 답이 새로 센 재고를 안 바꾼다


def test_all_answered_returns_are_kept(shop, part_answered):
    """모두 답했으면 옮긴 뒤 아무것도 다시 묻지 않는다."""
    cup, plate = part_answered
    answer(shop, good_qty=0)
    split(shop, cup, plate)
    assert (who(shop), stock(shop, cup), stock(shop, plate)) == ([], 40, 60)


def test_part_answered_but_all_moved(shop, files, counted):
    """반품이 모두 옮겨 가면 답한 것은 두고, 안 답한 것만 옮긴 상품에서 묻는다."""
    cup, plate = (counted(-1, 50, daily=0, name=name) for name in ("컵", "접시"))
    rows = [order(1, -5, 1, "쿠팡 컵", "반품완료")]
    files.put(rows, "coupang", links={"쿠팡 컵": cup})
    answer(shop, good_qty=1)
    files.put([*rows, order(2, -4, 2, "쿠팡 컵", "반품완료")], "coupang")
    split(shop, cup, plate)
    assert who(shop) == [(plate, 2)]


def test_cancel_after_move(shop, files, counted):
    """옮긴 뒤 반품이 취소로 바뀌어도 새로 센 재고는 그대로고 다시 묻지 않는다."""
    cup, plate = (counted(-1, 50, daily=0, name=name) for name in ("컵", "접시"))
    files.put([order(1, -5, 1, "쿠팡 컵", "반품완료")], "coupang", links={"쿠팡 컵": cup})
    answer(shop, good_qty=1)
    split(shop, cup, plate)
    files.put([order(1, -5, 1, "쿠팡 컵", "취소완료")], "coupang")
    assert (who(shop), stock(shop, plate)) == ([], 60)


@pytest.fixture
def mixed(shop, files, counted) -> int:
    """9일 전에 250개를 센 뒤 쿠팡 이름까지 이어진 컵. 두 곳에서 하루 10개씩 팔린다."""
    counted(-9, 250, name="컵")
    cup = shop.get("/api/products")["products"][0]["id"]
    files.put(month(name="컵"), sells=BOTH)
    files.put(month(name="쿠팡 컵"), "coupang", links={"쿠팡 컵": cup})
    return cup


def test_n134_split_needs_new_counts(shop, mixed):
    """N134: 떼면 섞어서 센 재고를 쓰지 않는다. 두 상품을 각자 셀 때까지 재고를 모른다."""
    assert stock(shop, mixed) == 70  # 250개에서 오늘까지 9일 동안 20개씩 팔렸다
    new = move(shop, mixed, None)["product_id"]
    assert (result(shop, mixed), result(shop, new)) == (UNKNOWN, UNKNOWN)
    today = shop.get("/api/today")["count"]
    assert {row["product_id"] for row in today["next"]} == {
        mixed,
        new,
    }  # 오늘 화면에서 세어 달라고 한다
    rows = shop.read(mixed)["history"]
    assert (rows[0]["kind"], rows[0]["stock_after"]) == ("count_void", None)
    shop.count(mixed, 30)
    assert (stock(shop, mixed), shop.read(mixed)["history"][0]["stock_after"]) == (30, 30)
    assert shop.read(new)["stock"] is None  # 하나만 세어도 된다


def test_split_does_not_ask_wrong_question(shop, files, counted):
    """섞어서 센 250개와 떼고 센 5개를 견줘 "더 많이 팔렸나요?"라고 묻지 않는다."""
    cup = counted(-9, 250, daily=10, name="컵")
    files.put(month(name="쿠팡 컵"), "coupang", links={"쿠팡 컵": cup})
    move(shop, cup, None)
    shop.count(cup, 5)
    assert shop.get(f"/api/products/{cup}/question")["question"] is None


def test_split_while_ordered(shop, files, mixed):
    """안 보낸 글이나 오는 물건이 있어도 뗄 수 있고, 화면이 모두 열린다."""
    supplier = shop.supplier()
    shop.patch(f"/api/products/{mixed}", {"supplier_id": supplier})
    shop.count(mixed, 20)
    sent = shop.approve(supplier, mixed)
    new = move(shop, mixed, None)["product_id"]
    pages = ("today", "products", "orders", f"orders/{sent['id']}", f"products/{mixed}", "history")
    assert all(shop.get(f"/api/{page}") for page in pages)
    sent = shop.ordered(sent)
    assert all(shop.get(f"/api/{page}") for page in pages)
    shop.arrive(sent)  # 안 센 동안 온 물건은 셀 때 함께 센다
    assert (shop.read(mixed)["stock"], shop.read(new)["stock"]) == (None, None)
    shop.count(mixed, 300, sure=True)
    assert stock(shop, mixed) == 300


def test_see_merge_first(shop, apart):
    """합치면 하루 몇 개인지 미리 보여 주고, 보기만 하면 아무것도 안 바뀐다."""
    one, two = apart
    item = shop.read(two)["mall_items"][0]["id"]
    seen = shop.get(f"/api/sales/items/{item}/move?to_id={one}")
    assert (seen["id"], seen["daily_text"], len(seen["places"])) == (one, "하루 20개", 2)
    assert (shop.read(one)["daily_text"], named(shop, two)[0][0]) == ("하루 10개", "coupang")


@pytest.mark.parametrize("good", [0, 1])
def test_moved_answer_never_adds_stock(shop, files, counted, good):
    """반품을 답한 이름을 뗐다가 다시 합쳐도, 그 사이에 센 40개에 반품을 더하지 않는다."""
    cup = counted(-1, 50, daily=0, name="컵")
    files.put([order(1, -5, 1, "쿠팡 컵", "반품완료")], "coupang", links={"쿠팡 컵": cup})
    answer(shop, good_qty=good)
    new = move(shop, cup, None)["product_id"]
    shop.count(cup, 40, sure=True)
    move(shop, new, cup)
    assert (stock(shop, cup), who(shop)) == (40, [])
    assert shop.read(cup)["history"][0]["stock_after"] == 40


def test_no_question_from_unused_count(shop, files, counted):
    """떼고 아직 안 셌으면, 못 쓰게 된 재고로 파는 양을 묻지 않는다."""
    cup = counted(-5, 100, daily=2, name="컵")
    shop.count(cup, 60)
    files.put([order(1, -5, 1, "쿠팡 컵")], "coupang", links={"쿠팡 컵": cup})
    move(shop, cup, None)
    assert shop.get(f"/api/products/{cup}/question")["question"] is None
