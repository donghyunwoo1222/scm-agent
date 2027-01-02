"""판매 파일을 확인하고, 넣고, 되돌리기. 파일은 모두 여기에서 만든 가짜 자료다."""

import base64  # 파일을 글자로 바꾸는 도구
import logging  # 서버 기록
from collections.abc import Callable  # 함수 타입
from datetime import date  # 날짜
from uuid import uuid4  # 겹치지 않는 요청 번호

import pytest  # 테스트 도구
from sqlalchemy import event, text  # DB에 보내는 문장을 엿보는 도구, SQL 문장
from sqlalchemy.exc import ProgrammingError  # DB가 거절한 오류

from app.db import Base, engine  # 표 목록, DB 연결
from app.models import (  # 표
    MallItem,
    Product,
    ProductGroup,
    SalesFile,
    SalesFileUndo,
    SalesLine,
    Suggestion,
)
from tests.shop.conftest import Shop, day  # 가게 화면, 날짜
from tests.shop.test_access import together  # 함께 보내기
from tests.shop.test_history import brief  # 내역의 (날짜, 종류, 바뀐 수량, 재고)
from tests.test_sales_file import xlsx  # 엑셀 파일 만들기

SMART = ["상품주문번호", "상품명", "옵션정보", "수량", "결제일", "주문상태", "수취인명", "연락처"]
COUPANG = ["주문번호", "등록상품명", "등록옵션명", "구매수", "주문일", "상태"]
BUYER = ["가짜구매자", "010-0000-1234"]  # 만든 구매자 정보


def order(no, on: int, qty=10, name="텀블러", status="배송완료", option="") -> list:
    """on일 뒤의 주문 한 줄. 예) order("A", -1)은 어제 10개."""
    return [f"X-{no}", name, option, qty, day(on), status, *BUYER]


def month(first: int = -30, *quantities, name="텀블러", mark="m") -> list[list]:
    """first일부터 하루에 한 주문씩. 수량을 안 적으면 어제까지 매일 10개다. 0개인 날은 줄이 없다."""
    quantities = quantities or [10] * -first
    return [
        order(f"{mark}{first + n}", first + n, qty, name) for n, qty in enumerate(quantities) if qty
    ]


class Files:
    """판매 파일 화면. 확인하고 받은 값을 그대로 돌려보내 넣는다."""

    def __init__(self, shop: Shop):
        self.shop = shop

    def body(self, rows: list, channel="smartstore", head=None, saved=None, **values) -> dict:
        """확인할 때 보내는 내용."""
        head = head or (SMART if channel == "smartstore" else COUPANG)
        data = base64.b64encode(xlsx(head, *(row[: len(head)] for row in rows))).decode()
        return {"channel": channel, "data": data, "saved_on": saved and day(saved), **values}

    def check(self, rows: list, channel="smartstore", status=200, **values) -> dict:
        """넣기 전에 확인한다."""
        return self.shop.post("/api/sales/check", self.body(rows, channel, **values), status)

    def ready(self, rows, channel="smartstore", sold=False, links=None, sells=None, **values):
        """확인한 뒤 '넣기'를 누를 때 보내는 내용. links는 이름마다 이을 상품이다."""
        seen = self.check(rows, channel, **values)
        chosen = links or {}
        return self.body(rows, channel, **values) | {
            "columns": seen["picked"],
            "links": [
                {"key": i["key"], "product_id": chosen.get(i["name"], i["product_id"])}
                for i in seen["items"] or []
            ],
            "gaps": [gap | {"sold": sold} for gap in seen["gaps"] or []],
            "sells_on": sells or [channel],
            "seen": seen["seen"],
        }

    def put(self, rows, channel="smartstore", status=200, **values) -> dict:
        """확인하고 넣는다."""
        return self.shop.post("/api/sales/files", self.ready(rows, channel, **values), status)

    def undo(self, file: dict, status=200) -> dict:
        """파일째 되돌린다."""
        return self.shop.post(f"/api/sales/files/{file['file_id']}/undo", status=status)


@pytest.fixture
def files(shop) -> Files:
    """공통 조건의 가게와 판매 파일 화면."""
    return Files(shop)


@pytest.fixture
def counted(shop, set_day) -> Callable:
    """`counted(-31, 200)`이면 31일 전에 200개를 센 상품을 만들고 오늘로 돌아온다."""

    def run(on: int, stock: int, daily=None, name="텀블러", **values) -> int:
        set_day(on)
        product = shop.product(name, stock=stock, daily=daily or 0, **values)
        if daily is None:  # 화면으로는 비울 수 없는 답이다. 파일로 만든 상품처럼 바꾼다
            shop.db.execute(
                text(
                    "UPDATE products SET sales_answer_qty = NULL, sales_answer_days = NULL"
                    f" WHERE id = {product}"
                )
            )
            shop.db.commit()
        set_day(0)
        return product

    return run


def result(shop: Shop, product: int) -> tuple:
    """(하루 판매량, 예상 재고, 제안 수량). 제안이 없으면 None."""
    seen = shop.read(product)
    item = shop.items().get(product)
    return seen["daily_text"], seen["stock"]["expected"], item and item["order_qty"]


