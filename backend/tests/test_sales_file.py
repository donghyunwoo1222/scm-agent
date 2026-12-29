"""판매 파일 읽기. 파일은 모두 여기에서 만든 가짜 자료다."""

import logging  # 서버 기록
import traceback  # 오류가 난 자리를 글로 바꾸는 도구
from datetime import date, datetime, time, timedelta  # 날짜와 시각
from io import BytesIO  # 메모리에 있는 자료를 파일처럼 다루는 도구
from zipfile import ZIP_DEFLATED, ZipFile  # xlsx의 속을 바꾸는 도구

import pytest  # 테스트 도구
from openpyxl import Workbook  # 엑셀 파일을 만드는 도구

from app import sales_file  # 제한 값을 바꿔 끼울 때 쓴다
from app.errors import AppError  # 업무 오류
from app.sales_file import Column, Line, Picked, open_table, pick_columns, read_rows  # 시험할 것
from tests.calc.helpers import TODAY  # 고정한 오늘 (2026-12-28)

HEAD = ["상품주문번호", "상품명", "옵션정보", "수량", "주문일시", "주문상태", "수취인명", "연락처"]
NAME, PHONE = "가짜구매자", "010-0000-1234"  # 만든 구매자 정보
ORDER = "2026122700000011"  # 만든 주문번호
DAY = date(2026, 12, 27)  # 어제


def row(order=ORDER, product="텀블러", option="검정", qty=2, day="2026-12-27", status="배송완료"):
    """주문 줄 하나. 다른 칸만 적는다."""
    return [order, product, option, qty, day, status, NAME, PHONE]


def xlsx(*rows) -> bytes:
    """줄 목록으로 엑셀 파일을 만든다."""
    book, out = Workbook(), BytesIO()
    for cells in rows:
        book.active.append(cells)
    book.save(out)
    return out.getvalue()


def rezip(data: bytes, change) -> bytes:
    """엑셀 파일 안 첫 시트의 글을 바꾼다."""
    out = BytesIO()
    with ZipFile(BytesIO(data)) as old, ZipFile(out, "w", ZIP_DEFLATED) as new:
        for name in old.namelist():
            part = old.read(name)
            new.writestr(name, change(part) if name.endswith("sheet1.xml") else part)
    return out.getvalue()


def csv_file(*rows, encoding="utf-8-sig") -> bytes:
    """줄 목록으로 csv 파일을 만든다."""
    return "\r\n".join(",".join(map(str, cells)) for cells in rows).encode(encoding)


def read(*rows, head=HEAD):
    """엑셀로 만들어 저절로 고른 칸으로 읽는다."""
    table = open_table(xlsx(head, *rows))
    return read_rows(table, pick_columns(table.columns), TODAY)


def code_of(call, *args) -> str:
    """부르면 나는 오류의 코드."""
    with pytest.raises(AppError) as caught:
        call(*args)
    return caught.value.code


# ----- 파일 열기 -----


@pytest.mark.parametrize(
    "data",
    [
        xlsx(HEAD, row()),
        csv_file(HEAD, row()),
        csv_file(HEAD, row(), encoding="cp949"),
        csv_file(HEAD, row(order=f'="{ORDER}"')),  # 긴 번호를 지키는 모양
        xlsx(["12월 주문 내역"], [], HEAD, [], row()),  # 칸 이름이 둘째 줄이고 빈 줄이 있다
        rezip(  # 표 크기가 A1로 잘못 적힌 파일
            xlsx(HEAD, row()), lambda part: part.replace(b'ref="A1:H2"', b'ref="A1"', 1)
        ),
    ],
    ids=["xlsx", "utf8", "cp949", "quoted", "second_row", "a1"],
)
def test_same_line_from_every_file(data):
    """어떤 모양이든 같은 줄이 나온다."""
    table = open_table(data)
    result = read_rows(table, pick_columns(table.columns), TODAY)
    assert result.lines == [Line(ORDER, "텀블러", "검정", DAY, None, 2, 0, 0)]
    assert result.per_item
    assert result[2:6] == (0, frozenset(), 0, 0)  # 못 읽은 줄, 모르는 상태, 안 산 줄이 없다
    assert not result.asks  # 물을 상태도 없다


