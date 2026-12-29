"""쇼핑몰에서 받은 판매 파일을 읽는다: 바이트 → 표 → 주문 줄.

구매자 칸의 값은 표를 열 때 버리고, 반환값과 오류 어디에도 넣지 않는다.
DB와 시계를 모른다. 주문번호를 식별값으로 바꾸는 일과 저장은 부르는 쪽이 한다.
"""

import csv  # 쉼표로 나눈 글자 파일을 읽는 도구
import re  # 글자에서 정해 둔 모양을 찾는 도구
import warnings  # 라이브러리가 내는 주의 글
from collections import Counter  # 종류마다 몇 개인지 세는 도구
from collections.abc import Callable, Iterable, Mapping  # 차례로 꺼낼 수 있는 것, 이름표
from dataclasses import dataclass, field  # 이름 붙은 묶음
from datetime import date, time, timedelta  # 날짜, 시각, 날수
from io import BytesIO, StringIO  # 메모리에 있는 자료를 파일처럼 다루는 도구
from typing import NamedTuple  # 이름 붙은 묶음
from zipfile import ZipFile  # xlsx는 여러 파일을 묶은 zip이다

from openpyxl import load_workbook  # 엑셀 파일을 읽는 도구

from app.errors import AppError  # 업무 오류

MAX_BYTES = 5_000_000  # 파일 크기 [임시]
MAX_UNZIPPED = 60_000_000  # 압축을 푼 크기 [임시]
MAX_PARTS = 1_000  # xlsx 안에 든 파일 수 [임시]
MAX_LINES = 10_000  # 주문 줄 수 [임시]
MAX_RAW_ROWS = 200_000  # 빈 줄까지 센 줄 수 [임시]
MAX_COLUMNS = 200  # 이 뒤의 칸은 읽지 않는다 [임시]
HEAD_ROWS = 20  # 칸 이름 줄은 비어 있지 않은 앞 20줄에서만 찾는다 [임시]
MAX_QTY = 1_000_000  # 한 줄의 수량
OLDEST_DAYS = 365  # 이보다 오래된 주문은 읽지 않는다
UNKNOWN_AS = "sold"  # 답이 없는 모르는 상태를 무엇으로 볼지. "cancelled"면 안 팔린 것이다 [임시]
MAX_ASK_TEXT = 20  # 이보다 긴 상태 글자는 화면에 보여 묻지 않는다

# 칸마다 (찾는 말, 있으면 빼는 말). 찾는 말은 앞에 적은 것이 먼저다 [임시]
RULES = {
    "order": (("상품주문번호", "주문번호"), ("묶음", "배송")),
    "product": (
        ("상품명", "상품이름", "노출상품명", "등록상품명", "품명"),
        ("옵션", "번호", "코드"),
    ),
    "option": (
        ("옵션정보", "옵션명", "등록옵션명", "옵션"),
        ("번호", "코드", "id", "가격", "금액", "상품명"),
    ),
    "qty": (("수량", "구매수"), ("취소", "반품", "교환", "금액", "박스")),
    # 판매한 날은 주문이 들어온 날이다. 발송일은 저절로 고르지 않는다
    "date": (("주문일", "결제일"), ("예정", "기한", "발송", "배송", "취소", "확정")),
}
LABELS = {  # 오류 글에 쓰는 칸 이름
    "order": "주문번호",
    "product": "상품 이름",
    "option": "옵션",
    "qty": "수량",
    "date": "날짜",
    "status": "상태",
    "stock": "재고",
}
# 이 말이 든 칸은 구매자 칸이다. 이름만 보여 주고 값은 버린다
# "배송지연", "배송지시"는 주소가 아니다
PRIVATE = re.compile(
    "구매자|주문자|수취인|수령인|받는|보내는|연락처|전화|휴대|핸드폰|주소|우편|메모|메시지|메세지"
    "|요청사항|아이디|이메일|mail|통관|생년|입금자|예금주|계좌|송장|성명|고객|^이름$"
    "|배송지(?!연|시)"
)
# 상품 이름이 적힌 칸. 이 칸이 있으면 "이름"은 상품 이름이 아니다
GOODS = re.compile("(노출|등록)?(상품|품목|제품|물품)(명|이름)?|품명")
# 상태 글자의 뜻. 위에서부터 견줘 처음 맞는 것이다 [임시, 실제 글자는 모름]
STATUS = (
    (  # 취소요청, 반품수거중처럼 아직 확정 전이면 팔린 것이다. 확정되면 다음 파일에서 바뀐다
        "sold",
        "(?=.*(취소|반품|교환)).*(철회|거부|거절|불가|요청|신청|접수|진행|처리중|대기|보류|예정|중$)",
    ),
    ("cancelled", "취소"),
    ("returned", "반품"),
    ("exchanged", "교환"),
    # 붙어 있을 때만 본다. "결제완료(배송대기)"는 이미 산 것이다
    ("unpaid", "(입금|결제)(확인)?(대기|전|예정)|미입금|미결제"),
    ("sold", "결제완료|신규주문|발주|상품준비|배송|출고|구매확정|수취확인|주문확인"),
)
# 상태 칸이 여럿이면 앞에 있는 뜻이 이긴다
STRONGEST = ("cancelled", "returned", "exchanged", "unpaid", "sold", "unknown")

