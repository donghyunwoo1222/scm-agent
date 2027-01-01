"""판매 파일을 확인하고, 넣고, 되돌리는 주소. 01 문서 9절.

파일은 메모리에서만 읽고 답한 뒤 버린다. 확인과 넣기 때 같은 파일을 두 번 받는다.
"""

import base64  # 글자로 바꿔 보낸 파일을 되돌리는 도구
import hashlib  # 내용을 짧은 지문(해시)으로 바꾸는 도구
import hmac  # 비밀 값을 섞은 지문
import json  # 값을 글자로 바꾸는 도구
import re  # 글에서 모양으로 찾는 도구
import secrets  # 짐작할 수 없는 무작위 값
from collections import Counter, defaultdict  # 합계를 세는 도구, 처음 값으로 채우는 이름표
from collections.abc import Callable, Iterable  # 차례로 꺼낼 수 있는 것
from dataclasses import dataclass  # 값을 묶는 도구
from datetime import date, datetime, timedelta  # 날짜와 시각, 날수
from difflib import SequenceMatcher  # 두 글이 얼마나 비슷한지
from math import floor  # 내림
from typing import Annotated, Literal  # 타입에 조건을 덧붙이는 도구

from fastapi import APIRouter  # 주소 묶음
from fastapi.encoders import jsonable_encoder  # 날짜 같은 값을 JSON에 넣을 수 있게 바꾼다
from pydantic import BaseModel, Field, StringConstraints  # 요청 내용의 모양과 조건
from sqlalchemy import func, insert, select  # DB 함수, 여러 줄 넣기, 찾는 문장
from sqlalchemy.orm import Session  # DB 작업 단위

from app import clock  # 지금 시각
from app.auth.session import Me  # 로그인한 사람
from app.calc.delivery import ONE_DAY  # 하루
from app.clock import SEOUL, seoul_today  # 한국 시간대, 한국 날짜로 오늘
from app.db import DB  # 요청마다 빌리는 DB 작업 단위
from app.errors import AppError  # 업무 오류
from app.idempotency import RunOnce  # 한 번만 처리하기
from app.message import clean_name, clean_option  # 정리한 이름과 옵션
from app.models import (  # 표
    LearnedAnswer,
    MallItem,
    Product,
    ProductGroup,
    ProductHold,
    PurchaseOrderLine,
    SalesFile,
    SalesFileUndo,
    SalesLine,
    StockEvent,
    Suggestion,
    Workspace,
)
from app.sales_file import Line, Picked, Table, open_table, pick_columns, read_rows  # 파일 읽기
from app.shop.facts import (  # 저장된 것
    Facts,
    covered_days,
    days_between,
    file_places,
    live_files,
    read_shop,
)
from app.shop.fields import Id, invalid  # 칸의 조건
from app.shop.sales_todo import settle  # 줄어든 반품의 답 되돌리기
from app.shop.views import daily_text, item_key  # 화면에 줄 모양
from app.tenant import get_owned, scoped  # 우리 사업장 것만 찾기

router = APIRouter(prefix="/api")  # 모든 주소가 /api로 시작한다

GAP_DAYS = 4  # 모든 상품이 0개인 날이 이만큼 이어지면 "정말 안 팔렸나요?"를 묻는다
MAX_ASKS = 5  # 처음 보는 상태는 많이 나온 것부터 이만큼만 묻는다
SHOWN_GOODS = 5  # 넣기 전에 보여 줄 상품. 많이 팔린 것부터 이만큼만 보여 준다
ALIKE = 0.5  # 이름이 이만큼(0~1) 비슷하면 이름이 바뀐 것으로 짐작한다 [임시]
MISSED_QTY = 3  # 이름이 안 비슷하면, 사라진 동안 이만큼은 팔렸을 상품만 짐작한다 [임시]
MAX_NAME = 200  # 상품 이름과 옵션은 이만큼만 쓴다. 손으로 적는 이름의 한도와 같다

type Channel = Literal["smartstore", "coupang"]  # 파일을 읽을 수 있는 쇼핑몰
type Meaning = Literal["sold", "cancelled"]  # 처음 보는 상태의 뜻
type Item = tuple[str, str]  # 파일에 적힌 (상품 이름, 옵션)
type Goods = int | tuple[str, str]  # 우리 상품의 번호. 새로 만들 상품이면 (정리한 이름, 옵션)

ColumnName = Annotated[str, StringConstraints(max_length=60)]  # 파일의 칸 이름


class Columns(BaseModel):
    """고른 칸의 이름. 못 찾은 칸은 비어 있다."""

    order: ColumnName | None = None  # 주문번호
    product: ColumnName | None = None  # 상품 이름
    option: ColumnName | None = None  # 옵션
    qty: ColumnName | None = None  # 수량
    date: ColumnName | None = None  # 주문한 날
    status: Annotated[list[ColumnName], Field(max_length=3)] = []  # 상태


