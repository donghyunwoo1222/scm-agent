"""오늘 화면과 저장하지 않는 미리 보기."""

import re  # 글자 모양을 확인하는 도구
from collections import defaultdict  # 없는 칸을 처음 값으로 채우는 이름표
from collections.abc import Iterable  # 차례로 꺼낼 수 있는 것
from dataclasses import asdict  # 값 묶음을 이름표로 바꾼다
from datetime import date, timedelta  # 날짜와 날수
from typing import Annotated  # 타입에 조건을 덧붙이는 도구

from fastapi import APIRouter, Query  # 주소 묶음, 주소 뒤에 붙는 값
from sqlalchemy.orm import Session  # DB 작업 단위

from app.auth.session import Me  # 로그인한 사람
from app.calc.closures import closure_delays  # 쉬어서 늦어지는 주문
from app.calc.money import OrderTotal, order_total, short_of_minimum  # 금액 합계
from app.calc.notify import OLD_DAYS  # 판매 자료가 묵었다고 볼 날수
from app.clock import seoul_today  # 한국 날짜로 오늘
from app.db import DB  # 요청마다 빌리는 DB 작업 단위
from app.errors import AppError  # 업무 오류
from app.idempotency import lock_workspace  # 사업장 잠그기
from app.models import PurchaseOrder, Supplier, Workspace  # 표
from app.shop.facts import (  # 상품 자료와 계산
    Facts,
    Plan,
    delivery_rule,
    first,
    oldest_place,
    read_shop,
)
from app.shop.fields import Days, invalid  # 칸의 조건
from app.shop.order_views import approved_on, full_name  # 발주서를 보여 주는 함수
from app.shop.speed import refresh_speeds, speed_views  # 판매 속도 질문과 계산 비교
from app.shop.suggestions import refresh_suggestions  # 다시 계산해 저장하기
from app.shop.views import hold_view, item_key, item_view, recount_view, supplier_ref
from app.tenant import MAX_ID, check_ref, scoped  # 우리 사업장 것만 찾기

router = APIRouter(prefix="/api")  # 모든 주소가 /api로 시작한다

UPCOMING = 3  # 주문할 것이 없는 날 보여 줄 상품 수
RECOUNTS = 3  # 하루에 다시 세어 달라고 할 상품 수 [임시]


def total_of(plans: Iterable[Plan]) -> OrderTotal:
    """제안한 수량대로 살 때의 합계와 가격을 모르는 상품 수."""
    return order_total((plan.result.order_qty, plan.given.unit_price) for plan in plans)


def urgency(facts: Facts) -> tuple:
    """급한 순서. 주문할 마지막 날이 빠른 것부터, 모르면 맨 뒤.

    같으면 먼저 떨어지는 것부터, 그것도 같으면 이름순이다.
    """
    result = facts.usual.result
    last, empty = result.last_order_on, result.stockout_on
    return (last or date.max, empty or date.max, facts.name, facts.product.shown_option or "")


def group_view(items: list[Facts], shop: dict[int, Facts]) -> dict:
    """거래처 한 곳의 묶음. items는 급한 순서로 온다."""
    supplier, result = items[0].supplier, items[0].usual.result  # 날수는 같은 거래처라 모두 같다
    total = total_of(f.usual for f in items)
    minimum = supplier and supplier.min_order_amount  # 최소 주문 금액. 안 적었으면 None
    # 거래처를 모르는 상품끼리는 같은 거래처가 아니므로 함께 권하지 않는다
    same = [f for f in shop.values() if supplier and f.supplier is supplier]
    soon = [f for f in same if f.can_suggest and f.usual.basis == "soon"]
    waiting = [f.approved.order_id for f in same if f.approved]  # 승인했지만 주문 전인 발주서
    return {
        "supplier": supplier_ref(supplier),
        "arrival_on": result.arrival_on,
        "arrival_tomorrow_on": items[0].today + timedelta(days=1 + result.wait_tomorrow),  # 내일 주문
        "wait_today": result.wait_today,
        "wait_tomorrow": result.wait_tomorrow,
        "order_by": result.last_order_on,  # 가장 급한 상품의 마지막 날
        "urgent": any(f.usual.result.empty_days_if_ordered for f in items),
        "waiting_order_id": max(waiting, default=None),
        "total": asdict(total),
        "minimum": None
        if minimum is None
        else {"amount": minimum, "short_by": short_of_minimum(total, minimum)},
        "due_count": len(items),
        "items": [item_view(f, f.usual) for f in items],
        "soon": [item_view(f, f.usual) for f in sorted(soon, key=urgency)],
        "held": [{**item_key(f), **hold_view(f)} for f in same if f.on_hold and f.usual],
    }