def bases(shop: Shop, product: int) -> dict:
    """파는 곳마다 하루 판매량을 어떻게 구했는지."""
    return {place["channel"]: place["basis"] for place in shop.read(product)["places"]}


# ----- 하루 판매량 -----


def test_n4_n5_fourteen_days(shop, files):
    """N4, N5: 13일이면 답한 값, 14일이면 실제 판매 기록이다."""
    product = shop.product(daily=7)
    files.put(month(-13, *[20] * 13))
    seen = shop.read(product)
    assert (seen["daily_text"], seen["source"]) == ("하루 7개", "assumed")
    done = files.put(month(-14, *[10] * 14, mark="n"))
    seen = shop.read(product)
    assert (seen["daily_text"], seen["source"]) == (
        "하루 28.6개",
        "measured",
    )  # 두 파일의 합 ÷ 14일
    assert done["changed"] == [
        {
            "product_id": product,
            "name": "텀블러",
            "option_name": None,
            "before": {"daily_text": "하루 7개", "source": "assumed", "stock": 50},
            "after": {"daily_text": "하루 28.6개", "source": "measured", "stock": 50},
        }
    ]
    files.undo({"file_id": 1})
    seen = shop.read(product)
    assert (seen["daily_text"], seen["source"]) == ("하루 10개", "measured")  # N4
    assert seen["places"] == [
        {
            "channel": "smartstore",
            "basis": "measured",
            "daily_text": "하루 10개",
            "days": 14,
            "last_on": day(-1),
            "days_old": 1,
        }
    ]


def test_n8_sales_before_count(shop, files, counted):
    """N8: 오늘 센 50개에서 지난 30일 판매 300개를 빼지 않는다."""
    product = counted(0, 50)
    files.put(month())
    assert result(shop, product) == ("하루 10개", 50, 170)
    item = shop.items()[product]
    assert (item["source"], item["data_as_of"]) == ("measured", day(0))
    row = shop.rows(Suggestion)[-1]  # 어느 곳의 값으로 계산했는지도 남긴다
    assert [p["basis"] for p in row.inputs["places"]] == ["measured"]


def test_n10_days_without_data(shop, files, counted):
    """N10: 5일 전에 100개를 셌고 자료는 어제 하루뿐이다."""
    product = counted(-5, 100, daily=10)
    files.put([order(1, -1)])
    assert result(shop, product) == ("하루 10개", 50, 170)
    assert shop.items()[product]["data_as_of"] == day(-1)


def test_n12_slow_days(shop, files, counted):
    """N12: 재고가 있는데 안 팔린 날도 나눈다."""
    product = counted(-15, 500)
    # 어제까지 다룬 파일이 되게 매일 팔린 다른 상품을 함께 넣는다
    files.put(month(-14, *[20, 0] * 7) + month(-14, name="다른 컵", mark="c"))
    assert result(shop, product)[0] == "하루 10개"
    assert shop.read(product)["places"][0]["days"] == 14


def test_n56_n57_two_places(shop, files, counted):
    """N56, N57: 쿠팡 파일이 있으면 더하고, 없고 답도 없으면 빠졌다고 알린다."""
    product = counted(0, 50)
    files.put(month(), sells=["smartstore", "coupang"])
    assert result(shop, product) == ("하루 10개", 50, 170)
    assert bases(shop, product) == {"smartstore": "measured", "coupang": "missing"}
    files.put(month(), "coupang")
    assert result(shop, product) == ("하루 20개", 50, 340)
    assert bases(shop, product) == {"smartstore": "measured", "coupang": "measured"}


def test_n107_answer_is_the_total(shop, files, counted):
    """N107: 두 곳 합계 20개라고 적었으면 스마트스토어 파일만 있어도 20개다. 40개가 아니다."""
    product = counted(0, 50, daily=20)
    files.put(month(), sells=["smartstore", "coupang"])
    assert result(shop, product) == ("하루 20개", 50, 340)
    assert bases(shop, product) == {"smartstore": "measured", "coupang": "answered"}
    assert shop.read(product)["source"] == "assumed"


def test_n58_n82_shorter_file(shop, files, counted):
    """N58, N82: 쇼핑몰마다 자기 날수로 나눈다."""
    product = counted(0, 50)
    files.put(month(-30, *[4] * 10, *[10] * 20))
    files.put(month(-20), "coupang")
    assert shop.read(product)["daily_text"] == "하루 18개"
    files.undo({"file_id": 1})
    files.put(month())
    assert result(shop, product) == ("하루 20개", 50, 340)


def test_n62_n108_stockout_days(shop, files, counted):
    """N62: 품절한 10일은 뺀다. N108: 오늘 다시 세도 그대로다."""
    product = counted(-31, 200)
    counted(-31, 1000, name="다른 컵")
    files.put(month(-30, *[10] * 20) + month(name="다른 컵", mark="c"))
    assert result(shop, product) == ("하루 10개", 0, 170)
    assert shop.read(product)["places"][0]["days"] == 20
    shop.count(product, 0)
    assert result(shop, product) == ("하루 10개", 0, 170)
    assert shop.read(product)["places"][0]["days"] == 20


