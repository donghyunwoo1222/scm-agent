"""상품을 넣고 고치는 주소."""

from collections.abc import Iterable  # 차례로 꺼낼 수 있는 것
from fractions import Fraction  # 소수 오차가 없는 분수
from typing import Literal, Self  # 정해 둔 값만 받게 하는 타입, 자기 자신 타입

from fastapi import APIRouter  # 주소 묶음
from pydantic import BaseModel, model_validator  # 요청 내용의 모양, 칸을 함께 확인하기

from app import clock  # 지금 시각
from app.auth.session import Me  # 로그인한 사람
from app.clock import seoul_today  # 한국 날짜로 오늘
from app.db import DB  # 요청마다 빌리는 DB 작업 단위
from app.errors import AppError  # 업무 오류
from app.idempotency import RunOnce  # 한 번만 처리하기
from app.message import clean_name, clean_option  # 정리한 이름과 옵션
from app.models import Product, ProductGroup, PurchaseOrderLine, Supplier  # 표
from app.shop.counts import add_count, check_unusual, stock_of, views  # 재고 적기, 다시 읽기
from app.shop.facts import read_shop  # 상품에 대해 읽고 계산한 것
from app.shop.fields import Amount, Id, Many, Name, OrderQty, Price, Rows  # 칸의 조건
from app.shop.history import history_rows  # 재고 내역
from app.shop.learn import settle  # 배운 값 굳히기
from app.shop.pairs import mall_names  # 쇼핑몰에서 쓰는 이름
from app.shop.set_rules import SetAnswer, add_rule, need_answer, set_hint  # 세트 재고 질문
from app.shop.suggestions import close_open  # 열린 제안에 답 적기
from app.tenant import check_ref, get_owned, scoped  # 우리 사업장 것만 찾기

router = APIRouter(prefix="/api")  # 모든 주소가 /api로 시작한다


class ProductIn(BaseModel):
    """새 상품 한 줄."""

    name: Name  # 상품 이름
    option_name: Name | None = None  # 색, 크기 같은 옵션
    sales_qty: Amount  # 기간 동안 팔린 수량
    sales_days: Literal[1, 7, 30]  # 하루, 일주일, 한 달
    shelf_qty: Amount | None = None  # 선반에 있는 수량. 없으면 안 센 것이다
    unshipped_qty: Amount = 0  # 아직 안 보낸 주문
    confirm_unusual: bool = False  # "100일치예요. 맞나요?"에 "네"
    set_answer: SetAnswer | None = None  # 처음 재고를 적는 줄에서 답한다


class ProductsIn(BaseModel):
    """새 상품 여러 개."""

    items: Many[ProductIn]


class ProductChange(BaseModel):
    """고칠 칸만 보낸다. null을 받는 칸은 비울 수 있다."""

    name: Name = None  # 원래 이름. 같은 상품의 옵션이 모두 바뀐다
    short_name: Name | None = None  # 짧은 이름. 같은 상품의 옵션이 모두 바뀐다
    option_name: Name | None = None  # 옵션
    supplier_id: Id | None = None  # 늘 사는 거래처
    sales_qty: Amount = None  # 기간 동안 팔린 수량
    sales_days: Literal[1, 7, 30] = None  # 그 기간
    unit_price: Price | None = None  # 단가
    box_size: OrderQty | None = None  # 한 박스에 몇 개

    @model_validator(mode="after")
    def check_pair(self) -> Self:
        """ "일주일에 70개"처럼 개수와 기간은 함께 보내야 뜻이 있다."""
        if (self.sales_qty is None) != (self.sales_days is None):
            raise ValueError("판매 수량과 기간을 함께 보내 주세요")
        return self


class Assign(BaseModel):
    """상품 여러 개의 거래처를 한꺼번에 정한다."""

    supplier_id: Id
    product_ids: Rows[Id]