def test_a1_file_is_really_wrong():
    """위 시험의 A1 파일이 정말 잘못된 파일인지 확인한다."""
    seen = []
    rezip(xlsx(HEAD, row()), lambda part: seen.append(part) or part)
    assert seen[0].count(b'ref="A1:H2"') == 1


@pytest.mark.parametrize(
    ("data", "code"),
    [
        (b"\xd0\xcf\x11\xe0" + "EncryptedPackage".encode("utf-16-le"), "FILE_LOCKED"),
        (b"\xd0\xcf\x11\xe0" + b"\0" * 100, "FILE_OLD"),
        (b"\xef\xbb\xbf\r\n <html><table></table></html>", "FILE_OLD"),
        (b"PK\x03\x04broken", "FILE_UNREADABLE"),
        (b"\xff\xfe\x00\x01", "FILE_UNREADABLE"),  # 글자로 읽히지 않는다
        (b"a,b\0", "FILE_UNREADABLE"),
        (csv_file(HEAD, row()) + b'\r\n"', "FILE_UNREADABLE"),  # 닫지 않은 따옴표
        (b"", "NO_HEADER"),
        (csv_file(row(), row()), "NO_HEADER"),
        (csv_file(row(order="A-1", day="12/27")), "NO_HEADER"),  # 전화번호가 있으면 이름이 아니다
        (b"0" * 5_000_001, "FILE_TOO_LARGE"),
    ],
)
def test_bad_files(data, code):
    """못 읽는 파일은 이유마다 다른 코드로 거절한다."""
    assert code_of(open_table, data) == code


def test_unzipped_size_is_checked_first(monkeypatch):
    """풀면 60MB가 넘거나 안에 파일이 너무 많으면 엑셀로 열기 전에 막는다."""
    monkeypatch.setattr(sales_file, "load_workbook", lambda *a, **k: pytest.fail("열었다"))
    out = BytesIO()
    with ZipFile(out, "w", ZIP_DEFLATED) as bomb:
        for n in range(2):  # 하나씩은 60MB보다 작다
            bomb.writestr(f"{n}.xml", b"0" * 31_000_000)
    assert len(out.getvalue()) < 100_000
    assert code_of(open_table, out.getvalue()) == "FILE_TOO_LARGE"

    out = BytesIO()
    with ZipFile(out, "w") as many:
        for n in range(1_001):
            many.writestr(str(n), b"")
    assert code_of(open_table, out.getvalue()) == "FILE_TOO_LARGE"


def test_row_limits():
    """주문 10,000줄까지 읽고, 하나라도 넘으면 자르지 않고 거절한다. 빈 줄은 200,000줄까지다."""
    assert len(open_table(csv_file(HEAD, *[row()] * 10_000)).rows) == 10_000
    assert code_of(open_table, csv_file(HEAD, *[row()] * 10_001)) == "TOO_MANY_ROWS"
    assert code_of(open_table, csv_file(HEAD) + b"\r\n" * 200_001) == "TOO_MANY_ROWS"


# ----- 칸 고르기 -----


def test_pick_columns():
    """앞에 적은 말이 먼저고, 비슷하지만 다른 칸은 고르지 않는다."""
    names = [
        "묶음배송번호", "주문번호", "발송기한", "주문일", "등록상품명", "등록옵션명",
        "노출상품명(옵션명)", "옵션ID", "구매수(수량)", "취소수량", "배송상태",
    ]  # fmt: skip
    picked = pick_columns([Column(name, False) for name in names])
    assert picked == Picked("주문번호", "등록상품명", "등록옵션명", "구매수(수량)", "주문일", ())
    assert pick_columns([Column("발송일", False)]) == Picked(None, None, None, None, None, ())