def test_n63_sold_while_empty(shop, files, counted):
    """N63: 재고가 0이라는 기간에 팔렸으면 한 날도 빼지 않는다."""
    product = counted(-31, 200)
    files.put(month(-30, *[10] * 20, *[1] * 10))
    assert result(shop, product) == ("하루 7개", 0, 119)
    assert shop.read(product)["stock"]["mismatch"]  # "한 번 세어 주세요"


def test_wrong_stock_is_recounted_first(shop, files, counted):
    """N148: 재고가 안 맞는 상품은 센 지 14일이 안 됐어도 가장 먼저 세어 달라고 한다."""
    old = counted(-16, 500, daily=10, name="오래된 컵")
    wrong = counted(-5, 20)
    files.put(month(-30, *[10] * 30))
    shop.direct(shop.supplier(), [{"product_id": wrong, "qty": 300}])  # 오는 중이라 제안에는 없다
    today = shop.today()
    assert (shop.read(wrong)["stock"]["mismatch"], today["groups"]) == (True, [])
    assert today["recounts"] == [wrong, old]


def test_wrong_stock_is_asked_before_order(shop, files, counted):
    """N149: 주문할 때가 된 상품의 재고가 안 맞으면 14일 전이라도 승인 화면에서 묻고, 답하면 그친다."""
    product = counted(-5, 20)
    files.put(month())
    assert shop.items()[product]["recount"] == {"expected": 0, "days_since": 5, "mismatch": True}
    shop.count(product, 0)  # "맞아요"
    assert shop.items()[product]["recount"] is None


def test_n64_before_stockout(shop, files, counted):
    """N64: 30일 내내 품절이면 품절 전 판매량으로 계산한다."""
    product = counted(-38, 70)
    counted(-38, 1000, name="다른 컵")
    files.put(month(-37, *[10] * 7) + month(-37, *[10] * 37, name="다른 컵", mark="c"))
    assert result(shop, product) == ("하루 10개", 0, 170)
    assert bases(shop, product) == {"smartstore": "before_stockout"}


def test_n79_linked_by_the_user(shop, files, counted):
    """N79: 이름이 다른 상품은 잇기 전에는 따로 세고, 이으면 더한다."""
    product = counted(0, 50)
    files.put(month(), sells=["smartstore", "coupang"])
    apart = files.put(month(name="보온컵"), "coupang")
    assert apart["new_products"] == 1
    assert result(shop, product) == ("하루 10개", 50, 170)
    assert bases(shop, product) == {"smartstore": "measured"}  # 쿠팡 파일이 있는데 안 이어졌다
    files.undo(apart)
    files.put(month(name="보온컵"), "coupang", links={"보온컵": product})
    assert result(shop, product) == ("하루 20개", 50, 340)


def test_n81_old_coupang_file(shop, files, counted):
    """N81: 쿠팡 자료가 10일 전까지면 그 뒤는 쿠팡의 하루 판매량으로 어림한다."""
    product = counted(-10, 300)
    files.put(month())
    files.put(month(-39, *[10] * 30), "coupang")
    assert result(shop, product) == ("하루 20개", 100, 340)
    olds = {p["channel"]: p["days_old"] for p in shop.read(product)["places"]}
    assert olds == {"smartstore": 1, "coupang": 10}
    assert shop.items()[product]["data_as_of"] == day(-10)
    assert shop.today()["data_as_of"] == day(-10)


def test_n105_empty_days_are_asked(shop, files, counted):
    """N105: 4일 이어서 0개면 묻는다. 팔렸으면 자료 없음, 안 팔렸으면 0개다."""
    product = counted(-31, 360)
    rows = month(-30, *[10] * 20, 0, 0, 0, 0, *[10] * 6)
    assert files.check(rows)["gaps"] == [{"from_on": day(-10), "to_on": day(-7)}]
    done = files.put(rows, sold=True)
    assert result(shop, product) == ("하루 10개", 50, 170)
    again = files.check(rows)  # 자료 없음으로 둔 날은 다시 올리면 또 묻는다
    assert again["gaps"] and again["changed"]
    assert files.put(rows, sold=True)["file_id"] is None
    files.undo(done)
    files.put(rows, sold=False)
    assert result(shop, product) == ("하루 8.7개", 91, None)
    assert files.check(rows)["changed"] is False
    assert files.check(month(-30, *[10] * 20, 0, 0, 0, *[10] * 7))["gaps"] == []


def test_gap_must_be_answered(shop, files):
    """비는 날과 파는 곳을 답하지 않으면 넣지 않는다."""
    ready = files.ready([order(1, -9), order(2, -1)])
    for change in ({"gaps": []}, {"sells_on": None}):
        error = shop.post("/api/sales/files", ready | change, 422)
        assert error["details"][0]["field"] == next(iter(change))
    assert shop.rows(SalesFile) == []


