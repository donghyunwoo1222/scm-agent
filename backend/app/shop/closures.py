"""거래처의 쉬는 날을 적고, 영향받는 주문을 미리 본다."""

from dataclasses import asdict, replace  # 날짜 묶음을 답에 넣고 규칙을 복사한다
from datetime import date  # 날짜

from fastapi import APIRouter  # 주소 묶음
from pydantic import BaseModel  # 요청 모양
from sqlalchemy import select  # 찾는 문장
from sqlalchemy.orm import Session  # DB 작업 단위

from app.auth.session import Me  # 로그인한 사람
from app.calc.closures import (
    ClosureWindow,  # 쉬기 전 주문할 수 있는 기간
    closed_days,  # 달력에서 쉬는 날짜
    closure_delays,  # 기존 주문이 늦어질 가능성
    closure_window,  # 쉬기 전 주문 마감일 계산
)
from app.calc.delivery import DeliveryRule  # 도착 규칙
from app.clock import seoul_today  # 한국 날짜로 오늘
from app.db import DB  # 요청의 DB 작업 단위
from app.errors import AppError  # 업무 오류
from app.idempotency import RunOnce  # 바꾸는 일은 한 번만 한다
from app.models import (
    Product,
    PurchaseOrder,
    PurchaseOrderLine,
    Supplier,
    SupplierClosure,
    Workspace,
)
from app.shop.facts import delivery_rule, read_shop  # 저장된 자료로 계산한다
from app.shop.fields import Id, invalid  # 번호와 잘못된 칸 표시
from app.shop.order_views import full_name, read_lines  # 발주서 상품 이름과 수량
from app.shop.views import item_key  # 상품 번호와 이름
from app.tenant import get_owned, scoped  # 우리 사업장 자료만 읽는다

router = APIRouter(prefix="/api/suppliers/{supplier_id}/closures")  # 거래처의 쉬는 날 주소
MAX_CLOSURE_DAYS = 365  # [임시] 한 번에 쉬는 날은 최대 365일


class ClosureDates(BaseModel):
    """달력에서 고른 앞뒤 날짜."""

    start_on: date  # 쉬는 첫날
    end_on: date  # 쉬는 끝날


class ChangeClosure(BaseModel):
    """고치거나 지우거나 되돌릴 때 보내는 값."""

    start_on: date | None = None  # 안 보내면 앞 날짜 그대로
    end_on: date | None = None  # 안 보내면 뒤 날짜 그대로
    deleted: bool | None = None  # 안 보내면 지금 상태 그대로


def check_range(start: date, end: date) -> None:
    """달력 범위가 맞는지 확인한다."""
    if end < start:  # 앞뒤 순서가 뒤집혔다
        raise invalid("end_on", "끝나는 날은 시작하는 날부터 골라 주세요")
    if (end - start).days >= MAX_CLOSURE_DAYS:  # 지나치게 긴 범위는 계산하지 않는다
        raise invalid("end_on", "쉬는 날은 한 번에 365일까지 적어 주세요")
    if start.year < 3 or end.year > 9996:  # 앞뒤 배송일 계산이 날짜 범위를 넘지 않게 한다
        raise invalid("start_on", "달력에서 다른 날짜를 골라 주세요")


def closure_view(row: SupplierClosure, window: ClosureWindow | None, today: date) -> dict:
    """쉬는 날과 주문 일정을 보여 준다."""
    return {  # 날짜는 달력 값 그대로 보낸다
        "id": row.id, "start_on": row.start_on, "end_on": row.end_on,
        "days": (row.end_on - row.start_on).days + 1,
        **(asdict(window) if window else {}),  # 마지막 주문일과 알림일을 쉬는 날과 함께 보낸다
        "alerting": bool(window and window.alerting(today)),
    }