# 2026-12-27, 2026.12.27, 2026/12/27, 20261227과 그 뒤의 14:03(:21)
WHEN = re.compile(r"(\d{4})([-./]?)(\d\d)\2(\d\d)(?:[ T](\d{1,2}):(\d\d)(?::(\d\d)(?:\.\d+)?)?)?")
QTY = re.compile(r"\d{1,7}|\d{1,3}(,\d{3}){1,2}")  # 1200 또는 1,200
SCIENTIFIC = re.compile(r"\d+(\.\d+)?[eE]\+\d+")  # 엑셀이 줄여 쓴 긴 숫자. 예) 2.02612E+15


class Column(NamedTuple):
    """파일의 칸 하나."""

    name: str  # 화면에 보일 이름
    private: bool  # 구매자 칸인지. 참이면 고를 수 없다


class Picked(NamedTuple):
    """고른 칸의 이름. 못 찾은 칸은 None이다."""

    order: str | None  # 주문번호
    product: str | None  # 상품 이름
    option: str | None  # 옵션. 없어도 된다
    qty: str | None  # 수량
    date: str | None  # 주문한 날
    status: tuple[str, ...]  # 상태. 비었으면 취소한 주문을 뺄 수 없다


@dataclass(frozen=True)
class Table:
    """칸 이름과 그 아래 줄. 고르지 않은 칸의 값도 있으니 저장하거나 기록하지 않는다."""

    columns: list[Column]
    rows: list[tuple] = field(repr=False)  # 칸과 같은 순서의 값. 구매자 칸은 늘 None이다


class Line(NamedTuple):
    """주문 줄 하나."""

    order_no: str  # 주문번호 원문. 식별값으로 바꾼 뒤 버린다
    product: str
    option: str  # 없으면 빈 글자
    sold_on: date  # 주문한 날
    sold_at: time | None  # 주문한 시각(한국 시간). 파일에 없으면 None
    sold_qty: int  # 팔린 수. 취소면 0
    returned_qty: int  # 반품이 끝난 수
    exchanged_qty: int  # 교환이 끝난 수


class SalesRows(NamedTuple):
    """파일에서 읽은 것 모두."""

    lines: list[Line]
    per_item: bool  # 주문번호가 상품마다 다른 "상품주문번호"인지. 식별값을 만들 때 쓴다
    unreadable: int  # 못 읽은 줄 수
    unreadable_on: frozenset[date]  # 못 읽은 줄 가운데 날짜는 읽은 것의 날. 자료 없음으로 둔다
    unknown: int  # 상태 글자를 모르고 답도 없는 줄 수
    unpaid: int  # 아직 안 산 줄 수. lines에는 없다
    asks: Counter[str]  # 물어도 되는 모르는 상태 글자와 줄 수. 이미 답한 글자도 들어 있다