class AllColumns(Columns):
    """넣을 때는 꼭 필요한 칸이 모두 있어야 한다."""

    order: ColumnName
    product: ColumnName
    qty: ColumnName
    date: ColumnName


class CheckIn(BaseModel):
    """확인할 파일."""

    channel: Channel
    data: str  # base64 글자로 바꾼 파일
    saved_on: date | None = None  # 파일을 받은 날. 모르면 비운다
    columns: Columns | None = None  # 사용자가 고친 칸
    statuses: dict[str, Meaning] = {}  # 처음 보는 상태의 답. 예) {"특별처리": "sold"}


class Link(BaseModel):
    """처음 보는 상품 하나를 무엇으로 넣을지."""

    key: int  # 확인할 때 받은 번호
    product_id: Id | None  # 이을 상품. 비어 있으면 새 상품이다


class Gap(BaseModel):
    """주문이 하나도 없던 기간의 답."""

    from_on: date
    to_on: date
    sold: bool  # 참이면 팔렸는데 파일에 빠졌다. 자료 없음으로 둔다


class FileIn(CheckIn):
    """넣을 파일과 답."""

    columns: AllColumns
    links: list[Link] = []
    gaps: list[Gap] = []
    sells_on: list[Literal["smartstore", "coupang", "other"]] | None = None  # "어디서 파세요?"
    seen: str  # 확인할 때 받은 요약의 지문


class Order(BaseModel):
    """파일에 적힌 주문 하나."""

    item: Item
    sold_on: date
    sold_at: datetime | None
    sold_qty: int
    returned_qty: int
    exchanged_qty: int


class Catalog:
    """우리 상품을 이름으로 찾는 표."""

    def __init__(self, db: Session, workspace_id: int):
        products = db.scalars(scoped(workspace_id, Product).order_by(Product.id)).all()
        found = {row.id: row for row in db.scalars(scoped(workspace_id, ProductGroup))}
        self.ids = {row.id for row in products}  # 우리 상품의 번호
        self.stopped = {row.id for row in products if row.status == "stopped"}  # 이제 안 파는 상품
        self.names: dict[int, tuple[set[str], str]] = {}  # 상품마다 (부르는 이름들, 옵션)
        self.groups: dict[str, ProductGroup] = {}  # 이름마다 상품 이름 줄
        self.exact: dict[tuple[str, str], int] = {}  # (이름, 옵션)이 같은 상품
        self.shown: dict[str, set[int]] = defaultdict(set)  # 화면에 보이는 글이 같은 상품들
        for group in found.values():
            for name in names_of(group):
                self.groups[name] = group
        for product in products:
            names = names_of(found[product.group_id])
            self.names[product.id] = names, clean_option(product.option_name or "")
            for name in names:
                option = product.option_name or ""
                self.exact.setdefault(goods_key((name, option)), product.id)
                self.shown[shown((name, option))].add(product.id)

    def same(self, item: Item) -> int | None:
        """화면에 보이는 이름이 똑같은 상품 하나. 둘 이상이면 고르지 않는다."""
        ids = self.shown.get(shown(item), ())
        return next(iter(ids)) if len(ids) == 1 else None


def names_of(group: ProductGroup) -> set[str]:
    """이 상품으로 볼 이름: 정리한 이름과 짧은 이름."""
    return {clean_name(group.name), group.short_name or clean_name(group.name)}


def goods_key(item: Item) -> tuple[str, str]:
    """같은 상품인지 볼 때 쓰는 이름과 옵션. 광고 문구와 "색상:"을 뺀다."""
    return clean_name(item[0]), clean_option(item[1])


def shown(item: Item) -> str:
    """화면에 보이는 한 줄. "텀블러 검정"과 "텀블러" + "색상: 검정"은 같다."""
    return " ".join(" ".join(goods_key(item)).split())


