"""승인과 직접 적은 주문. 발주서를 새로 만드는 두 가지 길이다. 01 문서 6-1절."""

from datetime import date  # 날짜
from typing import Literal, Self  # 정해 둔 값만 받게 하는 타입, 자기 자신 타입

from fastapi import APIRouter  # 주소 묶음
from pydantic import BaseModel, model_validator  # 요청 내용의 모양, 칸을 함께 확인하기
from sqlalchemy.orm import Session  # DB 작업 단위

from app import clock  # 지금 시각
from app.auth.session import LoginUser, Me  # 로그인한 사람
from app.clock import seoul_today  # 한국 날짜로 오늘
from app.db import DB  # 요청마다 빌리는 DB 작업 단위
from app.errors import AppError  # 업무 오류
from app.idempotency import RunOnce  # 한 번만 처리하기
from app.models import PurchaseOrder, PurchaseOrderLine, Suggestion, Supplier  # 표
from app.shop.facts import DUE, Facts, Plan, first, read_shop  # 상품에 대해 읽고 계산한 것
from app.shop.fields import Amount, Id, OrderQty, Price, Rows, check_due, invalid  # 칸의 조건
from app.shop.holds import end_holds  # 보류 끝내기
from app.shop.lines import add_lines, already_approved, change_line, remember  # 줄 바꾸기
from app.shop.order_views import order_view  # 발주서 보여 주기
from app.shop.orders import expected_due, rule_to_keep  # 도착 예정일, 그때의 규칙
from app.shop.set_rules import SetUnit  # 재고를 세는 단위
from app.shop.suggestions import replace_open, save_suggestion  # 제안 저장
from app.tenant import check_ref  # 우리 사업장 것만 찾기

router = APIRouter(prefix="/api/orders")  # 모두 /api/orders로 시작한다


class ApproveItem(BaseModel):
    """승인할 상품 하나."""

    product_id: Id
    seen_qty: Amount  # 화면에 보인 수량
    seen_basis: Literal["due", "weekend_ahead", "soon", "moved"]  # 화면에 보인 이유
    qty: OrderQty  # 사용자가 정한 수량
    unit_price: Price | None = None  # 이번에 적은 단가. 없으면 늘 사는 곳일 때만 알던 값을 쓴다
    box_size: OrderQty | None = None  # 이번에 적은 박스

    @model_validator(mode="after")
    def check_box(self) -> Self:
        """박스를 새로 적었으면 수량이 그 박스에 맞아야 한다."""
        if self.box_size and self.qty % self.box_size:
            raise ValueError("수량이 박스에 맞지 않아요")
        return self


class Approve(BaseModel):
    """거래처 한 곳의 승인."""

    supplier_id: Id
    items: Rows[ApproveItem]
    asks_price: bool = False  # 가격 묻는 글을 만들지. "가격 없이 주문하기"면 거짓이다


class DirectLine(BaseModel):
    """직접 주문한 상품 하나."""

    product_id: Id
    qty: OrderQty
    unit_price: Price | None = None
    approved: Literal["same", "separate"] | None = None  # "승인해 둔 170개, 이 주문인가요?"의 답
    from_suggestion: bool = False  # "이미 주문했어요"로 적었는지
    seen_unit: SetUnit | None = None  # 화면에서 본 단위. 보낸 적이 없으면 견주지 않는다


class Direct(BaseModel):
    """이미 주문했어요, 직접 주문 적기."""

    supplier_id: Id
    ordered_on: date  # 주문한 날
    due_on: date | None = None  # 들은 도착일. 없으면 규칙으로 센다
    lines: Rows[DirectLine]