def test_n112_late_upload(shop, files, set_day):
    """N112: 25일에 받은 파일을 28일에 올리면 24일까지만 확보한다."""
    rows = [order(n, n) for n in (-6, -5, -4, -3)]  # 22일부터 25일까지
    assert files.check(rows, saved=-3)["period"] == {"from_on": day(-6), "to_on": day(-4)}
    assert files.check(rows)["period"]["to_on"] == day(-3)  # 받은 날을 모르면 마지막 주문일까지
    assert files.check(rows, saved=-300)["period"]["to_on"] == day(-3)  # 말이 안 되는 날은 안 쓴다
    files.put(rows, saved=-3)
    seen = shop.get("/api/sales")
    assert seen["places"] == [{"channel": "smartstore", "last_on": day(-4), "days_old": 4}]
    assert len(shop.rows(SalesLine)) == 3
    error = files.check([order(1, 0)], status=422)  # 오늘 주문만 있다
    assert error["code"] == "FILE_EMPTY"


# ----- 주문마다 가장 작은 수량 -----


@pytest.fixture
def thirty(shop, counted) -> int:
    """3일 전에 30개를 세고 하루 0개라고 답한 상품."""
    return counted(-3, 30, daily=0)


def stock(shop: Shop, product: int) -> int:
    """예상 재고."""
    return shop.read(product)["stock"]["expected"]


def test_n18_n19_n24_n84_cancel(shop, files, thirty):
    """N18 두 번 올려도 20, N19 취소되면 30, N24 옛 파일을 다시 올려도 30, N84 취소 파일을 되돌리면 20."""
    sold, cancelled = [order(1, -1)], [order(1, -1, status="취소완료")]
    first = files.put(sold)
    assert (first["counts"]["new"], stock(shop, thirty)) == (1, 20)
    again = files.put(sold)  # N18
    assert (again["file_id"], again["changed"], again["counts"]["same"]) == (None, [], 1)
    assert (len(shop.rows(SalesFile)), stock(shop, thirty)) == (1, 20)
    second = files.put(cancelled)  # N19
    assert (second["counts"]["cancelled"], second["counts"]["new"]) == (1, 0)
    assert stock(shop, thirty) == 30
    assert files.put(sold)["file_id"] is None  # N24
    assert stock(shop, thirty) == 30
    assert files.undo(second)["changed"] == [  # N84
        {
            "product_id": thirty,
            "name": "텀블러",
            "option_name": None,
            "before": {"daily_text": "하루 0개", "source": "assumed", "stock": 30},
            "after": {"daily_text": "하루 0개", "source": "assumed", "stock": 20},
        }
    ]
    assert stock(shop, thirty) == 20
    assert files.undo(second, 409)["code"] == "CANNOT_UNDO"


def test_n72_undo_and_put_again(shop, files, thirty):
    """N72: 20 → 30 → 20. 그날을 다루는 다른 파일이 있어도 되돌린 주문은 중복이 아니다."""
    files.put([order("먼저", -1, 1, "다른 컵")])
    done = files.put([order(1, -1)])
    assert stock(shop, thirty) == 20
    files.undo(done)
    assert stock(shop, thirty) == 30
    assert files.put([order(1, -1)])["counts"]["new"] == 1
    assert stock(shop, thirty) == 20
    assert [f["undone"] for f in shop.get("/api/sales")["files"]] == [False, True, False]


def test_n111_part_cancelled(shop, files, thirty):
    """N111: 3개 주문이 2개로 바뀌면 27 → 28이고, 첫 파일을 다시 올려도 28이다."""
    files.put([order(1, -1, 3)])
    assert stock(shop, thirty) == 27
    files.put([order(1, -1, 2)])
    assert stock(shop, thirty) == 28
    assert files.put([order(1, -1, 3)])["file_id"] is None
    assert stock(shop, thirty) == 28


def test_n110_broken_order_numbers(shop, files, thirty):
    """N110: 엑셀이 망가뜨린 주문번호가 있으면 받지 않고 아무것도 바뀌지 않는다."""
    rows = [[no, *order(1, -1)[1:]] for no in (2026122812345670, 2026122812345680)]
    assert files.check(rows, status=422)["code"] == "ORDER_NO_BROKEN"
    assert (shop.rows(SalesFile), stock(shop, thirty)) == ([], 30)


def test_n23_n83_arrival_day(shop, files, counted):
    """N23, N83: 어림한 판매 → 도착 → 실제 판매 순서로 빼고, 내역의 마지막 재고도 같다."""
    supplier = shop.supplier()
    cup = counted(-2, 0, daily=0, supplier=supplier)
    tea = counted(-2, 0, daily=20, name="차", supplier=supplier)
    for product, qty in ((cup, 10), (tea, 20)):
        sent = shop.direct(supplier, [{"product_id": product, "qty": qty}], ordered_on=day(-2))
        shop.arrive(sent, arrived_on=day(-1))
    rows = month(name="차", mark="t")[:-1]  # 스마트스토어는 하루 10개
    files.put([order(1, -1, 8), *rows, order("last", -1, 8, "차")], sells=["smartstore", "coupang"])
    assert stock(shop, cup) == 2  # N23
    # 차는 스마트스토어 298개 ÷ 30일, 쿠팡은 나머지 어림이다. 어제 저녁은 20 − 8 = 12개다(N83)
    history = {p: brief(shop.read(p)["history"]) for p in (cup, tea)}
    assert history[cup] == [
        (day(-1), "sale", -8, 2),
        (day(-1), "receipt", 10, 10),
        (day(-2), "count", None, 0),
    ]
    assert history[tea][1:] == [
        (day(-1), "sale", -8, 12),
        (day(-1), "receipt", 20, 20),
        (day(-2), "count", None, 0),
    ]
    for product in (cup, tea):
        assert history[product][0][3] == stock(shop, product)