def open_table(
    data: bytes, is_header: Callable[[Iterable[Column]], bool] | None = None
) -> Table:
    """파일을 열어 칸 이름 줄을 찾고 구매자 칸의 값을 버린다.

    is_header는 재고 파일에서 칸 이름 줄을 알아보는 함수다. 재고 파일은 칸이 두 개여도 된다.
    """
    if len(data) > MAX_BYTES:
        raise _too_large()
    if data.startswith(b"\xd0\xcf\x11\xe0"):  # 암호를 건 xlsx이거나 옛 xls다
        if "EncryptedPackage".encode("utf-16-le") in data:
            message = "비밀번호가 걸려 있어요. 엑셀에서 비밀번호를 풀고 다시 올려 주세요"
            raise AppError(422, "FILE_LOCKED", message)
        raise _old_file()
    if data.lstrip(b"\xef\xbb\xbf \t\r\n").startswith(b"<"):  # 이름만 xls인 웹 문서
        raise _old_file()
    try:
        rows = _filled(_xlsx(data) if data.startswith(b"PK") else _csv(data))
    except AppError:  # 우리가 낸 오류는 그대로 보낸다
        raise
    except Exception:  # noqa: BLE001 - 라이브러리의 오류 글에는 전화번호 같은 칸 값이 들 수 있다
        raise AppError(422, "FILE_UNREADABLE", "파일을 읽지 못했어요") from None

    heads = [_columns(row) for row in rows[:HEAD_ROWS]]  # 칸 이름 줄일 수 있는 앞줄
    if is_header:
        heads = [_goods_name(head) for head in heads]
    known = is_header or (lambda columns: _known_kinds(columns) >= 3)
    least = 2 if is_header else 4  # 칸 이름이 적어도 몇 개인지
    found = next((n for n, head in enumerate(heads) if known(head.values())), None)
    if found is None:  # 아는 이름이 모자라면 칸 이름처럼 생긴 줄을 찾는다
        found = next((n for n, head in enumerate(heads) if _looks_like_names(head, least)), None)
    if found is None:  # 첫 줄을 억지로 쓰면 구매자 이름과 전화번호가 화면에 나간다
        raise AppError(422, "NO_HEADER", "칸 이름을 찾지 못했어요")
    if len(rows) - found - 1 > MAX_LINES:
        raise _too_many_rows()

    head = heads[found]
    return Table(
        list(head.values()),
        [
            # csv는 줄마다 칸 수가 다를 수 있다
            tuple(
                None if column.private or at >= len(row) else row[at] for at, column in head.items()
            )
            for row in rows[found + 1 :]
        ],
    )


def find_columns(columns: Iterable[Column], rules: Mapping[str, tuple]) -> dict[str, str | None]:
    """칸 종류마다 이름이 맞는 칸 하나. 구매자 칸은 고르지 않는다."""
    names = [(column.name, _plain(column.name)) for column in columns if not column.private]
    best = {}  # 칸 종류마다 고른 이름
    for kind, (words, banned) in rules.items():
        fits = [
            (rank, plain != word, at, name)  # 앞에 적은 말, 똑같은 이름, 왼쪽 칸이 먼저다
            for at, (name, plain) in enumerate(names)
            if not any(word in plain for word in banned)
            for rank, word in enumerate(words)
            if word in plain
        ]
        best[kind] = min(fits)[-1] if fits else None
    return best


def pick_columns(columns: Iterable[Column]) -> Picked:
    """칸 이름만 보고 어느 칸을 쓸지 고른다."""
    columns = list(columns)
    names = [(column.name, _plain(column.name)) for column in columns if not column.private]
    # 주문 상태는 "배송완료"인데 다른 칸에 "반품완료"가 있을 수 있어 3개까지 함께 본다
    status = [name for name, plain in names if "상태" in plain and "배송" not in plain]
    return Picked(**find_columns(columns, RULES), status=tuple(status[:3]))