@dataclass
class Reading:
    """파일을 읽어 저장된 것과 견준 결과."""

    picked: Picked  # 쓴 칸
    statuses: dict[str, str]  # 이 파일에 쓴 상태의 답
    per_item: bool  # 주문번호가 상품마다 다른지
    lines: list[Line]  # 기간 안의 주문 줄
    days: set[date]  # 새로 확보할 날. 못 읽은 줄이 있는 날은 뺐다
    missing: set[date]  # 못 읽은 줄이 있는 날
    files: list[SalesFile]  # 같은 쇼핑몰의 되돌리지 않은 파일
    mall: dict[Item, MallItem]  # 이 쇼핑몰에서 본 상품
    catalog: Catalog
    unknown: list[Item]  # 처음 보는 상품. 많이 팔린 순서

    def goods(self, links: dict[int, int | None]) -> dict[Item, Goods]:
        """처음 보는 상품마다 이을 상품. 답이 없으면 이름이 같은 상품, 그것도 없으면 새 상품이다."""
        found = {}
        for key, item in enumerate(self.unknown):
            product_id = links.get(key, self.catalog.same(item))
            if product_id is None:  # 이름과 옵션이 모두 같은 상품을 하나 더 만들지는 않는다
                product_id = self.catalog.exact.get(goods_key(item), goods_key(item))
            found[item] = product_id
        return found

    def roots(
        self, db: Session, channel: str, secret: str, goods: dict[Item, Goods]
    ) -> dict[Item, int | Item]:
        """상품마다 식별값에 넣을 번호. 이름만 바뀐 상품은 처음 이름의 번호를 쓴다."""
        here = dict.fromkeys(map(item_of, self.lines))  # 이 파일에 나온 상품
        first: dict[Goods, int | Item] = {}  # 우리 상품마다 처음 이은 쇼핑몰 상품
        many = defaultdict(dict)  # 우리 상품마다 {처음 이름의 번호: 이 파일에 안 나왔는지}
        for item, row in self.mall.items():
            if row.product_id is not None:
                root = row.same_as_id or row.id
                first.setdefault(row.product_id, root)
                many[row.product_id][root] = (
                    many[row.product_id].get(root, True) and item not in here
                )
        found = {}
        for item in here:
            row = self.mall.get(item)
            own = row.id if row else item  # 아직 번호가 없으면 저장된 식별값과 겹치지 않는 값이다
            if row and row.product_id is not None:
                found[item] = row.same_as_id or row.id
            elif len(olds := many.get(goods.get(item), {})) > 1:  # 합친 상품이라 옛 이름이 여럿이다
                found[item] = self.old_name(db, channel, secret, item, olds)
            else:
                found[item] = first.setdefault(goods[item], own) if item in goods else own
        return found

    def old_name(
        self, db: Session, channel: str, secret: str, item: Item, olds: dict[int, bool]
    ) -> int:
        """바뀌기 전 이름. 같은 주문이 가장 많은 것, 이 파일에 안 나온 것, 나중 것 순서로 고른다."""
        numbers = {line.order_no for line in self.lines if item_of(line) == item}
        keys = {order_key(channel, secret, no, root): root for no in numbers for root in olds}
        same = select(SalesLine.order_key).distinct()
        same = same.where(
            SalesLine.file_id.in_([row.id for row in self.files]),
            SalesLine.order_key.in_(list(keys)),
        )
        hits = Counter(keys[key] for key in db.scalars(same))
        return max(olds, key=lambda root: (hits[root], olds[root], root))

    def orders(self, channel: str, secret: str, roots: dict[Item, int | Item]) -> dict[str, Order]:
        """주문의 식별값마다 하나로 모은 줄."""
        found: dict[str, Order] = {}
        for line in self.lines:
            item = item_of(line)
            # 주문번호가 상품마다 다르지 않으면 주문번호 하나에 상품이 여럿일 수 있다
            root = None if self.per_item else roots[item]
            key = order_key(channel, secret, line.order_no, root)
            qty = line.sold_qty, line.returned_qty, line.exchanged_qty
            old = found.get(key)
            if old is None:
                at = line.sold_at and datetime.combine(line.sold_on, line.sold_at, SEOUL)
                names = ("sold_qty", "returned_qty", "exchanged_qty")
                found[key] = Order(
                    item=item,
                    sold_on=line.sold_on,
                    sold_at=at,
                    **dict(zip(names, qty, strict=True)),
                )
            elif self.per_item:  # 같은 줄이 두 번 적혔다. 덜 팔린 쪽으로 본다
                old.sold_qty = min(old.sold_qty, qty[0])
                old.returned_qty = max(old.returned_qty, qty[1])
                old.exchanged_qty = max(old.exchanged_qty, qty[2])
            else:
                old.sold_qty += qty[0]
                old.returned_qty += qty[1]
                old.exchanged_qty += qty[2]
        return found


def order_key(channel: str, secret: str, order_no: str, root: int | Item | None) -> str:
    """주문의 식별값. 주문번호를 그대로 저장하지 않는다."""
    text = f"{channel}|{order_no}" + ("" if root is None else f"|{root}")
    return hmac.new(secret.encode(), text.encode(), hashlib.sha256).hexdigest()


def item_of(line: Line) -> Item:
    """줄에 적힌 상품."""
    return line.product[:MAX_NAME], line.option[:MAX_NAME]


def decode(data: str) -> bytes:
    """글자로 바꿔 보낸 파일을 되돌린다."""
    try:
        return base64.b64decode(data, validate=True)
    except ValueError:
        raise AppError(422, "FILE_UNREADABLE", "파일을 읽지 못했어요") from None