def test_history_after_undone_arrival(shop, files, counted):
    """판매 기록이 있는 날의 도착을 그날 되돌려도 내역의 마지막 재고는 상품 화면과 같다."""
    supplier = shop.supplier()
    product = counted(-3, 5, daily=2, supplier=supplier)
    batch = shop.arrive(
        shop.direct(supplier, [{"product_id": product, "qty": 9}], ordered_on=day(-3)),
        arrived_on=day(-2),
    )["batch_id"]
    files.put([order(1, -2, 7), order(2, -1, 1)], sells=["smartstore", "coupang"])
    last = shop.read(product)["history"][0]["stock_after"]
    assert last == stock(shop, product)
    shop.undo_receipt(batch)
    assert shop.read(product)["history"][0]["stock_after"] == stock(shop, product) < last


# ----- 상품 잇기 -----


def test_same_shown_name_is_linked(shop, files):
    """화면에 보이는 이름이 같으면 저절로 잇고, 처음 보는 상품은 새로 만든다."""
    one = shop.product("텀블러 검정")
    rows = [
        order(1, -1, name="[무료배송] 텀블러", option="색상: 검정"),
        order(2, -1, 3, name="텀블러", option="색상: 흰색"),
        order(3, -1, 5, name="보온병"),
        order(4, -1, name="모두취소", status="취소완료"),
    ]
    seen = files.check(rows)
    assert [(g["name"], g["qty"]) for g in seen["goods"]] == [  # 모두 취소된 상품은 뺀다
        ("[무료배송] 텀블러", 10),
        ("보온병", 5),
        ("텀블러", 3),
    ]
    assert seen["goods_count"] == 3
    items = seen["items"]
    assert [(i["key"], i["name"], i["qty"], i["product_id"]) for i in items] == [
        (0, "[무료배송] 텀블러", 10, one),
        (1, "보온병", 5, None),
        (2, "텀블러", 3, None),
    ]
    assert files.put(rows)["new_products"] == 2
    more = [order(10 + n, -1, n, name=f"상품{n}") for n in range(1, 8)]  # 많으면 5개만 보여 준다
    many = files.check(more)
    assert ([g["qty"] for g in many["goods"]], many["goods_count"]) == ([7, 6, 5, 4, 3], 7)
    found = {(p["name"], p["option_name"]): p for p in shop.get("/api/products")["products"]}
    assert set(found) == {("텀블러 검정", None), ("텀블러", "흰색"), ("보온병", None)}
    fresh = found["보온병", None]
    assert (fresh["stock"], fresh["sales_qty"], fresh["daily_text"]) == (None, None, "하루 5개")
    assert [i.product_id for i in shop.rows(MallItem) if i.name == "모두취소"] == [None]
    assert files.check([*rows, order(5, -1, name="보온병")])["items"] == []  # 두 번 묻지 않는다


def test_new_option_goes_under_same_name(shop, files):
    """같은 이름의 상품이 있으면 그 아래 옵션으로 넣고, 이름만 다른 같은 상품을 둘 만들지 않는다."""
    shop.product("텀블러", option_name="검정")
    rows = [
        order(1, -1, name="텀블러", option="흰색"),
        order(2, -1, name="[당일발송] 텀블러", option="색상: 흰색"),
    ]
    assert files.put(rows)["new_products"] == 1
    assert len(shop.rows(ProductGroup)) == 1
    white = [p for p in shop.get("/api/products")["products"] if p["option_name"] == "흰색"]
    assert [p["daily_text"] for p in white] == ["하루 20개"]


def test_renamed_item_keeps_order_numbers(shop, files, counted):
    """주문번호뿐인 파일에서 이름이 바뀐 상품을 같은 상품에 이으면 같은 주문을 두 번 세지 않는다."""
    product = counted(-3, 30, daily=0)
    files.put([order(1, -1)], "coupang")
    done = files.put([order(1, -1, name="새 이름")], "coupang", links={"새 이름": product})
    assert (done["file_id"], done["counts"]["same"]) == (None, 1)
    done = files.put(
        [order(1, -1, name="새 이름"), order(2, -1, 5, "새 이름")],
        "coupang",
        links={"새 이름": product},
    )
    assert (done["counts"]["same"], done["counts"]["new"], done["new_products"]) == (1, 1, 0)
    assert stock(shop, product) == 15
    first, second = shop.rows(MallItem)
    assert (first.same_as_id, second.same_as_id) == (None, first.id)


