"""파일을 넣은 뒤 확인할 것: 반품, 교환, 센 날의 판매, 바뀐 이름."""

import pytest  # 테스트 도구
from sqlalchemy import text  # SQL 문장
from sqlalchemy.exc import ProgrammingError  # DB가 거절한 오류

from app.models import CountDaySale, StockEvent  # 표
from tests.shop import test_sales  # 판매 파일 화면
from tests.shop.conftest import Shop, day  # 가게 화면, 날짜
from tests.shop.test_access import together  # 함께 보내기
from tests.shop.test_history import brief  # 내역의 (날짜, 종류, 바뀐 수량, 재고)
from tests.shop.test_sales import month, order, result, stock  # 주문 줄, 결과

files, counted = test_sales.files, test_sales.counted  # 같은 준비 작업을 쓴다
TODO = "/api/sales/todo"  # 확인할 것


def at(row: list, hour: int) -> list:
    """주문한 시각까지 적힌 줄."""
    return [*row[:4], f"{row[4]} {hour:02}:30:00", *row[5:]]


def answer(shop: Shop, *rows: dict, status=200, **values) -> dict:
    """반품과 교환에 답한다. 줄을 안 주면 물은 것 모두에 똑같이 답한다."""
    items = [
        {
            "product_id": row["product_id"],
            "kind": row["kind"],
            "seen_qty": row["qty"],
            "count_id": row["count_id"],
            "good_qty": 0,
            "sent_qty": row["qty"] if row["kind"] == "exchange" else 0,
            "in_count": False,
            **values,
        }
        for row in rows or shop.get(TODO)["returns"]
    ]
    return shop.post(f"{TODO}/returns", {"items": items}, status)


def later(shop: Shop, question: dict | None = None, status=200, **sold) -> dict:
    """센 날 더 팔렸는지 답한다. sold는 이름마다 센 뒤에 팔린 수이고, 없으면 0개다."""
    asked = question or shop.get(TODO)["days"][0]
    items = [
        {
            "product_id": row["product_id"],
            "count_id": row["count_id"],
            "seen_qty": row["qty"],
            "qty": sold.get(row["name"], 0),
        }
        for row in asked["items"]
    ]
    body = {"on": asked["on"], "channel": asked["channel"], "items": items}
    return shop.post(f"{TODO}/days", body, status)


def asked(shop: Shop) -> list[tuple]:
    """묻고 있는 (종류, 수량)."""
    return [(row["kind"], row["qty"]) for row in shop.get(TODO)["returns"]]


@pytest.fixture
def returned(shop, files, counted) -> int:
    """재고가 47이고, 5일 전 주문 3개가 반품된 상품."""
    product = counted(-1, 47, daily=0)
    files.put([order(1, -5, 3, status="반품완료"), order(2, -1, 1, "다른 컵")])
    return product


# ----- 반품과 교환 -----


def test_n71_return(shop, files, returned):
    """N71: 3개 중 2개를 다시 팔 수 있으면 49. 답하지 않으면 47이고 계속 묻는다."""
    assert (stock(shop, returned), asked(shop)) == (47, [("return", 3)])
    done = answer(shop, good_qty=2)
    assert (stock(shop, returned), done["todo"]["returns"]) == (49, [])
    assert brief(shop.read(returned)["history"])[0] == (day(0), "return", 2, 49)
    assert shop.read(returned)["history"][0]["note"] == "못 파는 것 1개"
    # 다음 파일에 반품이 1개 더 있으면 그것만 묻는다
    files.put([order(1, -5, 3, status="반품완료"), order(3, -4, 1, status="반품완료")])
    assert asked(shop) == [("return", 1)]


def test_n106_exchange(shop, files, counted):
    """N106: 3개를 새로 보내고 2개를 다시 팔 수 있으면 46. 하루 판매량은 그대로다."""
    product = counted(-1, 47, daily=0)
    files.put([order(1, -5, 3, status="교환완료")])
    before = shop.read(product)["daily_text"]
    assert asked(shop) == [("exchange", 3)]
    answer(shop, good_qty=2)
    assert (stock(shop, product), shop.read(product)["daily_text"]) == (46, before)
    row = shop.read(product)["history"][0]
    assert (row["kind"], row["change"], row["stock_after"]) == ("exchange", -1, 46)
    assert row["note"] == "3개 보내고 2개 돌아왔어요"