def check_group_name(groups: Iterable[ProductGroup], changed: ProductGroup) -> None:
    """거래처에 보낼 이름이 다른 상품과 같으면 막는다. 어느 상품인지 구분할 수 없다."""
    names = {changed.name, changed.short_name or clean_name(changed.name)}  # 원래 이름, 보낼 이름
    for other in groups:
        if other is not changed and names & {
            other.name,
            other.short_name or clean_name(other.name),
        }:
            raise AppError(409, "DUPLICATE_NAME", "다른 상품과 이름이 같아져요. 다르게 적어 주세요")


@router.get("/products")
def list_products(me: Me, db: DB) -> dict:
    """상품 목록(이름순). 안 파는 상품도 들어 있다."""
    return views(db, me, seoul_today())


@router.post("/products")
def add_products(body: ProductsIn, me: Me, db: DB, once: RunOnce) -> dict:
    """상품을 여러 개 넣는다. 하나라도 틀리면 모두 넣지 않는다."""

    def work() -> dict:
        today = seoul_today()
        hints = [set_hint(item.name, item.option_name) for item in body.items]  # 이름별 세트 표시
        need_answer([
            {"index": index} for index, (item, (candidate, _)) in enumerate(zip(body.items, hints, strict=True))
            if candidate and item.shelf_qty is not None and not item.set_answer  # 센 상품만 묻는다
        ])
        check_unusual(
            (
                {"index": index},  # 아직 번호가 없어 몇 번째 줄인지로 알린다
                stock_of(item.shelf_qty, item.unshipped_qty),
                Fraction(item.sales_qty, item.sales_days),
            )
            for index, item in enumerate(body.items)
            if item.shelf_qty is not None and not item.confirm_unusual
        )
        groups = {group.name: group for group in db.scalars(scoped(me.workspace_id, ProductGroup))}
        for item in body.items:  # 처음 보는 이름이면 상품 이름 줄을 먼저 만든다
            if item.name not in groups:
                group = ProductGroup(workspace_id=me.workspace_id, name=item.name)
                check_group_name(groups.values(), group)
                db.add(group)
                groups[item.name] = group
        db.flush()  # 이름 줄의 번호를 받는다
        taken = {
            (product.group_id, clean_option(product.option_name or ""))
            for product in db.scalars(scoped(me.workspace_id, Product))
        }  # 이미 있는 이름과 옵션. 보낼 글에서 같아지면 구분할 수 없어 정리한 값으로 견준다
        added = []
        for item in body.items:
            key = (groups[item.name].id, clean_option(item.option_name or ""))
            if key in taken:  # 이미 있거나 이 요청 안에 두 번 있다
                raise duplicate_product()
            taken.add(key)
            added.append(
                Product(
                    workspace_id=me.workspace_id,
                    group_id=key[0],
                    option_name=item.option_name,
                    sales_answer_qty=item.sales_qty,
                    sales_answer_days=item.sales_days,
                )
            )
        db.add_all(added)
        db.flush()  # 상품 번호를 받는다
        for product, item, (candidate, hint) in zip(added, body.items, hints, strict=True):
            if item.shelf_qty is not None:  # 센 상품만 기록한다
                if candidate and item.set_answer:  # 이미 답한 단위로 계산한다
                    factor = item.set_answer.factor(hint)  # 한 건에 빠지는 수량
                    add_rule(db, me.workspace_id, product.id, item.set_answer.unit, factor)
                add_count(
                    db, me, today, product.id, item.shelf_qty, item.unshipped_qty, clock.now()
                )
        return views(db, me, today, [product.id for product in added])

    return once(body, work)


def duplicate_product() -> AppError:
    """이름과 옵션이 모두 같은 상품이 이미 있다."""
    return AppError(409, "DUPLICATE_PRODUCT", "같은 이름과 옵션의 상품이 이미 있어요")


@router.get("/products/{product_id}")
def read_product(product_id: int, me: Me, db: DB) -> dict:
    """상품 하나와 그 재고 내역."""
    today = seoul_today()
    product = get_owned(me.workspace_id, db, Product, product_id)
    return {
        **views(db, me, today, [product.id])["products"][0],
        "history": history_rows(db, me.workspace_id, today, product_ids=[product.id]),
        "mall_items": mall_names(db, product),
    }