def test_one_order_with_many_items(shop, files, counted):
    """주문번호 하나에 상품이 여럿이면 따로 세고, 같은 상품이 두 줄이면 더한다."""
    product = counted(-3, 30, daily=0)
    rows = [order(1, -1, 2), order(1, -1, 3), order(1, -1, 4, "다른 컵")]
    done = files.put(rows, "coupang")
    assert (done["counts"]["new"], stock(shop, product)) == (2, 25)
    files.undo(done)
    done = files.put(rows[:2])  # 상품주문번호는 한 줄에 하나라 같은 번호면 작은 쪽 하나다
    assert (done["counts"]["new"], stock(shop, product)) == (1, 28)


def test_undo_removes_only_what_the_file_made(shop, files):
    """되돌리면 파일로만 생긴 상품은 지우고, 센 재고나 적은 값이 있는 상품은 남긴다."""
    mine = shop.product()
    names = ("텀블러", "센 컵", "거래처 컵", "그냥 컵")
    done = files.put([order(n, -1, name=name) for n, name in enumerate(names)])
    ids = {p["name"]: p["id"] for p in shop.get("/api/products")["products"]}
    shop.count(ids["센 컵"], 7)
    shop.patch(f"/api/products/{ids['거래처 컵']}", {"supplier_id": shop.supplier()})
    files.undo(done)
    assert {p.id for p in shop.rows(Product)} == {mine, ids["센 컵"], ids["거래처 컵"]}
    assert "그냥 컵" not in [group.name for group in shop.rows(ProductGroup)]
    assert stock(shop, ids["센 컵"]) == 7
    assert {item.product_id for item in shop.rows(MallItem)} == {None}
    assert shop.read(mine)["places"] == []


def test_learning_stops_with_a_file(shop, files, set_day):
    """판매 기록이 있는 상품은 센 재고를 보고 판매량을 묻지 않는다."""
    product = shop.product(stock=50)
    set_day(5)
    shop.count(product, 30)
    assert shop.get(f"/api/products/{product}/question")["question"]["kind"] == "sales"
    done = files.put([order(1, 4, 1)])
    assert shop.get(f"/api/products/{product}/question") == {"question": None}
    files.undo(done)
    assert shop.get(f"/api/products/{product}/question")["question"] is not None


# ----- 칸과 상태 -----


def test_columns_are_remembered(shop, files):
    """맞다고 한 칸은 기억하고, 못 찾은 칸은 화면에서 고른다."""
    head = ["주문번호", "물건", "옵션", "수량", "주문일", "진행상태"]
    seen = files.check([order(1, -1)], head=head)
    assert (seen["picked"]["product"], seen["confirmed"]) == (None, False)
    assert {seen[name] for name in ("period", "counts", "items", "seen")} == {None}
    columns = seen["picked"] | {"product": "물건"}
    done = files.put([order(1, -1)], head=head, columns=columns)
    seen = files.check([order(2, -1)], head=head)
    assert (seen["picked"], seen["confirmed"]) == (columns, True)
    files.undo(done)
    assert files.check([order(2, -1)], head=head)["picked"]["product"] is None  # 함께 잊는다


def test_order_column_must_not_change(shop, files):
    """주문번호 칸이 바뀌면 같은 주문을 못 알아보므로 막는다."""
    done = files.put([order(1, -1)])
    head = ["주문번호", *SMART[1:]]
    assert files.check([order(1, -1)], head=head, status=409)["code"] == "ORDER_COLUMN_CHANGED"
    files.undo(done)
    assert files.check([order(1, -1)], head=head)["counts"]["new"] == 1


def test_wrong_column_gives_the_columns(shop, files):
    """틀린 칸을 알릴 때 다시 고를 수 있게 칸 목록도 준다. 구매자 칸은 고를 수 없다."""
    columns = files.check([order(1, -1)])["picked"] | {"qty": "연락처"}
    error = files.check([order(1, -1)], columns=columns, status=422)
    assert (error["code"], error["details"]["field"]) == ("WRONG_COLUMN", "qty")
    assert error["details"]["picked"] == columns
    assert {"name": "연락처", "private": True} in error["details"]["columns"]


def test_unknown_status_is_asked_once(shop, files, thirty):
    """처음 보는 상태는 묻고, 답은 쇼핑몰마다 기억하고, 파일을 되돌리면 잊는다."""
    rows = [order(1, -1, 4, status="특별처리"), order(2, -1, 6, status="특별처리")]
    seen = files.check(rows)
    assert seen["asks"] == [{"text": "특별처리", "count": 2}]
    ready = files.ready(rows)
    assert shop.post("/api/sales/files", ready, 422)["code"] == "STATUS_UNANSWERED"
    answers = {"특별처리": "cancelled", "없는글자": "sold"}
    seen = files.check(rows, statuses=answers)
    assert (seen["asks"], seen["counts"]["cancelled"], seen["counts"]["unknown"]) == ([], 2, 0)
    done = files.put(rows, statuses=answers)
    assert stock(shop, thirty) == 30
    assert shop.rows(SalesFile)[0].statuses == {"특별처리": "cancelled"}  # 이 파일에 쓴 답만 남긴다
    more = [order(3, -1, status="특별처리")]
    assert files.check(more)["asks"] == []  # 다시 묻지 않는다
    assert files.check(more, "coupang")["asks"] != []  # 다른 쇼핑몰은 따로 묻는다
    files.undo(done)
    assert files.check(more)["asks"] != []