def test_unknown_names_and_duplicates():
    """모르는 이름뿐이어도 칸 이름 줄을 찾고, 같은 이름은 번호를 붙인다."""
    table = open_table(csv_file(["판매처", "물건", "개 수", "개 수", "", "비고"], ["가", "나", 1]))
    assert [c.name for c in table.columns] == ["판매처", "물건", "개 수", "개 수 (2)", "비고"]
    assert table.rows == [("가", "나", "1", None, None)]  # 짧은 줄은 빈칸으로 채운다


def test_private_columns():
    """구매자 칸은 이름만 남고, 어느 칸으로도 고를 수 없다."""
    table = open_table(xlsx(HEAD, row()))
    assert [c.name for c in table.columns if c.private] == ["수취인명", "연락처"]
    assert table.rows == [(ORDER, "텀블러", "검정", 2, "2026-12-27", "배송완료", None, None)]
    picked = pick_columns(table.columns)
    for kind in Picked._fields:
        wrong = picked._replace(**{kind: ("수취인명",) if kind == "status" else "수취인명"})
        with pytest.raises(AppError) as caught:
            read_rows(table, wrong, TODAY)
        assert (caught.value.code, caught.value.details) == ("WRONG_COLUMN", {"field": kind})


@pytest.mark.parametrize(
    "name",
    ["구매자명", "주문자 ID", "수취인\n연락처", "휴대_폰", "배송지 주소", "E-Mail", "배송메세지",
     "받는 분", "개인통관고유부호", "운송장번호", "아주 긴 이름" * 10 + "전화",
     "성 명", "고객명", "이름", "(이름)", "배송지", "배송 주소", "기본 배송지(도로명)"],
)  # fmt: skip
def test_private_names(name):
    """띄어쓰기, 줄바꿈, 긴 이름이어도 구매자 칸을 알아본다."""
    assert open_table(xlsx([*HEAD[:6], name], row()[:7])).columns[6].private


@pytest.mark.parametrize(
    "name", ["배송상태", "배송완료일", "배송방법", "배송지연 여부", "배송지시일", "상품이름"]
)
def test_not_private_names(name):
    """배송이나 이름이라는 말만 든 칸은 구매자 칸이 아니다."""
    assert not open_table(xlsx([*HEAD[:6], name], row()[:7])).columns[6].private


# ----- 값 읽기 -----


@pytest.mark.parametrize(
    ("value", "day", "at"),
    [
        (datetime(2026, 12, 27), DAY, None),  # noqa: DTZ001  엑셀의 날짜 칸
        (datetime(2026, 12, 27, 14, 3, 21), DAY, time(14, 3, 21)),  # noqa: DTZ001
        ("2026-12-27", DAY, None),
        ("2026.12.27", DAY, None),
        ("2026/12/27 9:03", DAY, time(9, 3)),
        ("2026-12-27 14:03:21.0", DAY, time(14, 3, 21)),
        ("20261227", DAY, None),
        (20261227, DAY, None),
        ("2026-12-28", TODAY, None),  # 오늘까지는 읽는다
        (str(TODAY - timedelta(days=365)), TODAY - timedelta(days=365), None),
    ],
)
def test_dates(value, day, at):
    """받는 날짜 모양."""
    line = read(row(day=value)).lines[0]
    assert (line.sold_on, line.sold_at) == (day, at)


@pytest.mark.parametrize("value", [
    "2026-12-29", str(TODAY - timedelta(days=366)), "2026-13-01", "2026-12-27 25:00",
    "2026-12.27", "2026127", "어제", None,
])  # fmt: skip
def test_unreadable_dates(value):
    """미래, 1년보다 앞, 없는 날짜는 못 읽은 줄이고 어느 날인지도 모른다."""
    result = read(row(), row(day=value))
    assert (len(result.lines), result.unreadable, result.unreadable_on) == (1, 1, frozenset())