def check_plans(
    shop: dict[int, Facts], supplier: Supplier, items: list[ApproveItem]
) -> dict[int, Plan]:
    """승인 직전에 다시 계산해 화면에서 본 것과 같은지 확인한다."""
    done = [shop[item.product_id].approved for item in items if shop[item.product_id].approved]
    if done:  # 다른 기기에서 먼저 승인했다
        raise already_approved(done)
    if any(shop[item.product_id].supplier is None for item in items):
        raise AppError(409, "ASSIGN_FIRST", "어디에서 사는 상품인지 먼저 정해 주세요")
    other = [  # 원래 거래처가 아닌데 "이번만 다른 곳에서"를 고른 것도 아니다
        {"product_id": item.product_id, "supplier_id": shop[item.product_id].supplier.id}
        for item in items
        if shop[item.product_id].supplier is not supplier and item.seen_basis != "moved"
    ]
    if other:
        message = "그 사이에 상품의 거래처가 바뀌었어요. 화면을 새로 열어 주세요"
        raise AppError(409, "CHANGED_ELSEWHERE", message, other)
    asked = [
        {"product_id": line.product_id, "order_id": line.order_id, "line_id": line.id}
        for item in items
        for line, _ in shop[item.product_id].questions
    ]
    if asked:  # 이미 왔는데 기록만 잊었으면 두 번 주문하게 된다
        raise AppError(409, "ASK_DUE", "전에 주문한 물건이 왔는지 먼저 알려 주세요", asked)
    plans, changed = {}, []
    for item in items:
        facts = shop[item.product_id]
        plan = facts.plan(supplier, moved=item.seen_basis == "moved")
        now = plan.result.order_qty if plan else 0  # 계산할 수 없으면 주문할 것도 없다
        if item.seen_basis in DUE and (plan is None or plan.basis not in DUE):
            now = 0  # 수량이 나와도 아직 주문할 때가 아니다
        if now == 0 or now != item.seen_qty:
            changed.append({"product_id": item.product_id, "before": item.seen_qty, "now": now})
        plans[item.product_id] = plan
    if changed:
        gone = all(row["now"] == 0 for row in changed)  # 모두 필요 없어졌는지
        message = "이제 주문하지 않아도 돼요" if gone else "수량이 달라졌어요. 다시 확인해 주세요"
        raise AppError(409, "PLAN_CHANGED", message, changed)
    return plans


def finish_holds(db: Session, me: LoginUser, supplier: Supplier, many: list[Facts]) -> None:
    """주문하기로 했으니 미룬 것을 끝낸다. 안 끝내면 다음 제안이 늦어진다."""
    ids = [facts.product.id for facts in many]
    end_holds(db, me.workspace_id, ids, ["later", "skip_once"])
    # 다른 곳에서 샀으면 원래 거래처에는 아직 물건이 없다
    usual = [facts.product.id for facts in many if facts.supplier in (None, supplier)]
    end_holds(db, me.workspace_id, usual)


@router.post("/approve")
def approve(body: Approve, me: Me, db: DB, once: RunOnce) -> dict:
    """제안을 승인해 발주서를 만든다. 아직 '오는 중'은 아니다."""

    def work() -> dict:
        today = seoul_today()
        supplier = check_ref(me.workspace_id, db, Supplier, body.supplier_id, "supplier_id")
        shop = read_shop(db, me.workspace_id, today, [item.product_id for item in body.items])
        plans = check_plans(shop, supplier, body.items)
        finish_holds(db, me, supplier, list(shop.values()))
        order = PurchaseOrder(
            workspace_id=me.workspace_id, supplier_id=supplier.id, approved_at=clock.now()
        )
        db.add(order)
        # 오늘 계산한 제안만 이어 쓴다. 때가 되기 전에 넣었거나 옮긴 상품은 새로 적는다
        for item in body.items:
            keep = today if plans[item.product_id].basis in DUE else None
            replace_open(db, [shop[item.product_id]], keep)
        lines = []
        for item in body.items:
            facts, plan = shop[item.product_id], plans[item.product_id]
            suggestion = save_suggestion(db, facts, plan, final_qty=item.qty)
            db.flush()  # 발주서와 제안의 번호를 받는다
            price = first(item.unit_price, facts.price_at(supplier))
            remember(facts.product, supplier.id, item.unit_price, item.box_size)
            lines.append(
                PurchaseOrderLine(
                    workspace_id=me.workspace_id,
                    order_id=order.id,
                    product_id=item.product_id,
                    suggestion_id=suggestion.id,
                    qty=item.qty,
                    stock_unit=facts.stock_unit,  # 주문 당시 단위를 고정한다
                    unit_price=price,
                    status="approved",
                )
            )
        # 가격을 모두 알면 물을 것이 없으니 보통 주문이다
        order.asks_price = body.asks_price and any(line.unit_price is None for line in lines)
        add_lines(db, me, "approve", lines)
        return order_view(db, me.workspace_id, order)

    return once(body, work)