def compare(
    db: Session, workspace: Workspace, reading: Reading, orders: dict[str, Order]
) -> dict[str, int]:
    """이미 넣은 주문과 견줘 새 주문, 취소, 반품, 교환이 몇 건인지 센다."""
    before = {}  # 되돌리지 않은 파일에 적힌 (가장 작은 수량, 반품, 교환)
    if reading.files:
        before = {
            key: tuple(rest)
            for key, *rest in db.execute(
                select(
                    SalesLine.order_key,
                    func.min(SalesLine.sold_qty),
                    func.max(SalesLine.returned_qty),
                    func.max(SalesLine.exchanged_qty),
                )
                .where(
                    SalesLine.workspace_id == workspace.id,
                    SalesLine.file_id.in_([row.id for row in reading.files]),
                    SalesLine.order_key.in_(list(orders)),
                )
                .group_by(SalesLine.order_key)
            )
        }
    counts = Counter(new=0, same=0, cancelled=0, returned=0, exchanged=0)
    for key, order in orders.items():
        old = before.get(key)
        if order.sold_qty < (old[0] if old else 1):  # 일부만 취소한 것도 취소다
            counts["cancelled"] += 1
        else:
            counts["same" if old else "new"] += 1
        counts["returned"] += order.returned_qty > (old[1] if old else 0)
        counts["exchanged"] += order.exchanged_qty > (old[2] if old else 0)
    return dict(counts)


def guess_renamed(
    db: Session,
    workspace_id: int,
    today: date,
    channel: str,
    reading: Reading,
    goods: dict[Item, Goods],
    orders: dict[str, Order],
) -> dict[Item, int]:
    """이름만 바뀐 것 같은 처음 보는 상품마다 옛 상품. 확실하지 않으면 넣지 않는다."""
    fresh = [item for item in reading.unknown if not isinstance(goods[item], int)]
    if not fresh or not reading.catalog.ids:
        return {}
    shop = read_shop(db, workspace_id, today)
    here = defaultdict(Counter)  # 이 파일에서 우리 상품이 날마다 팔린 수
    first: dict[Item, date] = {}  # 처음 보는 상품이 처음 팔린 날
    for line in reading.lines:
        item, row = item_of(line), reading.mall.get(item_of(line))
        product_id = row.product_id if row and row.product_id else goods.get(item)
        if isinstance(product_id, int):
            here[product_id][line.sold_on] += line.sold_qty
        elif line.sold_qty:
            first[item] = min(line.sold_on, first.get(item, line.sold_on))
    sold = {  # 상품마다 이 쇼핑몰에서 날마다 팔린 수. Counter의 |는 큰 쪽을 고르고 0은 뺀다
        i: Counter(facts.sold.get(channel, {})) | here[i]
        for i, facts in shop.items()
        if facts.product.status == "active"
    }
    before = {}  # 상품주문번호가 같은 주문이 전에 이어진 상품
    if reading.per_item and reading.files:
        for key, product_id in db.execute(
            select(SalesLine.order_key, MallItem.product_id)
            .join(MallItem, MallItem.id == SalesLine.item_id)
            .where(
                SalesLine.workspace_id == workspace_id,
                SalesLine.file_id.in_([row.id for row in reading.files]),
                SalesLine.order_key.in_([k for k, o in orders.items() if o.item in first]),
                MallItem.product_id.is_not(None),
            )
        ):
            before.setdefault(orders[key].item, product_id)

    found: dict[Item, int] = {}
    for item in fresh:
        name, option = goods_key(item)
        start, month_ago = first[item], first[item] - timedelta(days=30)
        gone = []  # (이름이 비슷한 정도, 사라진 동안 팔렸을 수, 상품)
        for i, days in sold.items():
            recent = sum(qty for day, qty in days.items() if month_ago <= day < start)
            same = clean_option(shop[i].product.option_name or "") == option
            if i in found.values() or not recent or not same or max(days) >= start:
                continue  # 새 이름이 나온 뒤에도 팔렸으면 다른 상품이다
            alike = SequenceMatcher(None, clean_name(shop[i].group.name), name).ratio()
            gone.append((alike, recent / 30 * ((max(reading.days) - start).days + 1), i))
        best = max(gone, default=None)
        if item in before:
            found[item] = before[item]
        elif best and (best[0] >= ALIKE or (len(gone) == 1 and best[1] >= MISSED_QTY)):
            found[item] = best[2]
    return found


def guess_alike(
    reading: Reading, goods: dict[Item, Goods], renamed: dict[Item, int]
) -> dict[Item, int]:
    """다른 쇼핑몰에서 파는 같은 상품 같은 처음 보는 상품마다 우리 상품. 권하기만 하고 잇지 않는다.

    옵션과 이름 속 숫자가 같고 서로 가장 비슷할 때만 하나씩 짝짓는다. 똑같이 비슷하면 권하지 않는다.
    예) "스텐 텀블러 500ml"와 "350ml"는 0.92로 비슷하지만 숫자가 달라 권하지 않는다.
    """
    catalog = reading.catalog
    # (정리한 이름, 옵션)마다 처음 보는 상품. 멈춘 상품과 이름이 같아도 묻는다
    fresh = defaultdict(list)
    for item in reading.unknown:
        key = goods[item]
        if item not in renamed and (not isinstance(key, int) or key in catalog.stopped):
            fresh[goods_key(item)].append(item)
    used = {row.product_id for row in reading.mall.values()} | set(goods.values())
    free = [i for i in catalog.names if i not in used | catalog.stopped]

    def alike(key: tuple[str, str], i: int) -> float:
        """이름이 비슷한 정도. 옵션이 다르면 0이다."""
        names, option = catalog.names[i]
        return max(likeness(key[0], name) for name in names) if option == key[1] else 0

    return {item: i for key, i in pair_up(fresh, free, alike).items() for item in fresh[key]}