def test_undone_note_counts_all(shop, files, counted):
    """못 파는 교환 3개를 되돌리면 내역에 0개가 아니라 3개라고 적는다."""
    product = counted(-1, 47, daily=0)
    files.put([order(1, -5, 3, status="교환완료")])
    batch = answer(shop, good_qty=0)["batch_id"]
    assert stock(shop, product) == 44
    shop.post(f"{TODO}/{batch}/undo")
    row = shop.read(product)["history"][0]
    assert (row["change"], "교환 3개" in row["note"]) == (3, True)


def test_already_in_the_count(shop, returned):
    """셀 때 이미 넣은 반품은 더하지 않고 다시 묻지 않는다."""
    answer(shop, good_qty=3, in_count=True)
    assert (stock(shop, returned), asked(shop)) == (47, [])
    assert brief(shop.read(returned)["history"])[0] == (day(0), "return", 0, 47)


def test_count_after_the_answer(shop, returned, set_day):
    """답한 뒤에 다시 세면 센 수에 이미 들어 있어 더하지 않는다."""
    answer(shop, good_qty=2)
    shop.count(returned, 40)
    assert stock(shop, returned) == 40
    set_day(1)
    assert stock(shop, returned) == 40


def test_undo_an_answer(shop, returned):
    """방금 한 답을 되돌리면 재고가 돌아오고 다시 묻는다. 두 번은 못 되돌린다."""
    batch = answer(shop, good_qty=2)["batch_id"]
    assert shop.post(f"{TODO}/{batch}/undo")["todo"]["returns"][0]["qty"] == 3
    assert stock(shop, returned) == 47
    rows = shop.read(returned)["history"]
    assert brief(rows)[:2] == [(day(0), "return_void", -2, 47), (day(0), "return", 2, 49)]
    assert shop.post(f"{TODO}/{batch}/undo", status=409)["code"] == "CANNOT_UNDO"


def test_file_undone_after_the_answer(shop, files, counted):
    """파일을 되돌려 반품이 줄면 그 상품의 답을 모두 되돌리고, 남은 반품만 다시 묻는다."""
    product = counted(-1, 47, daily=0)
    first = files.put([order(1, -5, 3, status="반품완료")])
    answer(shop, good_qty=3)
    files.put([order(2, -4, 3, status="반품완료")])
    answer(shop, good_qty=0)
    assert stock(shop, product) == 50
    files.undo(first)
    assert (stock(shop, product), asked(shop)) == (47, [("return", 3)])


def test_cancelled_after_the_answer(shop, files, returned):
    """반품에 답한 주문이 다음 파일에서 취소로 바뀌면 반품 답을 거둔다. 두 번 더하지 않는다."""
    answer(shop, good_qty=3)
    files.put([order(1, -5, 3, status="취소완료")])
    assert (stock(shop, returned), asked(shop)) == (47, [])


def test_not_asked_without_a_count(shop, files, counted):
    """안 센 상품과 재고가 안 맞는 상품은 반품을 묻지 않는다. 먼저 세어야 한다."""
    shop.product(stock=None)
    wrong = counted(-3, 1, daily=0, name="머그컵")
    files.put(
        [
            order(1, -5, 3, status="반품완료"),
            order(2, -5, 3, "머그컵", status="반품완료"),
            order(3, -2, 5, "머그컵"),
        ]
    )
    assert (stock(shop, wrong), asked(shop)) == (0, [])


def test_wrong_answers_change_nothing(shop, returned):
    """물은 수보다 많거나, 그 사이에 바뀌었거나, 같은 것이 두 번이면 받지 않는다."""
    row = shop.get(TODO)["returns"][0]
    assert answer(shop, good_qty=4, status=422)["code"] == "VALIDATION_ERROR"
    assert answer(shop, sent_qty=1, status=422)["code"] == "VALIDATION_ERROR"  # 반품은 보낸 것이 없다
    assert answer(shop, row, row, status=422)["code"] == "VALIDATION_ERROR"
    assert answer(shop, seen_qty=2, status=409)["code"] == "TODO_CHANGED"
    shop.count(returned, 47)  # 다른 기기에서 다시 셌다
    assert answer(shop, row, status=409)["code"] == "TODO_CHANGED"
    assert [e.kind for e in shop.rows(StockEvent)] == ["count", "count"]