def current_row(db: Session, supplier: Supplier, closure_id: int) -> SupplierClosure:
    """다른 거래처나 앞에서 이미 바뀐 기록은 고치지 않는다."""
    row = get_owned(supplier.workspace_id, db, SupplierClosure, closure_id)  # 로그인 사업장 확인
    if row.supplier_id != supplier.id:  # 같은 사업장의 다른 거래처도 막는다
        raise AppError(404, "NOT_FOUND", "쉬는 날을 찾을 수 없어요")
    if row not in supplier.current_closures:  # 화면을 열어 둔 동안 다른 기기에서 바꿨다
        raise AppError(409, "CLOSURE_CHANGED", "쉬는 날이 바뀌었어요. 화면을 새로 열어 주세요")
    return row  # 지금 쓰는 줄


def saved_view(supplier: Supplier, rule: DeliveryRule | None, today: date) -> dict:
    """현재 기록과 되돌릴 수 있는 기록을 모은다."""
    rows = supplier.current_closures  # 각 휴일에서 마지막으로 적은 줄
    return {
        "today": today,
        "closures": [closure_view(row, closure_window(row.start_on, rule) if rule else None, today) for row in rows if not row.deleted],  # 살아 있는 휴일의 마감일도 보낸다
        "deleted": [closure_view(row, None, today) for row in rows if row.deleted],  # 지운 휴일에는 알림을 붙이지 않는다
        "history_count": len(supplier.closures),
    }


def delayed_orders(db: Session, supplier: Supplier, rule: DeliveryRule | None, today: date) -> list[dict]:
    """아직 오지 않았고 쉬는 날 때문에 늦어질 수 있는 상품."""
    if rule is None or not rule.closed:  # 쉬는 날의 영향을 계산할 수 없다
        return []  # 해당 상품이 없다
    workspace_id = supplier.workspace_id  # 로그인 정보에서 받은 거래처의 사업장
    order_ids = select(PurchaseOrderLine.order_id).where(  # 예정일이 지나지 않은 오는 중 줄
        PurchaseOrderLine.workspace_id == workspace_id,
        PurchaseOrderLine.status == "ordered", PurchaseOrderLine.due_on >= today,
    )
    orders = db.scalars(scoped(workspace_id, PurchaseOrder).where(  # 이 거래처에 보낸 주문
        PurchaseOrder.supplier_id == supplier.id, PurchaseOrder.id.in_(order_ids),
    ).order_by(PurchaseOrder.id)).all()
    lines = read_lines(db, workspace_id, [order.id for order in orders])  # 상품 이름과 남은 수량
    return [
        {"order_id": order.id, "line_id": row.line.id, "due_on": row.line.due_on,
         "name": full_name(row.name, row.product.shown_option)}
        for order in orders for row in lines[order.id]
        if row.line.status == "ordered" and row.left > 0
        and closure_delays(order.ordered_on, row.line.due_on, rule, today)
    ]


@router.get("")
def get_closures(
    supplier_id: Id, me: Me, db: DB, start_on: date | None = None, end_on: date | None = None,
    replaces: Id | None = None,
) -> dict:
    """저장된 쉬는 날을 보거나 새 범위의 주문 날짜를 미리 본다."""
    supplier = get_owned(me.workspace_id, db, Supplier, supplier_id)  # 로그인한 사업장
    workspace = db.get_one(Workspace, me.workspace_id)  # 사업장의 기본 도착 규칙
    today = seoul_today()  # 이번 요청의 오늘
    if replaces is not None:  # 고치는 중이면 가리킨 기록부터 확인한다
        current_row(db, supplier, replaces)
    if start_on is None and end_on is None:  # 달력에서 새 범위를 고르는 중이 아니다
        return saved_view(supplier, delivery_rule(workspace, supplier), today)
    if start_on is None or end_on is None:  # 한 날짜만 보낸 요청은 범위를 알 수 없다
        raise invalid("end_on", "쉬는 첫날과 끝날을 모두 골라 주세요")
    check_range(start_on, end_on)  # 앞뒤 날짜를 확인한다
    rule = delivery_rule(workspace, supplier, replaces=replaces)  # 고치기 전 날짜는 뺀다
    if rule:  # 걸리는 날을 알 때만 계산한다
        rule = replace(rule, closed=rule.closed | closed_days(start_on, end_on))  # 이번 선택을 더한다
    preview = SupplierClosure(start_on=start_on, end_on=end_on, deleted=False)  # 저장하지 않는 줄
    window = closure_window(start_on, rule) if rule else None  # 쉬기 전 주문할 수 있는 날짜를 찾는다
    return {"preview": closure_view(preview, window, today)}  # 계산한 날짜만 보여 준다