def pair_up[A, B](ones: Iterable[A], twos: Iterable[B], alike: Callable[[A, B], float]) -> dict:
    """서로 가장 비슷한 것끼리 하나씩 짝짓는다. 똑같이 비슷한 상대가 둘이면 짝짓지 않는다."""
    # shortcut: 모두 견준다. 처음 보는 상품과 안 이은 상품이 500개씩이면 몇 초 걸린다
    by_one, by_two = defaultdict(list), defaultdict(list)  # (비슷한 정도, 상대)의 목록
    for one in ones:
        for two in twos:
            if (score := alike(one, two)) >= ALIKE:
                by_one[one].append((score, two))
                by_two[two].append((score, one))
    pairs = {one: top(rows) for one, rows in by_one.items()}
    return {one: two for one, two in pairs.items() if two is not None and top(by_two[two]) == one}


def likeness(one: str, two: str) -> float:
    """두 이름이 비슷한 정도(0~1). 숫자나 그 순서가 다르면 다른 상품으로 보고 0이다."""
    if re.findall(r"\d+", one) != re.findall(r"\d+", two):  # "20m 30개"와 "30m 20개"는 다르다
        return 0
    match = SequenceMatcher(None, one, two)
    return match.ratio() if match.quick_ratio() >= ALIKE else 0  # 어림이 낮으면 자세히 안 본다


def top[T](rows: list[tuple[float, T]]) -> T | None:
    """가장 비슷한 상대 하나. 똑같이 비슷한 상대가 둘이면 고르지 않는다."""
    best = max(alike for alike, _ in rows)
    found = [other for alike, other in rows if alike == best]
    return found[0] if len(found) == 1 else None


def is_changed(counts: dict[str, int], days: set[date], files: list[SalesFile]) -> bool:
    """넣으면 바뀌는 것이 있는지. 새로 확보한 날만 있어도 바뀐다."""
    news = (counts[name] for name in ("new", "cancelled", "returned", "exchanged"))
    return any(news) or not days <= covered_days(files)


def empty_periods(days: Iterable[date], known: set[date]) -> list[dict]:
    """known에 없는 날이 4일 이상 이어지는 기간."""
    found, run = [], []  # 찾은 기간, 지금 이어지는 날
    for day in [*days, None]:  # 맨 끝의 기간도 닫는다
        if day is not None and day not in known:
            run.append(day)
            continue
        if len(run) >= GAP_DAYS:
            found.append({"from_on": run[0], "to_on": run[-1]})
        run = []
    return found


