"""사업장 기본값과 거래처 주소들."""

from datetime import date  # 날짜
from typing import Literal  # 정해 둔 값만 받게 하는 타입

from fastapi import APIRouter  # 주소 묶음
from pydantic import BaseModel  # 요청 내용의 모양
from sqlalchemy.orm import Session  # DB 작업 단위

from app.auth.router import read_me  # 사업장 기본값을 보여 주는 함수
from app.auth.session import LoginUser, Me  # 로그인한 사람
from app.calc.delivery import DeliveryRule, arrival_date, wait_days  # 도착일 계산
from app.clock import seoul_today  # 한국 날짜로 오늘
from app.db import DB  # 요청마다 빌리는 DB 작업 단위
from app.errors import AppError  # 업무 오류
from app.idempotency import RunOnce  # 한 번만 처리하기
from app.models import Supplier, Workspace  # 표
from app.shop.facts import counts_weekends, delivery_rule, first, supplier_closed_days  # 도착 규칙
from app.shop.fields import Days, Id, Name, Price  # 칸의 조건
from app.shop.learn import settle  # 배운 값 굳히기
from app.tenant import get_owned, scoped  # 우리 사업장 것만 찾기

router = APIRouter(prefix="/api")  # 모든 주소가 /api로 시작한다


class WorkspaceChange(BaseModel):
    """고칠 칸만 보낸다. 안 보낸 칸은 그대로 두므로 처음 값 None은 쓰이지 않는다."""

    name: Name = None  # 보낼 글에 넣는 가게 이름
    safety_days: Literal[1, 3, 7] = None  # 여유 일수
    span_days: Days = None  # 며칠치
    lead_days: Days = None  # 며칠 만에 오는지
    count_weekends: bool = None  # 걸리는 날에 주말도 넣어 세는지
    delivers_weekend: bool = None  # 주말에도 오는지


class SupplierChange(BaseModel):
    """거래처에서 고칠 칸. 이름 말고는 null을 보내면 비워서 사업장 값을 쓴다."""

    name: Name = None  # 거래처 이름
    lead_days: Days | None = None  # 며칠 만에 오는지
    count_weekends: bool | None = None  # 걸리는 날에 주말도 넣어 세는지
    delivers_weekend: bool | None = None  # 주말에도 오는지
    span_days: Days | None = None  # 이 거래처에서 며칠치를 살지
    min_order_amount: Price | None = None  # 최소 주문 금액


class SupplierIn(SupplierChange):
    """새 거래처. 이름은 꼭 있어야 한다."""

    name: Name


def sent_values(body: BaseModel) -> dict:
    """보낸 칸만 고른다. 걸리는 날만 왔으면 주말을 넣어 센 날수인지 함께 정한다."""
    values = body.model_dump(exclude_unset=True)
    if "lead_days" in values and values.get("count_weekends") is None:
        lead = values["lead_days"]  # 답한 날수. 비웠으면 세는 방법도 비운다
        values["count_weekends"] = None if lead is None else counts_weekends(lead)
    return values


def supplier_view(supplier: Supplier, workspace: Workspace, today: date) -> dict:
    """거래처와, 지금 주문하면 언제 오는지."""
    names = ("id", "name", "lead_days", "count_weekends", "delivers_weekend", "span_days")
    rule = delivery_rule(workspace, supplier)  # 비어 있는 칸은 사업장 값으로 센다
    return {
        **{name: getattr(supplier, name) for name in names},  # 비어 있으면 null 그대로
        "min_order_amount": supplier.min_order_amount,
        "arrival_on": rule and arrival_date(today, rule),
        "wait_days": rule and wait_days(today, rule),
    }


@router.patch("/workspace")
def change_workspace(body: WorkspaceChange, me: Me, db: DB, once: RunOnce) -> dict:
    """사업장 기본값을 고친다. 답은 /api/me와 같다."""

    def work() -> dict:
        workspace = db.get_one(Workspace, me.workspace_id)  # 로그인 정보의 사업장만 고친다
        for name, value in sent_values(body).items():
            setattr(workspace, name, value)
        return read_me(me, db)

    return once(body, work)


@router.get("/arrival")
def preview_arrival(
    me: Me, db: DB, lead_days: Days, count_weekends: bool | None = None, delivers_weekend: bool = False,
    supplier_id: Id | None = None,  # 저장한 거래처를 고칠 때만 받는다
) -> dict:
    """저장하기 전에 "오늘 주문하면 월요일에 와요"를 보여 준다."""
    count = first(count_weekends, counts_weekends(lead_days))  # 안 고르면 날수로 정한다
    supplier = get_owned(me.workspace_id, db, Supplier, supplier_id) if supplier_id is not None else None  # 로그인한 사업장의 거래처만 본다
    rule = DeliveryRule(lead_days, count, delivers_weekend, supplier_closed_days(supplier))  # 고쳐 보는 날수에도 쉬는 날을 적용한다
    today = seoul_today()
    return {
        "ordered_on": today,
        "arrival_on": arrival_date(today, rule),
        "wait_days": wait_days(today, rule),
        "count_weekends": count,
    }


@router.get("/suppliers")
def list_suppliers(me: Me, db: DB) -> dict:
    """거래처 목록(이름순)."""
    workspace = db.get_one(Workspace, me.workspace_id)
    rows = db.scalars(scoped(me.workspace_id, Supplier).order_by(Supplier.name, Supplier.id))
    today = seoul_today()  # 이번 요청의 날짜를 한 번 구한다
    return {"suppliers": [supplier_view(row, workspace, today) for row in rows]}  # 도착일도 보낸다


def save_supplier(db: Session, me: LoginUser, supplier: Supplier, values: dict) -> dict:
    """새 거래처나 고친 거래처를 저장한다. 같은 이름이 있으면 막는다."""
    if "name" in values:
        same = db.scalar(
            scoped(me.workspace_id, Supplier).where(
                Supplier.name == values["name"], Supplier.id.is_distinct_from(supplier.id)
            )
        )  # 이름이 같은 다른 거래처
        if same:
            message = "같은 이름의 거래처가 이미 있어요"
            raise AppError(409, "DUPLICATE_SUPPLIER", message, {"id": same.id})
    for name, value in values.items():
        setattr(supplier, name, value)
    db.add(supplier)
    db.flush()  # 새 거래처면 번호를 받는다
    return supplier_view(supplier, db.get_one(Workspace, me.workspace_id), seoul_today())  # 저장 결과


@router.post("/suppliers")
def add_supplier(body: SupplierIn, me: Me, db: DB, once: RunOnce) -> dict:
    """거래처를 만든다."""
    new = Supplier(workspace_id=me.workspace_id)
    return once(body, lambda: save_supplier(db, me, new, sent_values(body)))


@router.patch("/suppliers/{supplier_id}")
def change_supplier(supplier_id: int, body: SupplierChange, me: Me, db: DB, once: RunOnce) -> dict:
    """거래처를 고친다. 제안은 오늘 화면을 열 때 새 값으로 다시 계산된다."""

    def work() -> dict:
        supplier = get_owned(me.workspace_id, db, Supplier, supplier_id)
        values = sent_values(body)
        settle(db, supplier, values)  # 직접 저장한 칸은 배운 값이 아니다
        return save_supplier(db, me, supplier, values)

    return once(body, work)