def test_five_statuses_are_asked(shop, files):
    """많이 나온 것부터 5개만 묻고 나머지는 팔린 것으로 센다."""
    rows = [
        order(f"{word}{n}", -1, status=word * 2)
        for size, word in enumerate("가나다라마바", 1)
        for n in range(size)
    ]
    asks = files.check(rows)["asks"]
    assert [(a["text"], a["count"]) for a in asks] == [
        ("바바", 6),
        ("마마", 5),
        ("라라", 4),
        ("다다", 3),
        ("나나", 2),
    ]
    seen = files.check(rows, statuses={a["text"]: "sold" for a in asks})
    assert (seen["asks"], seen["counts"]["unknown"], seen["counts"]["new"]) == ([], 1, 21)


def test_unreadable_day_is_missing(shop, files, counted):
    """못 읽은 줄이 있는 날은 자료 없음으로 둔다."""
    product = counted(-3, 30, daily=5)
    done = files.put([order(1, -2, 1), order(2, -1, 1), order(3, -1, "x")])
    assert done["counts"]["unreadable"] == 1
    assert shop.rows(SalesFile)[0].missing == [day(-1)]
    assert stock(shop, product) == 30 - 1 - 5 - 5  # 어제와 오늘은 답한 5개로 어림한다


# ----- 한 번만, 다른 사업장, 이력 -----


def test_changed_after_check(shop, files):
    """확인한 뒤에 다른 파일을 넣었으면 다시 확인하게 한다."""
    ready = files.ready([order(1, -1)])
    files.put([order(1, -1), order(2, -1)])
    assert shop.post("/api/sales/files", ready, 409)["code"] == "FILE_CHANGED"
    assert len(shop.rows(SalesFile)) == 1


def test_same_request_twice(shop, files):
    """같은 요청 번호면 처음 답을 돌려주고 한 번만 넣는다."""
    ready, key = files.ready([order(1, -1)]), str(uuid4())
    first = shop.post("/api/sales/files", ready, key=key)
    assert shop.post("/api/sales/files", ready, key=key) == first
    other = ready | {"data": files.body([order(2, -1)])["data"]}
    assert shop.post("/api/sales/files", other, 422, key)["code"] == "IDEMPOTENCY_KEY_REUSED"
    assert len(shop.rows(SalesFile)) == 1


def test_two_devices_at_once(open_shop):
    """휴대폰과 PC에서 같은 파일을 함께 넣어도 한 번만 들어간다."""
    phone, pc = open_shop(1), open_shop(1)
    for n in range(5):
        ready = Files(phone).ready([order(n, -1), order("같은", -2)])

        def put(device: Shop, body=ready) -> Callable:
            """넣기를 누르는 일."""
            headers = {"Idempotency-Key": str(uuid4())}
            return lambda: device.http.post("/api/sales/files", json=body, headers=headers)

        answers = together(put(phone), put(pc))
        assert sorted(a.status_code for a in answers) == [200, 409]
        late = next(a for a in answers if a.status_code == 409)
        assert late.json()["error"]["code"] == "FILE_CHANGED"
        assert len(phone.rows(SalesFile)) == n + 1
    assert len(phone.rows(Product)) == 1


def test_order_keys_differ_by_workspace(open_shop):
    """같은 파일이라도 사업장마다 식별값이 다르다. 비밀 값은 주소로 나가지 않는다."""
    a, b = open_shop(1), open_shop(2)
    for shop in (a, b):
        Files(shop).put([order(1, -1)])
    first, second = a.rows(SalesLine)
    assert first.order_key != second.order_key
    key = a.db.scalar(text(f"SELECT sales_key FROM workspaces WHERE id = {a.me.workspace_id}"))
    assert len(key) == 64
    for path in ("/api/me", "/api/sales", "/api/products", "/api/today"):
        assert key not in str(a.get(path))
    assert a.get("/api/sales")["files"][0]["id"] == 1
    assert len(a.get("/api/sales")["files"]) == 1  # 남의 파일은 안 보인다


@pytest.mark.parametrize("model", [SalesFile, SalesFileUndo, SalesLine])
def test_history_cannot_change(shop, files, model):
    """판매 이력은 고칠 수 없고, 지우기는 탈퇴한 사업장만 된다."""
    files.undo(files.put([order(1, -1)]))
    table = model.__tablename__
    for sql in (
        f"UPDATE {table} SET workspace_id = workspace_id",
        f"DELETE FROM {table}",
        f"TRUNCATE {table} CASCADE",
    ):
        with pytest.raises(ProgrammingError, match="이력은 고치거나 지울 수 없어요"):
            shop.db.execute(text(sql))
        shop.db.rollback()