def open_orders(db: Session, workspace_id: int, shop: dict[int, Facts]) -> dict:
    """주문 전 발주서, 오는 물건, "아직 안 왔나요?"."""
    before = defaultdict(list)  # 발주서마다 주문 전인 상품
    coming = defaultdict(list)  # 발주서마다 오는 중인 (상품, 줄, 남은 수량)
    for facts in shop.values():
        if facts.approved:
            before[facts.approved.order_id].append(facts)
        for line, left in facts.coming:
            coming[line.order_id].append((facts, line, left))
    orders = {
        row.id: row
        for row in db.scalars(
            scoped(workspace_id, PurchaseOrder).where(PurchaseOrder.id.in_([*before, *coming]))
        )
    }
    suppliers = {row.id: row for row in db.scalars(scoped(workspace_id, Supplier))}

    def head(order_id: int) -> dict:
        """어느 발주서인지."""
        supplier = suppliers.get(orders[order_id].supplier_id)
        return {"order_id": order_id, "supplier": supplier_ref(supplier)}

    waiting = [
        {
            **head(order_id),
            "line_count": len(many),
            "total": asdict(order_total((f.approved.qty, f.approved.unit_price) for f in many)),
            "approved_on": approved_on(orders[order_id]),
            "asks_price": orders[order_id].asks_price,
        }
        for order_id, many in sorted(before.items())
    ]
    arriving = []
    for order_id, rows in coming.items():
        facts, line, _ = min(rows, key=lambda row: row[1].due_on or date.max)  # 가장 먼저 올 상품
        order = orders[order_id]  # 실제로 주문한 거래처의 규칙을 쓴다
        rule = delivery_rule(facts.workspace, suppliers.get(order.supplier_id))  # 거래처가 바뀌어도 같다
        arriving.append(
            {
                **head(order_id),
                "ordered_on": orders[order_id].ordered_on,
                "due_on": line.due_on,
                "overdue": line.due_on is not None and line.due_on < facts.today,
                "due_state": line.due_state,
                "closure_delayed": any(  # 아직 오는 줄 가운데 하나라도 더 늦을 수 있다
                    closure_delays(order.ordered_on, pending.due_on, rule, facts.today)
                    for _, pending, _ in rows
                ),
                "line_count": len(rows),
                "first_item": full_name(facts.name, facts.product.shown_option),
                "qty": sum(left for _, _, left in rows),
            }
        )
    ask_due = [
        {
            "order_id": line.order_id,
            "line_id": line.id,
            "version": line.version,  # 답을 저장할 때 함께 보내는 번호
            "product_id": facts.product.id,
            "product_name": facts.name,
            "option_name": facts.product.shown_option,
            "qty": left,
            "due_on": line.due_on,
            **({"stock_unit": facts.stock_unit} if facts.stock_unit else {}),  # 세트로 세면 "10세트"라고 묻는다
        }
        for facts in shop.values()
        for line, left in facts.questions
    ]
    return {
        "waiting": waiting,
        "arriving": sorted(arriving, key=lambda row: (row["due_on"] or date.max, row["order_id"])),
        "ask_due": sorted(ask_due, key=lambda row: (row["due_on"] or date.min, row["line_id"])),
    }