def read_upload(
    db: Session, workspace: Workspace, today: date, body: CheckIn, table: Table
) -> tuple[dict, Reading | None]:
    """파일을 읽어 (화면에 줄 요약, 저장할 때 쓸 것)을 준다. 꼭 필요한 칸을 모르면 뒤의 것이 None이다."""
    files = list(
        db.scalars(
            live_files(workspace.id).where(SalesFile.channel == body.channel).order_by(SalesFile.id)
        )
    )
    known = files[-1].columns if files else None  # 이 쇼핑몰에서 마지막으로 맞다고 한 칸
    remembered = known and Picked(**(known | {"status": tuple(known["status"])}))
    names = {column.name for column in table.columns if not column.private}
    if body.columns:
        picked = Picked(**(body.columns.model_dump() | {"status": tuple(body.columns.status)}))
    elif remembered and names.issuperset(filter(None, [*remembered[:5], *remembered.status])):
        picked = remembered
    else:
        picked = pick_columns(table.columns)
    view = {
        "columns": [column._asdict() for column in table.columns],
        "picked": picked._asdict(),
        "confirmed": picked == remembered,
    }
    if known and picked.order not in (None, known["order"]):  # 식별값이 모두 달라져 두 번 세게 된다
        message = "전에 올린 파일과 주문번호 칸이 달라요. 앞의 파일을 먼저 되돌려 주세요"
        raise AppError(409, "ORDER_COLUMN_CHANGED", message)
    if None in (picked.order, picked.product, picked.qty, picked.date):  # 화면에서 골라야 한다
        rest = ("period", "changed", "counts", "asks", "gaps", "items", "goods", "goods_count")
        rest += ("ask_places", "seen")
        return view | dict.fromkeys(rest), None

    old_answers = {text: kind for row in files for text, kind in row.statuses.items()}
    answers = old_answers | body.statuses  # 이번에 답한 것이 먼저다
    try:
        rows = read_rows(table, picked, today, answers)
    except AppError as error:
        if error.code == "WRONG_COLUMN":  # 다시 고를 수 있게 칸 목록도 준다
            error.details |= {"columns": view["columns"], "picked": view["picked"]}
        raise
    asked = [  # 이번 파일에서 처음 보는 상태. 많이 나온 것부터
        {"text": text, "count": count}
        for text, count in sorted(rows.asks.items(), key=lambda row: (-row[1], row[0]))
        if text not in old_answers
    ][:MAX_ASKS]

    sold_on = [line.sold_on for line in rows.lines]
    from_on, to_on = min(sold_on, default=today), max(sold_on, default=today)
    ends = [to_on, today - ONE_DAY]  # 오늘은 아직 끝나지 않았다
    if body.saved_on and body.saved_on >= to_on:  # 받은 날도 하루가 끝나기 전이다(N112)
        ends.append(body.saved_on - ONE_DAY)
    to_on = min(ends)
    if from_on > to_on:
        raise AppError(422, "FILE_EMPTY", "어제까지 들어온 주문이 없어요")
    period = list(days_between(from_on, to_on))
    lines = [line for line in rows.lines if line.sold_on <= to_on]

    mall = {
        (row.name, row.option_name): row
        for row in db.scalars(
            scoped(workspace.id, MallItem)
            .where(MallItem.channel == body.channel)
            .order_by(MallItem.id)
        )
    }
    qty = Counter()  # 상품마다 팔린 수
    for line in lines:
        qty[item_of(line)] += line.sold_qty
    unknown = [  # 모두 취소된 상품은 우리 상품을 만들지 않는다
        item
        for item, sold in qty.items()
        if sold > 0 and (item not in mall or mall[item].product_id is None)
    ]
    reading = Reading(
        picked=picked,
        statuses={text: answers[text] for text in rows.asks if text in answers},
        per_item=rows.per_item,
        lines=lines,
        days=set(period) - rows.unreadable_on,
        missing=set(period) & rows.unreadable_on,
        files=files,
        mall=mall,
        catalog=Catalog(db, workspace.id),
        unknown=sorted(unknown, key=lambda item: (-qty[item], item)),
    )
    goods = reading.goods({})
    secret = workspace.sales_key or ""  # 처음 넣는 파일이면 아직 없다
    roots = reading.roots(db, body.channel, secret, goods)
    orders = reading.orders(body.channel, secret, roots)
    counts = compare(db, workspace, reading, orders)
    renamed = guess_renamed(db, workspace.id, today, body.channel, reading, goods, orders)
    alike = guess_alike(reading, goods, renamed)
    taken = {line.sold_on for line in lines} | rows.unreadable_on | covered_days(files)
    sold = sorted((item for item in qty if qty[item] > 0), key=lambda item: (-qty[item], item))
    summary = {
        "period": {"from_on": from_on, "to_on": to_on},
        "changed": is_changed(counts, reading.days, files),
        "counts": {
            **counts,
            "unpaid": rows.unpaid,
            "unknown": rows.unknown,
            "unreadable": rows.unreadable,
        },
        "asks": [row for row in asked if row["text"] not in body.statuses],
        "gaps": empty_periods(period, taken),
        "items": [
            {
                "key": key,
                "name": item[0],
                "option_name": item[1],
                "qty": qty[item],
                "product_id": goods[item] if isinstance(goods[item], int) else None,
                "renamed_from": renamed.get(item),  # 이름이 바뀐 것 같은 옛 상품
                "like_id": alike.get(item),  # 다른 쇼핑몰에서 파는 같은 상품 같은 우리 상품
            }
            for key, item in enumerate(reading.unknown)
        ],
        "goods": [  # 맞는 파일인지 알아보게 많이 팔린 상품 몇 개만 준다
            {"name": item[0], "option_name": item[1], "qty": qty[item]}
            for item in sold[:SHOWN_GOODS]
        ],
        "goods_count": len(sold),
        "ask_places": workspace.sells_on is None,
    }
    text = json.dumps(jsonable_encoder([view["picked"], summary]), sort_keys=True)
    return view | summary | {"seen": hashlib.sha256(text.encode()).hexdigest()}, reading


def brief(facts: Facts) -> dict:
    """달라졌는지 견줄 하루 판매량과 재고."""
    return {
        "daily_text": "자료 없음" if facts.set_pending else daily_text(facts.daily, facts.unit_label),
        "source": facts.source,
        "stock": facts.stock and floor(facts.stock.quantity),  # 안 셌으면 0이 아니라 null
    }


def briefs(db: Session, workspace_id: int, today: date) -> dict[int, dict]:
    """모든 상품의 하루 판매량과 재고."""
    return {i: brief(facts) for i, facts in read_shop(db, workspace_id, today).items()}


def changes(db: Session, workspace_id: int, today: date, before: dict[int, dict]) -> list[dict]:
    """before와 달라진 상품. 새로 생기거나 없어진 상품은 넣지 않는다."""
    db.flush()  # 방금 바꾼 것까지 읽는다
    return [
        {**item_key(facts), "before": before[i], "after": after}
        for i, facts in read_shop(db, workspace_id, today).items()
        if i in before and before[i] != (after := brief(facts))
    ]