@pytest.mark.parametrize(
    ("value", "qty"),
    [(1, 1), (2.0, 2), ("1,200", 1200), ("1,000,000", 1_000_000), (" 3 ", 3)],
)
def test_quantities(value, qty):
    """받는 수량 모양."""
    assert read(row(qty=value)).lines[0].sold_qty == qty


@pytest.mark.parametrize("value", [0, -1, 1.5, "1,5", "1,000,001", "9" * 5000, "두 개", None])
def test_unreadable_quantities(value):
    """이상한 수량은 0으로 채우지 않는다. 그날은 자료가 모자란 날로 알린다."""
    result = read(row(), row(qty=value, day="2026-12-20"))
    assert (len(result.lines), result.unreadable) == (1, 1)
    assert result.unreadable_on == {date(2026, 12, 20)}


def test_order_number_and_product():
    """숫자 칸의 번호는 글자로 바꾼다. 비었거나 100자가 넘는 번호와 빈 상품은 못 읽은 줄이다."""
    good = [row(order=123.0), row(order="가" * 100), row(order=" A-1 ")]
    bad = [row(order=None), row(order="가" * 101), row(product=" ")]
    result = read(*good, *bad)
    assert [line.order_no for line in result.lines] == ["123", "가" * 100, "A-1"]
    assert result.unreadable == 3


@pytest.mark.parametrize(
    "orders",
    [
        [2026122812345670, 2026122812345680],  # N110: 두 개가 모두 0으로 끝난다
        [2026122812345670.0, 2026122812345670.0],  # 다른 주문이 같은 번호가 됐다
        [2.02612281234567e18],  # 소수 칸이 지킬 수 없는 긴 번호
        ["2.02612E+15", "A-1"],
    ],
)
def test_n110_broken_order_numbers(orders):
    """N110: 엑셀이 망가뜨린 번호가 있으면 파일 전체를 거절한다."""
    assert code_of(read, *[row(order=order) for order in orders]) == "ORDER_NO_BROKEN"


@pytest.mark.parametrize(
    "orders",
    [
        [2026122812345670],  # 하나뿐이면 우연히 0으로 끝날 수 있다
        [2026122812345670, 2026122812345671],
        ["2026122812345670", "2026122812345680"],  # 글자 칸은 망가지지 않는다
        [10, 20],
    ],
)
def test_good_order_numbers(orders):
    """멀쩡한 번호는 막지 않는다."""
    assert [r.order_no for r in read(*[row(order=o) for o in orders]).lines] == list(
        map(str, orders)
    )


def test_wrong_columns():
    """상품 칸이 전화번호거나, 절반도 못 읽으면 어느 칸이 틀렸는지 알린다."""
    for rows, kind in (
        ([row(product=PHONE), row(product=1000001234), row()], "product"),
        ([row(option=PHONE), row(option=None)], "option"),
        ([row(), row(qty="x"), row(qty="x")], "qty"),
        ([row(day="x")], "date"),
    ):
        with pytest.raises(AppError) as caught:
            read(*rows)
        assert (caught.value.code, caught.value.details) == ("WRONG_COLUMN", {"field": kind})
    assert read(row(), row(qty="x")).unreadable == 1  # 꼭 절반이면 읽는다


# ----- 상태 글자 -----

SOLD, CANCELLED, RETURNED, EXCHANGED = (2, 0, 0), (0, 0, 0), (2, 2, 0), (2, 0, 2)


def amounts(result) -> list[tuple]:
    """줄마다 (팔린 수, 반품 수, 교환 수)."""
    return [line[5:] for line in result.lines]