def read_rows(
    table: Table, picked: Picked, today: date, answers: Mapping[str, str] | None = None
) -> SalesRows:
    """고른 칸만 읽어 주문 줄로 바꾼다. 오늘보다 뒤이거나 1년이 넘은 날은 못 읽은 줄이다.

    answers는 모르는 상태 글자에 사용자가 답한 뜻이다. 예) {"특별처리": "cancelled"}
    """
    answers = answers or {}
    places = {column.name: at for at, column in enumerate(table.columns) if not column.private}

    def values(kind: str, name: str | None) -> list:
        """칸 하나의 값을 위에서부터 꺼낸다."""
        if name not in places:  # 고르지 않았거나, 파일에 없거나, 구매자 칸이다
            raise wrong_column(kind)
        return [row[places[name]] for row in table.rows]

    orders = values("order", picked.order)
    products = [text_of(value) for value in values("product", picked.product)]
    options = [""] * len(orders)  # 옵션 칸이 없으면 빈 글자다
    if picked.option is not None:
        options = [text_of(value) for value in values("option", picked.option)]
    amounts = values("qty", picked.qty)
    dates = values("date", picked.date)
    states = [values("status", name) for name in picked.status]
    # 칸을 잘못 골라도 구매자 정보를 묻지 않게, 이름에 "상태"가 든 칸의 글자만 묻는다
    may_ask = ["상태" in name for name in picked.status]

    for kind, texts in (("product", products), ("option", options)):
        if is_phones(texts):  # 구매자 칸을 잘못 고른 것이다
            raise wrong_column(kind)
    if _is_broken(orders):
        message = "주문번호가 바뀐 파일이에요. 쇼핑몰에서 받은 그대로 올려 주세요"
        raise AppError(422, "ORDER_NO_BROKEN", message)

    lines, unreadable_on, wrong = [], set(), Counter()  # 읽은 줄, 못 읽은 날, 틀린 칸
    asks: Counter[str] = Counter()  # 물어도 되는 모르는 상태 글자
    unreadable = unknown = unpaid = 0
    for at, product in enumerate(products):
        texts = [text_of(state[at]) for state in states]
        found = [_status(_plain(text)) for text in texts]
        new = []  # 물어도 되는 모르는 글자
        if {"sold", "unknown"}.issuperset(found):  # 취소나 반품이 있으면 그것이 이겨 묻지 않는다
            new = [
                text
                for text, kind, ok in zip(texts, found, may_ask, strict=True)
                if kind == "unknown" and ok and _can_ask(text)
            ]
            found += [answers[text] for text in new if text in answers]
        status = min(found, key=STRONGEST.index, default="sold")  # 상태 칸이 없으면 팔린 것
        if status == "unpaid":  # 0으로 저장하면 나중에 결제해도 0으로 남아 개수만 센다
            unpaid += 1
            continue
        order_no = text_of(orders[at])
        sold_on, sold_at = _when(text_of(dates[at]), today)
        # 취소한 줄은 수량이 0이거나 비어 있어도 팔린 수가 0이다
        qty = 0 if status == "cancelled" else _qty(text_of(amounts[at]))
        checks = {
            "order": 0 < len(order_no) <= 100,
            "product": product != "",
            "qty": qty is not None,
            "date": sold_on is not None,
        }
        if not all(checks.values()):
            unreadable += 1
            wrong.update(kind for kind, ok in checks.items() if not ok)
            if sold_on:  # 날짜를 읽었으면 그날 판매가 모자란 것을 안다
                unreadable_on.add(sold_on)
            continue
        asks.update(set(new))  # 한 줄에 같은 글자가 두 번 있어도 한 건이다
        if status == "unknown":
            unknown += 1
            status = UNKNOWN_AS
        lines.append(
            Line(
                order_no,
                product,
                options[at],
                sold_on,
                sold_at,
                0 if status == "cancelled" else qty,
                qty if status == "returned" else 0,
                qty if status == "exchanged" else 0,
            )
        )
    if unreadable > len(lines) + unpaid:  # 절반도 못 읽었으면 가장 많이 틀린 칸을 알린다
        raise wrong_column(wrong.most_common(1)[0][0])
    per_item = "상품주문번호" in _plain(picked.order)
    return SalesRows(lines, per_item, unreadable, frozenset(unreadable_on), unknown, unpaid, asks)