@router.patch("/products/{product_id}")
def change_product(product_id: int, body: ProductChange, me: Me, db: DB, once: RunOnce) -> dict:
    """상품을 고친다. 이름과 짧은 이름은 같은 상품의 옵션이 함께 쓴다."""

    def work() -> dict:
        product = get_owned(me.workspace_id, db, Product, product_id)
        group = get_owned(me.workspace_id, db, ProductGroup, product.group_id)
        sent = body.model_dump(exclude_unset=True)  # 보낸 칸만
        if sent.get("supplier_id") is not None:  # 다른 사업장의 거래처면 여기서 막힌다
            check_ref(me.workspace_id, db, Supplier, sent["supplier_id"], "supplier_id")
        if "sales_qty" in sent:  # 표의 칸 이름으로 바꾼다
            sent["sales_answer_qty"] = sent.pop("sales_qty")
            sent["sales_answer_days"] = sent.pop("sales_days")
        settle(db, product, sent)  # 직접 저장한 칸은 배운 값이 아니다
        for name, value in sent.items():
            setattr(group if name in ("name", "short_name") else product, name, value)
        if "name" in sent or "short_name" in sent:
            check_group_name(db.scalars(scoped(me.workspace_id, ProductGroup)), group)
        if "option_name" in sent:
            siblings = scoped(me.workspace_id, Product).where(Product.group_id == group.id)
            names = [clean_option(row.option_name or "") for row in db.scalars(siblings)]  # 고친 것까지 모두
            if names.count(clean_option(product.option_name or "")) > 1:
                raise duplicate_product()
        return views(db, me, seoul_today(), [product.id])["products"][0]

    return once(body, work)


@router.post("/products/assign")
def assign(body: Assign, me: Me, db: DB, once: RunOnce) -> dict:
    """고른 상품의 거래처를 한꺼번에 정한다. 다음에도 그 거래처로 묶인다."""

    def work() -> dict:
        supplier = check_ref(me.workspace_id, db, Supplier, body.supplier_id, "supplier_id")
        shop = read_shop(db, me.workspace_id, seoul_today(), body.product_ids)
        for facts in shop.values():
            facts.product.supplier_id = supplier.id
        return {"ok": True}

    return once(body, work)


@router.post("/products/{product_id}/stop")
def stop(product_id: int, me: Me, db: DB, once: RunOnce) -> dict:
    """이제 안 팔아요. 제안과 재고 질문을 멈춘다. 오는 중인 주문과 기록은 그대로 둔다."""

    def work() -> dict:
        product = get_owned(me.workspace_id, db, Product, product_id)
        line = db.scalar(
            scoped(me.workspace_id, PurchaseOrderLine).where(
                PurchaseOrderLine.product_id == product.id, PurchaseOrderLine.status == "approved"
            )
        )  # 아직 안 보낸 글에 든 줄. 상품마다 하나뿐이다
        if line:  # 그냥 멈추면 안 팔 상품이 글에 남아 그대로 주문하게 된다
            raise AppError(
                409,
                "ALREADY_APPROVED",
                "아직 안 보낸 글에 있어요. 글에서 먼저 빼 주세요",
                [{"product_id": product.id, "order_id": line.order_id}],
            )
        product.stop(seoul_today())
        close_open(db, me.workspace_id, [product.id], "ended")
        return views(db, me, seoul_today(), [product.id])["products"][0]

    return once(None, work)


@router.post("/products/{product_id}/restart")
def restart(product_id: int, me: Me, db: DB, once: RunOnce) -> dict:
    """다시 팔기. 다음에 오늘 화면을 열 때 다시 계산한다."""

    def work() -> dict:
        product = get_owned(me.workspace_id, db, Product, product_id)
        product.restart()
        return views(db, me, seoul_today(), [product.id])["products"][0]

    return once(None, work)