def add_products(
    db: Session, workspace_id: int, catalog: Catalog, goods: dict[Item, Goods]
) -> dict[Goods, int]:
    """새 상품을 만들고 번호를 준다. 이름이 같은 상품이 있으면 그 아래 옵션으로 넣는다."""
    made: dict[Goods, Product] = {}
    for item, key in goods.items():
        if isinstance(key, int) or key in made:
            continue
        group = catalog.groups.get(key[0])
        if group is None:
            group = catalog.groups[key[0]] = ProductGroup(workspace_id=workspace_id, name=item[0])
            db.add(group)
            db.flush()  # 이름 줄의 번호를 받는다
        made[key] = Product(
            workspace_id=workspace_id, group_id=group.id, option_name=item[1] or None
        )
    db.add_all(made.values())
    db.flush()  # 상품 번호를 받는다
    return {key: product.id for key, product in made.items()}


@router.get("/sales")
def list_files(me: Me, db: DB) -> dict:
    """넣은 파일(최근 것부터)과, 쇼핑몰마다 자료가 있는 마지막 날."""
    today = seoul_today()
    alive = {row.id for row in db.scalars(live_files(me.workspace_id))}  # 되돌리지 않은 파일
    return {
        "sells_on": db.get_one(Workspace, me.workspace_id).sells_on,
        "files": [
            {
                "id": row.id,
                "channel": row.channel,
                "from_on": row.from_on,
                "to_on": row.to_on,
                "uploaded_on": row.created_at.astimezone(SEOUL).date(),
                "undone": row.id not in alive,
            }
            for row in db.scalars(scoped(me.workspace_id, SalesFile).order_by(SalesFile.id.desc()))
        ],
        "places": file_places(db, me.workspace_id, today),
    }


@router.post("/sales/check")
def check_file(body: CheckIn, me: Me, db: DB) -> dict:
    """넣으면 어떻게 되는지 미리 본다. 아무것도 저장하지 않는다."""
    table = open_table(decode(body.data))
    workspace = db.get_one(Workspace, me.workspace_id)
    return read_upload(db, workspace, seoul_today(), body, table)[0]


@router.post("/sales/files")
def add_file(body: FileIn, me: Me, db: DB, once: RunOnce) -> dict:
    """파일을 넣는다. 확인한 뒤에 바뀐 것이 있으면 넣지 않는다."""
    data = decode(body.data)
    table = open_table(data)  # 몇 초 걸릴 수 있어 사업장을 잠그기 전에 끝낸다

    def work() -> dict:
        today = seoul_today()
        workspace = db.get_one(Workspace, me.workspace_id)
        view, reading = read_upload(db, workspace, today, body, table)
        links = {link.key: link.product_id for link in body.links}
        if not {i for i in links.values() if i is not None} <= reading.catalog.ids:
            details = [{"field": "links", "reason": "not_found"}]
            raise AppError(404, "NOT_FOUND", "찾을 수 없어요", details)
        if view["asks"]:
            message = "처음 보는 상태가 팔린 주문인지 먼저 골라 주세요"
            raise AppError(422, "STATUS_UNANSWERED", message)
        if view["seen"] != body.seen:
            message = "그 사이에 바뀐 것이 있어요. 다시 확인해 주세요"
            raise AppError(409, "FILE_CHANGED", message)
        answers = {(gap.from_on, gap.to_on): gap.sold for gap in body.gaps}
        missing = set(reading.missing)
        for gap in view["gaps"]:
            sold = answers.get((gap["from_on"], gap["to_on"]))
            if sold is None:
                raise invalid("gaps", "주문이 없는 날을 먼저 골라 주세요")
            if sold:  # 팔렸는데 파일에 빠졌다
                missing |= set(days_between(gap["from_on"], gap["to_on"]))

        goods = reading.goods(links)
        secret = workspace.sales_key or secrets.token_hex(32)
        roots = reading.roots(db, body.channel, secret, goods)
        orders = reading.orders(body.channel, secret, roots)
        done = {  # 이은 답까지 넣어 다시 센 결과
            "period": view["period"],
            "counts": view["counts"] | compare(db, workspace, reading, orders),
        }
        if not is_changed(done["counts"], reading.days - missing, reading.files):
            # 저장하면 앞 파일을 되돌려도 이 파일 때문에 그대로 남는다
            return {"file_id": None, **done, "changed": [], "new_products": 0}
        if workspace.sells_on is None and body.sells_on is None:
            raise invalid("sells_on", "어디서 파는지 골라 주세요")

        before = briefs(db, me.workspace_id, today)
        workspace.sales_key = secret
        places = [*(body.sells_on or workspace.sells_on or []), body.channel]
        workspace.sells_on = list(dict.fromkeys(places))  # 겹친 것은 한 번만
        ids = add_products(db, me.workspace_id, reading.catalog, goods)
        for item in dict.fromkeys(map(item_of, reading.lines)):
            if item not in reading.mall:
                reading.mall[item] = row = MallItem(
                    workspace_id=me.workspace_id,
                    channel=body.channel,
                    name=item[0],
                    option_name=item[1],
                )
                db.add(row)
        file = SalesFile(
            workspace_id=me.workspace_id,
            channel=body.channel,
            **view["period"],
            missing=sorted(day.isoformat() for day in missing),
            columns=reading.picked._asdict(),
            statuses=reading.statuses,
            created_by=me.user_id,
            created_at=clock.now(),
        )
        db.add(file)
        db.flush()  # 파일과 쇼핑몰 상품의 번호를 받는다
        roots = reading.roots(db, body.channel, secret, goods)  # 새 상품도 이제 번호가 있다
        for item, key in goods.items():
            row = reading.mall[item]
            row.product_id = ids.get(key, key)
            row.same_as_id = None if roots[item] == row.id else roots[item]
        rows = [
            {
                "workspace_id": me.workspace_id,
                "file_id": file.id,
                "item_id": reading.mall[order.item].id,
                "order_key": key,
                **order.model_dump(exclude={"item"}),
            }
            for key, order in reading.orders(body.channel, secret, roots).items()
        ]
        db.execute(insert(SalesLine), rows)
        settle(db, me)
        changed = changes(db, me.workspace_id, today, before)
        return {"file_id": file.id, **done, "changed": changed, "new_products": len(ids)}

    # 요청 번호에는 파일 대신 파일의 지문을 넣어 견준다
    asked = body.model_dump(exclude={"data"}) | {"sha256": hashlib.sha256(data).hexdigest()}
    return once(asked, work)