def _xlsx(data: bytes) -> Iterable[tuple]:
    """엑셀 파일 첫 시트의 줄을 차례로 꺼낸다."""
    parts = ZipFile(BytesIO(data)).infolist()  # 풀기 전에 목록에 적힌 크기부터 본다
    if len(parts) > MAX_PARTS or sum(part.file_size for part in parts) > MAX_UNZIPPED:
        raise _too_large()
    # 날짜가 이상하면 칸 값이 든 주의 글을 서버 기록에 남긴다
    warnings.filterwarnings("ignore", module="openpyxl")
    sheet = load_workbook(BytesIO(data), read_only=True, data_only=True).worksheets[0]
    sheet.reset_dimensions()  # 표 크기가 A1로 잘못 적힌 파일은 첫 칸만 읽힌다
    return sheet.iter_rows(max_col=MAX_COLUMNS, values_only=True)


def _csv(data: bytes) -> Iterable[list[str]]:
    """쉼표로 나눈 글자 파일의 줄을 차례로 꺼낸다."""
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:  # 한국어 엑셀이 저장한 csv는 cp949다
        text = data.decode("cp949")
    if "\0" in text:  # 글자 파일이 아니다. DB에도 넣을 수 없는 글자다
        raise ValueError
    # strict가 없으면 닫지 않은 따옴표 뒤의 주문이 조용히 한 칸으로 합쳐진다
    return (row[:MAX_COLUMNS] for row in csv.reader(StringIO(text, newline=""), strict=True))


def _filled(rows: Iterable) -> list:
    """비어 있지 않은 줄만 모은다. 줄이 너무 많으면 끝까지 읽지 않고 멈춘다."""
    kept = []
    for n, row in enumerate(rows):
        if n >= MAX_RAW_ROWS or len(kept) > MAX_LINES + HEAD_ROWS:
            raise _too_many_rows()
        if any(value is not None and text_of(value) for value in row):
            kept.append(row)
    return kept


def _columns(row: Iterable) -> dict[int, Column]:
    """줄 하나를 칸 이름으로 읽는다. 이름이 없는 칸은 버린다."""
    found: dict[int, Column] = {}
    used = set()  # 앞에서 쓴 이름
    for at, value in enumerate(row):
        full = text_of(value)
        if not full:
            continue
        name = full[:40]
        again = 2
        while name in used:  # 같은 이름이 또 나오면 "수량 (2)"로 적는다
            name = f"{full[:40]} ({again})"
            again += 1
        used.add(name)
        found[at] = Column(name, bool(PRIVATE.search(_plain(full))))
    return found


def _goods_name(head: dict[int, Column]) -> dict[int, Column]:
    """구매자 칸이 "이름"뿐이면 상품 이름으로 본다. 연락처나 상품명 칸이 함께 있으면 사람 이름이다."""
    private = [at for at, column in head.items() if column.private]
    named = any(GOODS.fullmatch(_plain(column.name)) for column in head.values())
    if not named and len(private) == 1 and _plain(head[private[0]].name) == "이름":
        return head | {private[0]: head[private[0]]._replace(private=False)}
    return head


def _known_kinds(columns: Iterable[Column]) -> int:
    """아는 칸이 몇 종류인지. 한 칸에 적힌 긴 안내문은 하나로 센다."""
    picked = pick_columns(columns)
    return len({*picked[:5], *picked.status[:1]} - {None})


def _looks_like_names(head: dict[int, Column], least: int) -> bool:
    """글자가 든 칸이 least개 이상이고, 전화번호나 날짜처럼 숫자 4개가 이어진 칸이 없는지."""
    names = [column.name for column in head.values()]
    if any(re.search(r"\d{4}", name) for name in names):
        return False
    return sum(any(map(str.isalpha, name)) for name in names) >= least