def test_two_devices(open_shop):
    """두 기기에서 함께 답해도 한 번만 더한다."""
    phone, pc = open_shop(1), open_shop(1)
    product = phone.product(stock=47, daily=0)
    test_sales.Files(phone).put([order(1, -5, 3, status="반품완료")])
    row = phone.get(TODO)["returns"][0]
    body = {
        "product_id": product,
        "kind": "return",
        "seen_qty": 3,
        "count_id": row["count_id"],
        "good_qty": 2,
        "sent_qty": 0,
        "in_count": False,
    }

    def send(shop):
        """답 하나를 보내고 상태 번호를 받는다."""
        headers = {"Idempotency-Key": str(test_sales.uuid4())}
        path = f"{TODO}/returns"
        return shop.http.post(path, json={"items": [body]}, headers=headers).status_code

    assert sorted(together(lambda: send(phone), lambda: send(pc))) == [200, 409]
    assert stock(phone, product) == 49


def test_exchange_while_sold_out(shop, files, counted, set_day):
    """품절 중에 교환으로 1개를 더 내보내도 품절한 날을 빼는 계산은 그대로다."""
    product = counted(-30, 100)
    # 10일 동안 다 팔고 품절. 다른 상품은 매일 팔려 자료가 있는 날이다
    rows = month(-29, 9, *[10] * 9) + month(-29, name="다른 컵", mark="c")
    files.put([*rows, order("x", -29, 1, status="교환완료")])
    assert shop.read(product)["daily_text"] == "하루 10개"
    answer(shop, next(r for r in shop.get(TODO)["returns"] if r["product_id"] == product))
    assert shop.read(product)["daily_text"] == "하루 10개"
    assert (stock(shop, product), shop.read(product)["stock"]["mismatch"]) == (0, True)
    set_day(2)  # 답한 날까지 판매 자료가 들어와도 그날을 팔린 날로 보지 않는다
    files.put([order(f"n{n}", n, name="다른 컵") for n in (0, 1)])
    assert shop.read(product)["daily_text"] == "하루 10개"


# ----- 센 날의 판매 -----


def test_n109_sold_after_the_count(shop, files, counted):
    """N109: 47개를 센 날, 센 뒤에 10개가 더 팔렸으면 37."""
    product = counted(-1, 47, daily=0)
    files.put([order(1, -1)])
    question = shop.get(TODO)["days"][0]
    assert (question["on"], question["channel"]) == (day(-1), "smartstore")
    assert (question["items"][0]["qty"], stock(shop, product)) == (10, 47)
    done = later(shop, 텀블러=10)
    assert (stock(shop, product), done["todo"]["days"]) == (37, [])
    assert brief(shop.read(product)["history"]) == [
        (day(-1), "sale", -10, 37),
        (day(-1), "count", None, 47),
    ]
    shop.post(f"{TODO}/{done['batch_id']}/undo")
    assert (stock(shop, product), len(shop.get(TODO)["days"])) == (47, 1)


def test_time_in_the_file(shop, files, counted):
    """주문 시각이 있으면 묻지 않고, 낮 12시에 센 뒤의 주문만 뺀다."""
    product = counted(-1, 47, daily=0)
    files.put([at(order(1, -1, 4), 9), at(order(2, -1, 6), 15)])
    assert (stock(shop, product), shop.get(TODO)["days"]) == (41, [])
    assert shop.read(product)["history"][0]["stock_after"] == 41


def test_cancelled_after_the_count(shop, files, counted):
    """센 뒤에 팔린 10개 가운데 6개가 취소되면 43. 파일을 되돌리면 47이고 다시 넣으면 37."""
    product = counted(-1, 47, daily=0)
    rows = [order(1, -1, 4), order(2, -1, 6)]
    first = files.put(rows)
    later(shop, 텀블러=10)
    second = files.put([rows[0], order(2, -1, 6, status="취소완료")])
    assert stock(shop, product) == 43
    files.undo(second)
    assert stock(shop, product) == 37
    files.undo(first)
    assert stock(shop, product) == 47
    files.put(rows)
    assert (stock(shop, product), shop.get(TODO)["days"]) == (37, [])


def test_more_sold_on_that_day(shop, files, counted):
    """답한 뒤 그날의 주문이 더 나오면 다시 묻고, 다른 쇼핑몰은 따로 묻는다."""
    product = counted(-1, 47, daily=0)
    files.put([order(1, -1, 4)])
    later(shop, 텀블러=4)
    files.put([order(1, -1, 4), order(2, -1, 6)])
    assert [q["items"][0]["qty"] for q in shop.get(TODO)["days"]] == [10]
    assert stock(shop, product) == 43  # 다시 답하기 전에는 앞의 답을 쓴다
    later(shop, 텀블러=5)
    files.put([order(1, -1, 5)], "coupang")
    assert [q["channel"] for q in shop.get(TODO)["days"]] == ["coupang"]
    later(shop, 텀블러=5)
    assert stock(shop, product) == 37