def count_view(active: list[Facts]) -> dict:
    """ "64개 중 20개 세었어요". 안 팔리는 상품은 넣지 않는다 [임시]."""
    sold = [f for f in active if f.daily or f.set_pending]  # 요즘 팔리거나, 단위를 몰라 판매량을 못 낸 상품
    return {"total": len(sold), "counted": sum(f.count is not None and not f.set_pending for f in sold)}


def old_sales(db: Session, workspace_id: int, today: date) -> dict | None:
    """새 파일을 올려야 할 쇼핑몰과 자료가 묵은 날수. 아직 괜찮으면 None."""
    place = oldest_place(db, workspace_id, today)
    if place is None or place["days_old"] <= OLD_DAYS:
        return None
    return {"channel": place["channel"], "days_old": place["days_old"]}


def recount_ids(active: list[Facts], calm: list[Facts]) -> list[int]:
    """다시 셀 상품 번호. 재고를 많게 적은 상품은 주문할 때가 안 되어 보여 조용히 떨어진다."""
    # 센 지 오래된 상품 가운데 주문할 것은 승인 화면이 묻는다. 여기서는 지금 주문하지 않아도 되는 것만 본다
    asked = [f for f in calm if f.daily and f.count.happened_on < f.today
             and (f.stock.mismatch or recount_view(f))]
    asked.sort(key=lambda f: (not f.stock.mismatch, f.count.happened_on, urgency(f)))  # 안 맞는 것, 오래된 것부터
    done = sum(f.count is not None and f.count.happened_on == f.today for f in active)  # 오늘 이미 센 상품 수
    return [f.product.id for f in asked[: max(RECOUNTS - done, 0)]]


def today_view(db: Session, workspace_id: int, today: date, shop: dict[int, Facts]) -> dict:
    """오늘 화면에 줄 모양."""
    by_supplier = defaultdict(list)  # 거래처마다 오늘 제안할 상품
    for facts in sorted((f for f in shop.values() if f.wanted), key=urgency):
        by_supplier[facts.product.supplier_id].append(facts)  # 급한 거래처가 먼저 들어간다
    active = [f for f in shop.values() if f.product.status == "active"]
    notices = {  # 같은 거래처의 같은 휴일은 한 번만 알려 준다
        row.id: {"supplier_id": row.supplier_id, "start_on": row.start_on, "end_on": row.end_on,
                 "days": (row.end_on - row.start_on).days + 1}
        for facts in active for row in facts.closure_alerts
    }
    calm = [f for f in active if f.can_suggest and not f.wanted]  # 지금 주문하지 않아도 되는 상품
    dated = sorted(
        (f for f in calm if f.usual.result.next_due_on), key=lambda f: f.usual.result.next_due_on
    )
    return {
        "today": today,
        "groups": [group_view(items, shop) for items in by_supplier.values()],
        "closure_notices": sorted(notices.values(), key=lambda row: row["start_on"]),  # 알릴 휴일
        **open_orders(db, workspace_id, shop),
        "count": count_view(active),
        "recounts": recount_ids(active, calm),
        "old_sales": old_sales(db, workspace_id, today),
        "upcoming": []  # 주문할 것이 있는 날에는 보여 주지 않는다
        if by_supplier
        else [
            {
                **item_key(f),
                "next_due_on": f.usual.result.next_due_on,
                "days": (f.usual.result.next_due_on - today).days,
                "stock_expected": int(f.stock.quantity),
            }
            for f in dated[:UPCOMING]
        ],
        "calm_count": sum(f.stock.quantity >= 1 for f in calm),  # 다 떨어졌으면 넉넉한 것이 아니다
        # 상품마다 자료 기준일이 다르면 가장 오래된 날이다. 묵은 자료를 새것처럼 보이지 않게 한다
        "data_as_of": min((f.data_as_of for f in active if f.count), default=None),
    }