def text_of(value: object) -> str:
    """칸 값을 글자로 바꾼다. 줄바꿈과 겹친 빈칸은 빈칸 하나로 줄인다."""
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():  # 엑셀의 2.0은 2다
        value = int(value)
    text = str(value).strip()
    if text.startswith('="') and text.endswith('"'):  # csv에서 긴 번호를 지키려고 쓰는 모양
        text = text[2:-1]
    return " ".join(text.split())


def _plain(text: str) -> str:
    """이름을 견줄 때 쓰는 글자. 빈칸, 밑줄, 괄호를 뗀다."""
    return re.sub(r"[\s_()\[\]]", "", text).lower()


def _status(text: str) -> str:
    """상태 글자 하나의 뜻."""
    return next((kind for kind, pattern in STATUS if re.search(pattern, text)), "unknown")


def _can_ask(text: str) -> bool:
    """화면에 보여도 되는 상태 글자인지. 길거나 숫자가 있으면 이름이나 전화번호일 수 있다."""
    return 0 < len(text) <= MAX_ASK_TEXT and not any(map(str.isdigit, text))


def _when(text: str, today: date) -> tuple[date | None, time | None]:
    """날짜와 시각을 읽는다. 0시 정각은 엑셀의 날짜만 있는 칸과 구분되지 않아 시각을 모른다."""
    match = WHEN.fullmatch(text)
    if not match:
        return None, None
    year, _, month, day, hour, minute, second = match.groups()
    try:
        sold_on = date(int(year), int(month), int(day))
        sold_at = time(int(hour or 0), int(minute or 0), int(second or 0))
    except ValueError:  # 13월이나 25시
        return None, None
    if not today - timedelta(days=OLDEST_DAYS) <= sold_on <= today:
        return None, None
    return sold_on, None if sold_at == time() else sold_at


def _qty(text: str) -> int | None:
    """1개부터 1,000,000개까지의 정수. 아니면 None."""
    qty = int(text.replace(",", "")) if QTY.fullmatch(text) else 0
    return qty if 1 <= qty <= MAX_QTY else None


def _is_phone(text: str) -> bool:
    """전화번호 모양인지. 엑셀이 앞의 0을 뗀 것도 찾는다."""
    return re.fullmatch(r"\d{8,12}", re.sub(r"[-\s.()+]", "", text)) is not None


def is_phones(texts: list[str]) -> bool:
    """적힌 값의 절반이 넘게 전화번호인지."""
    return sum(map(_is_phone, texts)) * 2 > len([text for text in texts if text])


def _is_broken(orders: list) -> bool:
    """엑셀이 주문번호를 망가뜨렸는지. 숫자는 15자리까지만 지켜져 다른 주문이 같아진다."""
    if any(SCIENTIFIC.fullmatch(text_of(value)) for value in orders):
        return True
    long = [value for value in orders if isinstance(value, int | float) and value >= 10**15]
    if any(isinstance(value, float) and value > 2**53 for value in long):  # 소수 칸의 한계
        return True
    return len(long) >= 2 and all(text_of(value).endswith("0") for value in long)


def wrong_column(kind: str) -> AppError:
    """고른 칸이 틀렸을 때의 오류. 칸 값은 넣지 않는다."""
    return AppError(422, "WRONG_COLUMN", f"{LABELS[kind]} 칸이 맞는지 봐 주세요", {"field": kind})


def _too_large() -> AppError:
    """파일이 너무 클 때의 오류."""
    message = "파일이 너무 커요. 한 달 치만 받아서 올려 주세요"
    return AppError(413, "FILE_TOO_LARGE", message)


def _too_many_rows() -> AppError:
    """줄이 너무 많을 때의 오류. 앞부분만 잘라 넣지 않는다."""
    message = "주문이 10,000줄을 넘어요. 기간을 나눠서 올려 주세요"
    return AppError(422, "TOO_MANY_ROWS", message)


def _old_file() -> AppError:
    """옛 xls이거나 이름만 xls인 웹 문서일 때의 오류."""
    return AppError(422, "FILE_OLD", "엑셀에서 열어 'xlsx'로 저장한 뒤 올려 주세요")