@pytest.mark.parametrize(
    ("words", "want"),
    [
        ("취소철회 반품거부 교환거절 취소불가 취소요청 반품신청 교환접수 반품진행", SOLD),
        ("취소처리중 교환대기 반품보류 취소예정 반품수거중 교환(요청)", SOLD),
        ("취소 취소완료 주문취소 미입금취소", CANCELLED),
        ("반품 반품완료", RETURNED),
        ("교환 교환완료", EXCHANGED),
        ("결제완료 신규주문 발주확인 상품준비중 배송중 배송완료 출고완료", SOLD),
        ("구매확정 수취확인 주문확인 결제완료(배송대기)", SOLD),
    ],
)
def test_status_words(words, want):
    """아는 상태 글자. 요청은 아직 확정이 아니므로 팔린 것이다."""
    for word in words.split():
        result = read(row(status=word))
        assert (amounts(result), result.unknown, result.unpaid) == ([want], 0, 0), word
    spaced = read(row(status=" ".join(words.split()[0])))  # 글자 사이에 빈칸이 있어도 같다
    assert amounts(spaced) == [want]


def test_unpaid_is_only_counted():
    """아직 안 산 줄은 개수만 센다."""
    words = ["입금대기", "입금확인대기", "입금전", "결제대기", "결제예정", "미입금", "미결제"]
    result = read(*[row(status=word) for word in words])
    assert (result.lines, result.unpaid, result.unreadable) == ([], 7, 0)


def test_unknown_status(monkeypatch):
    """모르는 상태와 빈칸은 팔린 것으로 세고 개수를 알린다. 판단은 값 하나로 바꾼다."""
    rows = [row(status="별나라"), row(status=None), row()]
    result = read(*rows)
    assert (amounts(result), result.unknown) == ([SOLD] * 3, 2)
    monkeypatch.setattr(sales_file, "UNKNOWN_AS", "cancelled")
    assert amounts(read(*rows)) == [CANCELLED, CANCELLED, SOLD]


def test_unknown_status_is_asked():
    """처음 보는 상태는 글자와 줄 수를 알리고, 답한 뜻으로 읽는다."""
    rows = [row(status="특별처리"), row(status="특별처리"), row(status="별나라"), row()]
    assert read(*rows).asks == {"특별처리": 2, "별나라": 1}
    table = open_table(xlsx(HEAD, *rows))
    answers = {"특별처리": "cancelled", "별나라": "sold", "없는글자": "cancelled"}
    result = read_rows(table, pick_columns(table.columns), TODAY, answers)
    assert (amounts(result), result.unknown) == ([CANCELLED, CANCELLED, SOLD, SOLD], 0)
    assert result.asks == {"특별처리": 2, "별나라": 1}  # 답한 뒤에도 무엇을 물었는지 안다


@pytest.mark.parametrize("text", ["010-0000-1234", "가" * 21, None, "1차 확인"])
def test_status_not_shown(text):
    """전화번호일 수 있는 글자와 긴 글자, 빈칸은 묻지 않고 개수만 센다."""
    result = read(row(status=text))
    assert (result.asks, result.unknown, amounts(result)) == ({}, 1, [SOLD])


def test_other_column_is_never_asked():
    """이름에 "상태"가 없는 칸을 상태로 고르면 그 칸의 글자는 묻지 않는다."""
    table = open_table(xlsx([*HEAD, "비고"], [*row(), NAME]))
    picked = pick_columns(table.columns)._replace(status=("비고",))
    result = read_rows(table, picked, TODAY)
    assert (result.asks, result.unknown) == ({}, 1)


def test_asked_with_other_status_columns():
    """팔림과 모르는 글자가 함께 있으면 묻고, 취소·반품·교환·안 산 것이 있으면 묻지 않는다."""
    head = [*HEAD, "클레임상태"]
    for known, asks in (
        ("배송완료", {"별나라": 1}),
        ("취소요청", {"별나라": 1}),
        ("취소완료", {}),
        ("반품완료", {}),
        ("교환완료", {}),
        ("미입금", {}),
    ):
        assert read([*row(status=known), "별나라"], head=head).asks == asks, known
    table = open_table(xlsx(head, [*row(), "별나라"]))
    result = read_rows(table, pick_columns(table.columns), TODAY, {"별나라": "cancelled"})
    assert amounts(result) == [CANCELLED]