@router.get("/today")
def read_today(me: Me, db: DB) -> dict:
    """열 때마다 새로 계산해 저장하고 보여 준다."""
    lock_workspace(db, me.workspace_id)  # 두 기기에서 함께 열거나 승인과 겹쳐도 한 줄로 선다
    today = seoul_today()  # 기다린 뒤에 날짜를 정한다. 자정을 넘겼을 수 있다
    workspace = db.get_one(Workspace, me.workspace_id)
    if workspace.seen_on is None:  # 2주 동안 안 열어 멈췄다가 다시 열었으면 내일부터 알린다
        workspace.daily_on = workspace.urgent_on = today
    workspace.seen_on = today
    shop = refresh_suggestions(db, me.workspace_id, today)
    view = today_view(db, me.workspace_id, today, shop)  # 확정하면 읽은 것이 지워지므로 먼저 만든다
    view["speeds"] = speed_views(shop, refresh_speeds(db, me.workspace_id, today, shop))  # 속도 질문
    db.commit()
    return view


def read_ids(text: str) -> list[int]:
    """ "1,2,3"을 번호 목록으로 바꾼다."""
    parts = text.split(",")
    # 번호는 19자리를 넘지 않는다. 아주 긴 숫자는 읽어 보지도 않는다
    if not all(re.fullmatch(r"[0-9]{1,19}", part) and int(part) <= MAX_ID for part in parts):
        raise invalid("product_ids", "상품 번호를 쉼표로 이어 적어 주세요")
    return list(dict.fromkeys(int(part) for part in parts))  # 겹친 번호는 한 번만


@router.get("/plans")
def preview_plans(
    me: Me,
    db: DB,
    product_ids: Annotated[str, Query(max_length=5000)],  # 쉼표로 이은 상품 번호
    supplier_id: int | None = None,  # "이번만 다른 곳에서"
    lead_days: Days | None = None,  # 저장하기 전에 고쳐 보는 거래처 조건들
    count_weekends: bool | None = None,
    delivers_weekend: bool | None = None,
    span_days: Days | None = None,
) -> dict:
    """거래처나 조건을 바꾸면 몇 개가 되는지 미리 본다. 아무것도 저장하지 않는다."""
    shop = read_shop(db, me.workspace_id, seoul_today(), read_ids(product_ids))
    chosen = None  # 이번만 바꿔 보는 거래처
    if supplier_id is not None:
        chosen = check_ref(me.workspace_id, db, Supplier, supplier_id, "supplier_id")
    items = []
    for facts in shop.values():
        base = chosen or facts.supplier  # 고르지 않았으면 늘 사는 거래처
        lead = first(lead_days, base and base.lead_days)
        # 걸리는 날을 새로 적었으면 주말을 세는 방법도 새로 정한다
        count = first(count_weekends, base.count_weekends if base and lead_days is None else None)
        terms = Supplier(  # 저장하지 않는 임시 거래처. 비어 있는 칸은 사업장 값을 쓴다
            lead_days=lead,
            count_weekends=count,
            delivers_weekend=first(delivers_weekend, base and base.delivers_weekend),
            span_days=first(span_days, base and base.span_days),
        )
        moved = bool(chosen and facts.supplier and chosen is not facts.supplier)
        items.append((facts, facts.plan(terms, moved)))
    missing = [{"product_id": facts.product.id} for facts, plan in items if plan is None]
    if missing:  # 재고나 걸리는 날을 모르면 억지로 계산하지 않는다
        message = "재고와 도착까지 걸리는 날을 알아야 계산할 수 있어요"
        raise AppError(409, "CANNOT_PLAN", message, missing)
    result = items[0][1].result  # 도착일은 첫 상품으로 보여 준다
    return {
        "items": [item_view(facts, plan) for facts, plan in items],
        "total": asdict(total_of(plan for _, plan in items)),
        "arrival_on": result.arrival_on,
        "wait_days": result.wait_today,
    }