# ----- 구매자 정보와 크기 -----


def test_buyer_never_leaks(shop, files, caplog):
    """구매자 정보와 주문번호가 답, 서버 기록, 모든 표의 모든 칸 어디에도 없다."""
    caplog.set_level(logging.DEBUG)
    name, phone, address, number = "비밀구매자", "010-0000-8888", "비밀주소 1", "비밀번호77"
    hidden = (name, phone, address, number)
    head = [*SMART, "비고"]  # 구매자 칸으로 알아보지 못하는 이름의 칸에도 주소가 들었다
    good = [[number, "텀블러", "", 2, day(-1), "배송완료", name, phone, address]]
    answers = []

    def call(path: str, body=None) -> dict:
        """부르고 답을 모은다."""
        headers = {"Idempotency-Key": str(uuid4())}
        response = shop.http.post(path, json=body, headers=headers)
        answers.append(response.text)
        return response.json()

    def body(rows, **values) -> dict:
        """이름을 지은 칸으로 만든 파일."""
        return files.body(rows, **values) if "head" in values else files.body(rows, head=head)

    seen = call("/api/sales/check", body(good))
    ready = body(good) | {"columns": seen["picked"], "seen": seen["seen"], "sells_on": []}
    done = call("/api/sales/files", ready)
    assert done["file_id"] == 1
    call("/api/sales/files/1/undo")
    call("/api/sales/files", ready)  # 다시 넣는다

    codes = []
    locked = b"\xd0\xcf\x11\xe0" + "EncryptedPackage".encode("utf-16-le") + name.encode()
    odd = [good[0][:5] + [phone] + good[0][6:]]  # 상태 칸에 전화번호가 들었다
    unknown = call("/api/sales/check", body(odd))
    assert (unknown["asks"], unknown["counts"]["unknown"]) == ([], 1)
    for bad in (
        body(good) | {"data": base64.b64encode(locked).decode()},
        body(good) | {"data": base64.b64encode(b"PK\x03\x04" + name.encode()).decode()},
        body(good) | {"data": name},
        body(good, head=good[0]),
        body([[number, phone, "", 2, day(-1), "", name, phone, address]]),
        body(good) | {"columns": seen["picked"] | {"product": "수취인명"}},
        body(good) | {"statuses": {"특별처리": name}},
    ):
        codes.append(call("/api/sales/check", bad)["error"]["code"])
    assert codes == [
        "FILE_LOCKED",
        "FILE_UNREADABLE",
        "FILE_UNREADABLE",
        "NO_HEADER",
        "WRONG_COLUMN",
        "WRONG_COLUMN",
        "VALIDATION_ERROR",
    ]

    texts = [*answers, caplog.text]
    for path in ("/api/sales", "/api/products", "/api/today", "/api/history"):
        texts.append(str(shop.get(path)))
    for table in Base.metadata.sorted_tables:  # request_keys까지 모든 표
        texts += [str(tuple(row)) for row in shop.db.execute(table.select())]
    for secret in hidden:
        assert not any(secret in one for one in texts), secret


def test_large_requests_are_refused(shop):
    """8MB가 넘는 요청과, 크기를 알리지 않고 나눠 보내는 판매 파일은 읽지 않고 막는다."""
    big = shop.http.post("/api/sales/check", content=b"0" * 8_000_001)
    assert (big.status_code, big.json()["error"]["code"]) == (413, "FILE_TOO_LARGE")
    parts = shop.http.post("/api/sales/check", content=iter([b"{}"]))  # 길이 없이 보낸다
    assert parts.status_code == 413
    assert shop.http.post("/api/sales/check", content=b"{}").status_code == 422


def test_reads_do_not_grow(shop, files):
    """상품이 3개든 200개든 판매 파일이 있을 때 DB에 묻는 횟수가 같다."""
    seen = []

    def note(conn, cursor, statement, *_) -> None:
        """문장을 하나씩 모은다."""
        seen.append(statement)

    def measure() -> int:
        """상품 목록을 열 때의 횟수."""
        seen.clear()
        shop.get("/api/products")
        return len(seen)

    files.put([order(n, -1, name=f"상품{n}") for n in range(3)])
    event.listen(engine, "before_cursor_execute", note)
    try:
        small = measure()
        files.put([order(n, -1, name=f"상품{n}") for n in range(200)])
        assert len(shop.get("/api/products")["products"]) == 200
        assert measure() == small
    finally:
        event.remove(engine, "before_cursor_execute", note)


def test_shop_without_files_is_the_same(shop, files, counted):
    """판다고 답했어도 파일과 이어지지 않은 상품은 답한 값으로만 계산한다."""
    product = counted(-3, 100, daily=10, name="파일에 없는 상품")
    before = shop.read(product)
    done = files.put([order(1, -1)], sells=["smartstore", "coupang", "other"])
    assert done["changed"] == []
    assert shop.read(product) == before
    assert date.fromisoformat(before["stock"]["as_of"]) == date.fromisoformat(day(-3))