@router.post("/direct")
def direct(body: Direct, me: Me, db: DB, once: RunOnce) -> dict:
    """이미 한 주문을 적는다. 바로 '오는 중'이 된다."""

    def work() -> dict:
        today = seoul_today()
        supplier = check_ref(me.workspace_id, db, Supplier, body.supplier_id, "supplier_id")
        shop = read_shop(db, me.workspace_id, today, [line.product_id for line in body.lines])
        if body.ordered_on > today:
            raise invalid("ordered_on", "주문한 날은 오늘까지 적을 수 있어요")
        check_due(body.due_on, today)
        for line in body.lines:  # 적는 동안 다른 기기에서 단위를 바꿨으면 10세트가 10개로 저장된다
            if "seen_unit" in line.model_fields_set and line.seen_unit != shop[line.product_id].stock_unit:
                raise AppError(409, "SET_UNIT_CHANGED", "재고를 세는 단위가 바뀌었어요. 다시 열어 주세요")
        waiting = [  # 승인해 둔 것과 같은 주문인지 아직 답하지 않은 상품
            {"product_id": old.product_id, "order_id": old.order_id, "qty": old.qty}
            for line in body.lines
            if (old := shop[line.product_id].approved) and line.approved is None
        ]
        if waiting:
            message = f"승인해 둔 {waiting[0]['qty']:,}{shop[waiting[0]['product_id']].unit_label}, 이 주문인가요?"
            raise AppError(409, "APPROVED_EXISTS", message, waiting)
        finish_holds(db, me, supplier, list(shop.values()))
        order = PurchaseOrder(
            workspace_id=me.workspace_id,
            supplier_id=supplier.id,
            ordered_on=body.ordered_on,
            rule=rule_to_keep(db, me, supplier),
        )
        db.add(order)
        db.flush()  # 발주서 번호를 받는다
        due = expected_due(db, me, supplier, body.ordered_on)
        if body.due_on:  # 들은 날짜가 있으면 그것을 쓴다
            due = {"due_on": body.due_on, "due_state": "confirmed", "due_answered_on": today}
        lines = []
        for line in body.lines:
            facts = shop[line.product_id]
            suggestion_id = link_suggestion(db, me, facts, line)
            price = first(line.unit_price, facts.price_at(supplier))
            remember(facts.product, supplier.id, line.unit_price)
            lines.append(
                PurchaseOrderLine(
                    workspace_id=me.workspace_id,
                    order_id=order.id,
                    product_id=line.product_id,
                    suggestion_id=suggestion_id,
                    qty=line.qty,
                    stock_unit=facts.stock_unit,  # 직접 주문도 당시 단위를 남긴다
                    unit_price=price,
                    status="ordered",
                    **due,
                )
            )
        add_lines(db, me, "order", lines)
        return order_view(db, me.workspace_id, order)

    return once(body, work)


def link_suggestion(db: Session, me: LoginUser, facts: Facts, line: DirectLine) -> int | None:
    """직접 적은 줄에 이을 제안을 고른다. 이을 것이 없으면 None."""
    old, row = facts.approved, None
    if old and line.approved == "same":  # 승인해 둔 것이 이 주문이면
        change_line(db, me, old, "cancel", status="cancelled")  # 글이 남아 또 보내지 않게 한다
        row = old.suggestion_id and db.get_one(Suggestion, old.suggestion_id)
        old.suggestion_id = None  # 제안은 새 줄로 옮긴다
    elif line.from_suggestion:  # 보고 있던 제안대로 이미 주문했으면
        row = facts.suggestion
    if not row:
        return None
    row.status, row.final_qty, row.responded_at = "approved", line.qty, clock.now()
    db.flush()  # 옛 줄에서 떼고 나서 새 줄에 잇는다
    return row.id