def drop_unused(db: Session, workspace_id: int) -> None:
    """되돌리지 않은 파일에 안 나오는 쇼핑몰 상품의 짝을 풀고, 파일 때문에만 생긴 상품을 지운다."""
    alive = select(SalesLine.item_id).where(
        SalesLine.workspace_id == workspace_id,
        SalesLine.file_id.in_(live_files(workspace_id).with_only_columns(SalesFile.id)),
    )
    ids = set()  # 짝이 풀린 우리 상품
    for row in db.scalars(
        scoped(workspace_id, MallItem).where(
            MallItem.product_id.is_not(None), MallItem.id.not_in(alive)
        )
    ):
        ids.add(row.product_id)
        row.product_id = row.same_as_id = None
    delete_empty(db, workspace_id, ids)


def delete_empty(db: Session, workspace_id: int, ids: set[int]) -> None:
    """이 상품들 가운데 파일 때문에만 생겼고 이제 이어진 곳도 기록도 없는 것을 지운다."""
    db.flush()
    used = (MallItem, StockEvent, PurchaseOrderLine, Suggestion, ProductHold, LearnedAnswer)
    for model in used:  # 다른 파일이나 사용자가 남긴 기록이 있으면 그대로 둔다
        ids = ids - set(
            db.scalars(
                select(model.product_id).where(
                    model.workspace_id == workspace_id, model.product_id.in_(list(ids))
                )
            )
        )
    groups = set()
    for product in db.scalars(scoped(workspace_id, Product).where(Product.id.in_(list(ids)))):
        typed = (
            product.sales_answer_qty,
            product.supplier_id,
            product.unit_price,
            product.box_size,
        )
        if typed == (None,) * 4:  # 사용자가 적은 값이 하나도 없다
            groups.add(product.group_id)
            db.delete(product)
    db.flush()
    left = select(Product.group_id).where(Product.workspace_id == workspace_id)
    for group in db.scalars(
        scoped(workspace_id, ProductGroup).where(
            ProductGroup.id.in_(list(groups)), ProductGroup.id.not_in(left)
        )
    ):
        db.delete(group)  # 옵션이 하나도 안 남은 이름


@router.post("/sales/files/{file_id}/undo")
def undo_file(file_id: int, me: Me, db: DB, once: RunOnce) -> dict:
    """파일째 되돌린다. 센 재고와 도착은 그대로 둔다."""

    def work() -> dict:
        today = seoul_today()
        file = get_owned(me.workspace_id, db, SalesFile, file_id)
        undone = scoped(me.workspace_id, SalesFileUndo).where(SalesFileUndo.file_id == file.id)
        if db.scalar(undone):
            raise AppError(409, "CANNOT_UNDO", "이미 되돌린 파일이에요")
        before = briefs(db, me.workspace_id, today)
        db.add(
            SalesFileUndo(
                workspace_id=me.workspace_id,
                file_id=file.id,
                created_by=me.user_id,
                created_at=clock.now(),
            )
        )
        db.flush()  # 아래에서 이 파일을 뺀 것으로 읽는다
        drop_unused(db, me.workspace_id)
        settle(db, me)
        return {"changed": changes(db, me.workspace_id, today, before)}

    return once(None, work)