def test_cancelled_line_needs_no_quantity():
    """취소한 줄은 수량이 0이거나 비어 있어도 읽는다."""
    result = read(row(status="취소완료", qty=0), row(status="취소완료", qty=None))
    assert (amounts(result), result.unreadable) == ([CANCELLED] * 2, 0)


@pytest.mark.parametrize(
    ("first", "second", "want"),
    [
        ("반품완료", "취소완료", CANCELLED),  # 취소 > 반품 > 교환 > 안 산 것 > 팔림
        ("교환완료", "반품완료", RETURNED),
        ("미입금", "교환완료", EXCHANGED),
        ("배송완료", "반품완료", RETURNED),
        ("배송완료", None, SOLD),
        ("별나라", "배송완료", SOLD),
    ],
)
def test_many_status_columns(first, second, want):
    """상태 칸이 여럿이면 순서와 상관없이 센 뜻 하나를 쓴다."""
    for pair in ((first, second), (second, first)):
        result = read([*row(status=pair[0]), pair[1]], head=[*HEAD, "클레임상태"])
        assert (amounts(result), result.unknown) == ([want], 0)
    assert read([*row(status="배송완료"), "미입금"], head=[*HEAD, "클레임상태"]).unpaid == 1


def test_without_option_and_status():
    """옵션과 상태 칸이 없어도 읽는다. 상태를 모르는 줄로 세지는 않는다."""
    result = read(["A-1", "텀블러", 2, "2026-12-27"], head=["주문번호", "상품명", "수량", "결제일"])
    assert result.lines == [Line("A-1", "텀블러", "", DAY, None, 2, 0, 0)]
    assert (result.per_item, result.unknown) == (False, 0)


# ----- 구매자 정보 -----


def test_buyer_values_never_leak(caplog, recwarn):
    """오류의 글과 사슬, 서버 기록, 반환값 어디에도 구매자의 값이 없다."""
    caplog.set_level(logging.DEBUG)
    secret = "777000111222"  # 날짜 모양을 입힌 숫자 칸. 라이브러리가 주의 글에 값을 적는다
    book, out = Workbook(), BytesIO()
    book.active.append(HEAD)
    book.active.append([*row()[:7], int(secret)])
    book.active["H2"].number_format = "yyyy-mm-dd"
    book.save(out)
    table = open_table(out.getvalue())
    result = read_rows(table, pick_columns(table.columns), TODAY)

    good = xlsx(HEAD, row())
    broken = rezip(  # 숫자 칸에 구매자 이름이 든 파일. 라이브러리의 오류 글에 값이 들어간다
        good, lambda part: part.replace(b"<v>2</v>", f"<v>{NAME}</v>".encode())
    )
    texts = [repr(table), str(table.rows), repr(result)]
    for call in (
        lambda: open_table(broken),
        lambda: open_table(csv_file(HEAD, row(), encoding="cp949") + b"\xff"),
        lambda: open_table(csv_file(row())),
        lambda: open_table(b"\xd0\xcf\x11\xe0" + NAME.encode()),
        lambda: read(row(product=PHONE)),
        lambda: read(row(order="1.0E+15", product=NAME)),
        lambda: read(row(qty=NAME, day=PHONE)),
    ):
        with pytest.raises(AppError) as caught:
            call()
        error = caught.value
        # 서버 기록에 남는 글 그대로다. 앞선 오류가 이어져 있으면 그 글도 들어간다
        texts += [error.message, str(error.details), *traceback.format_exception(error)]
    texts += [caplog.text, *(str(w.message) for w in recwarn)]
    for text in texts:
        assert not any(value in text for value in (NAME, PHONE, secret)), text