def test_undo_a_second_answer(shop, files, counted):
    """다시 답한 것을 되돌리면 앞의 답(43)으로, 그것도 되돌리면 묻기 전(47)으로 돌아간다."""
    product = counted(-1, 47, daily=0)
    files.put([order(1, -1, 4)])
    first = later(shop, 텀블러=4)["batch_id"]
    files.put([order(1, -1, 4), order(2, -1, 6)])
    second = later(shop, 텀블러=10)["batch_id"]
    assert stock(shop, product) == 37
    shop.post(f"{TODO}/{second}/undo")
    assert (stock(shop, product), len(shop.get(TODO)["days"])) == (43, 1)  # 다시 묻는다
    assert shop.post(f"{TODO}/{second}/undo", status=409)["code"] == "CANNOT_UNDO"
    third = later(shop, 텀블러=9)["batch_id"]
    assert stock(shop, product) == 38
    shop.post(f"{TODO}/{third}/undo")
    assert stock(shop, product) == 43
    shop.post(f"{TODO}/{first}/undo")
    assert stock(shop, product) == 47


def test_nothing_sold_is_remembered(shop, files, counted):
    """더 안 팔렸다고 답하면 다시 묻지 않는다. 다시 세면 앞의 센 날은 묻지 않는다."""
    counted(-1, 47, daily=0)
    counted(-2, 30, daily=0, name="머그컵")
    files.put([order(1, -1), order(2, -2, 5, "머그컵")])
    assert [q["on"] for q in shop.get(TODO)["days"]] == [day(-1), day(-2)]
    later(shop)
    assert [q["on"] for q in shop.get(TODO)["days"]] == [day(-2)]
    shop.count(shop.get(TODO)["days"][0]["items"][0]["product_id"], 20)
    assert shop.get(TODO)["days"] == []


def test_more_than_counted(shop, files, counted, set_day):
    """5개를 센 뒤 10개가 더 팔렸으면 0개로 두고 세어 달라고 한다. 다음 날 화면도 열린다."""
    product = counted(-1, 5, daily=2)
    files.put([order(1, -1)], sells=["smartstore", "coupang"])
    later(shop, 텀블러=10)
    for n in (0, 1):
        set_day(n)
        seen = shop.read(product)
        assert (seen["stock"]["expected"], seen["stock"]["mismatch"]) == (0, True)
        assert seen["history"][0]["stock_after"] == 0
        assert shop.items()[product]["recount"]["mismatch"]  # 오늘 셌어도 승인 화면에서 묻는다
    shop.count(product, 0)
    assert shop.items()[product]["recount"] is None  # 답하면 그친다


def test_wrong_day_answers(shop, files, counted):
    """그날 판 것보다 많거나 그 사이에 바뀌었으면 받지 않는다."""
    counted(-1, 47, daily=0)
    files.put([order(1, -1, 4)])
    question = shop.get(TODO)["days"][0]
    assert later(shop, 텀블러=5, status=422)["code"] == "VALIDATION_ERROR"
    files.put([order(1, -1, 4), order(2, -1, 6)])
    assert later(shop, question, status=409)["code"] == "TODO_CHANGED"
    assert shop.rows(CountDaySale) == []


def test_day_answers_cannot_change(shop, files, counted):
    """센 날의 답도 고치거나 지울 수 없다."""
    counted(-1, 47, daily=0)
    files.put([order(1, -1)])
    later(shop)
    for sql in (
        "UPDATE count_day_sales SET workspace_id = workspace_id",
        "DELETE FROM count_day_sales",
        "TRUNCATE count_day_sales CASCADE",
    ):
        with pytest.raises(ProgrammingError, match="이력은 고치거나 지울 수 없어요"):
            shop.db.execute(text(sql))
        shop.db.rollback()