def append_closure(db: Session, supplier: Supplier, row: SupplierClosure, today: date) -> dict:
    """이력을 더하고, 미리 주문할 상품과 오는 중인 상품을 찾아 준다."""
    check_range(row.start_on, row.end_on)  # 저장 전에도 달력 범위를 확인한다
    db.add(row)  # 새 줄로 남긴다
    db.flush()  # 번호를 받아 화면에 보낸다
    db.expire(supplier, ["closures"])  # 새 줄까지 다시 읽는다
    workspace_id = supplier.workspace_id  # 로그인 정보에서 찾은 사업장
    rule = delivery_rule(db.get_one(Workspace, workspace_id), supplier)  # 바뀐 도착 규칙
    window = closure_window(row.start_on, rule) if rule and not row.deleted else None  # 상품을 고르는 기간
    view = closure_view(row, window, today)  # 바꾼 날짜와 알림 시점
    advance = []  # 미리 주문할 상품
    if window and today <= window.last_order_on:  # 쉬기 전에 받을 수 있다
        ids = db.scalars(scoped(workspace_id, Product).where(Product.supplier_id == supplier.id)
                         .with_only_columns(Product.id)).all()  # 이 거래처의 상품 번호
        for facts in read_shop(db, workspace_id, today, ids).values():  # 재고 숫자는 읽기만 한다
            if facts.advances_for(window):  # 예상 품절 전에 미리 받아야 한다
                advance.append({**item_key(facts), "stockout_on": facts.usual.result.stockout_on})
    return saved_view(supplier, rule, today) | {  # 고친 기록과 영향받는 상품을 함께 보낸다
        "changed": view, "advance": advance, "delayed": delayed_orders(db, supplier, rule, today),
    }


@router.post("")
def add_closure(supplier_id: Id, body: ClosureDates, me: Me, db: DB, once: RunOnce) -> dict:
    """새로운 쉬는 날을 적는다."""
    def work() -> dict:
        supplier = get_owned(me.workspace_id, db, Supplier, supplier_id)  # 로그인한 사업장
        row = SupplierClosure(workspace_id=me.workspace_id, supplier_id=supplier.id,
                              deleted=False, **body.model_dump())  # 새 기록
        return append_closure(db, supplier, row, seoul_today())  # 오늘 날짜로 계산한다

    return once(body, work)  # 버튼을 두 번 눌러도 한 번만 적는다


@router.patch("/{closure_id}")
def change_closure(
    supplier_id: Id, closure_id: Id, body: ChangeClosure, me: Me, db: DB, once: RunOnce,
) -> dict:
    """쉬는 날을 고치거나 지웠다가 되돌린다."""
    def work() -> dict:
        supplier = get_owned(me.workspace_id, db, Supplier, supplier_id)  # 로그인한 사업장
        old = current_row(db, supplier, closure_id)  # 화면에서 본 기록
        row = SupplierClosure(  # 예전 줄을 남기고 새 줄을 잇는다
            workspace_id=me.workspace_id, supplier_id=supplier.id, previous_id=old.id,
            start_on=body.start_on or old.start_on, end_on=body.end_on or old.end_on,
            deleted=old.deleted if body.deleted is None else body.deleted,
        )
        return append_closure(db, supplier, row, seoul_today())  # 바뀐 기록으로 다시 계산한다

    return once(body, work)  # 두 번 와도 같은 답을 보낸다