def test_history_matches_the_stock(shop, files, counted):
    """센 날 판매, 도착, 교환, 되돌리기가 섞여도 내역의 마지막 재고는 상품 화면과 같다."""
    supplier = shop.supplier()
    product = counted(-2, 5, daily=0, supplier=supplier)
    sent = shop.direct(supplier, [{"product_id": product, "qty": 10}], ordered_on=day(-2))
    batch = shop.arrive(sent, arrived_on=day(-2))["batch_id"]  # 센 날 저녁에 왔다
    files.put([order(1, -2, 12), order(2, -1, 1), order(3, -9, 3, status="교환완료")])
    later(shop, 텀블러=12)

    def same() -> int:
        """상품 화면과 내역의 재고가 같은지 보고 돌려준다."""
        seen = shop.read(product)
        assert seen["history"][0]["stock_after"] == seen["stock"]["expected"]
        return seen["stock"]["expected"]

    assert same() == 2  # 5 + 10 − 12, 다음 날 1개
    exchange = answer(shop, sent_qty=3, good_qty=0)["batch_id"]
    assert same() == 0  # 2 − 3
    shop.post(f"{TODO}/{exchange}/undo")
    assert same() == 2
    shop.undo_receipt(batch)
    assert same() == 0


# ----- 바뀐 이름 -----


@pytest.fixture
def renamed(counted) -> tuple[int, list]:
    """31일 전에 360개를 센 상품과, 20일은 옛 이름, 10일은 새 이름으로 매일 10개 팔린 파일."""
    product = counted(-31, 360)
    return product, month(-30, *[10] * 20) + month(-10, name="스텐 텀블러 신형", mark="n")


def guess(files, rows, channel="smartstore") -> dict:
    """처음 보는 상품마다 이름이 바뀐 것 같은 옛 상품. 이름이 같아 저절로 이은 상품은 뺀다."""
    items = files.check(rows, channel)["items"]
    return {i["name"]: i["renamed_from"] for i in items if i["product_id"] is None}


def test_n104_renamed(shop, files, renamed):
    """N104: "네"면 하루 10개, 재고 50, 170개 제안. "아니요"면 6.7개, 153, 제안 없음."""
    product, rows = renamed
    assert guess(files, rows) == {"스텐 텀블러 신형": product}
    done = files.put(rows, links={"스텐 텀블러 신형": product})
    assert result(shop, product) == ("하루 10개", 50, 170)
    files.undo(done)
    done = files.put(rows)
    assert result(shop, product) == ("하루 6.7개", 153, None)
    assert done["new_products"] == 1
    fresh = next(p for p in shop.get("/api/products")["products"] if p["id"] != product)
    assert fresh["stock"] is None
    assert files.check([*rows, order("z", -1, 1, "스텐 텀블러 신형")])["items"] == []  # 다시 안 묻는다


def test_renamed_in_the_next_file(shop, files, counted):
    """옛 이름은 앞 파일에만 있고 다음 파일에 새 이름만 나와도 알아본다."""
    product = counted(-31, 360)
    files.put(month(-30, *[10] * 20))
    assert guess(files, month(-10, name="스텐 텀블러 신형")) == {"스텐 텀블러 신형": product}


def test_same_order_number_is_the_same_item(shop, files, counted):
    """상품주문번호가 같으면 이름과 옵션이 달라도 같은 상품으로 짐작한다."""
    product = counted(-31, 360)
    counted(-31, 360, name="머그컵")
    files.put([order(1, -2), order(2, -2, name="머그컵")])
    assert guess(files, [order(1, -2, name="전혀 다른 말", option="특대")]) == {
        "전혀 다른 말": product
    }


def test_not_renamed(shop, files, counted):
    """아직 팔리거나, 옵션이 다르거나, 가끔만 팔렸거나, 후보가 여럿이면 짐작하지 않는다."""
    counted(-31, 360)
    new = month(-10, name="접시", mark="n")
    assert guess(files, month() + new) == {"접시": None}  # 옛 상품도 아직 팔린다
    other = [[*row[:2], "색상: 빨강", *row[3:]] for row in new]
    assert guess(files, month(-30, *[10] * 20) + other) == {"접시": None}
    assert guess(files, [order(1, -20, 1), *new]) == {"접시": None}  # 한 달에 1개라 안 팔릴 만하다
    counted(-31, 360, name="머그컵")
    both = month(-30, *[10] * 20) + month(-30, *[10] * 20, name="머그컵", mark="c")
    assert guess(files, both + new) == {"접시": None}
    alike = month(-10, name="머그컵 화이트", mark="w")  # 여럿이면 이름이 비슷한 것을 고른다
    mug = next(p["id"] for p in shop.get("/api/products")["products"] if p["name"] == "머그컵")
    assert guess(files, both + alike) == {"머그컵 화이트": mug}
