"""발주서를 읽어 화면에 줄 모양으로 바꾼다."""

from collections import defaultdict  # 없는 칸을 처음 값으로 채우는 이름표
from collections.abc import Iterable  # 차례로 꺼낼 수 있는 것
from dataclasses import asdict  # 값 묶음을 이름표로 바꾼다
from datetime import date  # 날짜
from typing import NamedTuple  # 이름 붙은 묶음
from uuid import UUID  # 겹치지 않는 무작위 번호

from sqlalchemy.orm import Session  # DB 작업 단위

from app.calc.money import order_total  # 금액 합계
from app.clock import SEOUL  # 한국 시간대
from app.errors import AppError  # 업무 오류
from app.message import clean_name, letter, letter_text  # 정리한 이름, 보낼 글
from app.models import (  # 표
    OrderLineEvent,
    Product,
    ProductGroup,
    PurchaseOrder,
    PurchaseOrderLine,
    Receipt,
    StockEvent,
    Supplier,
    Workspace,
)
from app.shop.facts import (  # 온 수량, 오는 중, 도착 기록
    Received,
    incoming_lines,
    live_receipts,
    received_by_line,
    remaining_by_line,  # 현재 단위로 남은 수량
)
from app.shop.set_rules import read_rules, rule_on  # 세트 상품의 단위
from app.shop.views import supplier_ref  # 거래처의 번호와 이름
from app.tenant import scoped  # 우리 사업장 것만 찾는 시작점


class LineFacts(NamedTuple):
    """발주서의 상품 한 줄과 그 상품, 온 수량."""

    line: PurchaseOrderLine  # 주문 줄
    product: Product  # 상품
    group: ProductGroup  # 상품 이름
    got: Received  # 온 수량
    remaining: int  # 지금 세는 단위로 남은 수량
    unit: str | None  # 지금 세는 단위. 일반 상품은 비운다

    @property
    def name(self) -> str:
        """보여 줄 이름. 짧은 이름이 먼저다."""
        return self.group.short_name or clean_name(self.group.name)

    @property
    def left(self) -> int:
        """아직 안 온 수량. 취소했거나 끝난 줄은 더 올 것이 없다."""
        waiting = self.line.status in ("approved", "ordered")
        return max(self.remaining, 0) if waiting else 0  # 끝난 줄은 기다리지 않는다


def full_name(name: str, option_name: str | None) -> str:
    """이름과 옵션을 한 줄로. 예) 텀블러 검정."""
    return f"{name} {option_name}" if option_name else name


def approved_on(order: PurchaseOrder) -> date | None:
    """승인한 날(한국 날짜). 직접 적은 주문은 승인한 적이 없다."""
    return order.approved_at and order.approved_at.astimezone(SEOUL).date()


def order_status(statuses: Iterable[str]) -> str:
    """발주서의 상태는 저장하지 않고 상품 줄에서 구한다. 먼저 나온 것이 이긴다."""
    found = set(statuses)
    for status in ("approved", "ordered"):  # 아직 끝나지 않은 줄이 있으면 그 상태다
        if status in found:
            return status
    if found == {"cancelled"}:  # 모두 취소했다
        return "cancelled"
    return "closed" if "closed" in found else "received"  # 하나라도 "안 와요"면 마감이다


def read_lines(
    db: Session, workspace_id: int, order_ids: Iterable[int] | None = None
) -> dict[int, list[LineFacts]]:
    """발주서마다 상품 줄을 모은다. 번호를 안 주면 모든 발주서다."""
    query = (
        scoped(workspace_id, PurchaseOrderLine)
        .join(Product, Product.id == PurchaseOrderLine.product_id)
        .join(ProductGroup, ProductGroup.id == Product.group_id)
        .add_columns(Product, ProductGroup)
        .order_by(PurchaseOrderLine.id)
    )
    if order_ids is not None:
        query = query.where(PurchaseOrderLine.order_id.in_(order_ids))
    rows = db.execute(query).all()
    rules = read_rules(db, workspace_id, {line.product_id for line, _, _ in rows})  # 세트 상품의 답
    got = received_by_line(db, workspace_id, [line.id for line, _, _ in rows], rules=rules)  # 지금 단위로 센다
    remaining = remaining_by_line(db, workspace_id, (line for line, _, _ in rows))
    found = defaultdict(list)
    for line, product, group in rows:
        rule = rule_on(rules[line.product_id].now, date.max)  # 지금 쓰는 답
        found[line.order_id].append(LineFacts(line, product, group, got[line.id], remaining[line.id], rule and rule.unit))
    return found


def total_view(rows: list[LineFacts]) -> dict:
    """합계 금액. 취소한 줄은 뺀다."""
    alive = [row.line for row in rows if row.line.status != "cancelled"]
    return asdict(order_total((line.qty, line.unit_price) for line in alive))


def line_view(row: LineFacts) -> dict:
    """상품 한 줄."""
    line = row.line
    return {
        "id": line.id,
        "version": line.version,
        "product_id": line.product_id,
        "group_id": row.group.id,
        "name": row.name,
        "option_name": row.product.shown_option,
        "box_size": row.product.box_size,
        "qty": line.qty,
        **({"stock_unit": line.stock_unit} if line.stock_unit else {}),  # 발주서를 만든 날의 단위
        **({"now_unit": row.unit} if row.unit else {}),  # 온 수량과 남은 수량의 단위
        "unit_price": line.unit_price,
        "amount": None if line.unit_price is None else line.qty * line.unit_price,
        "status": line.status,
        "due_on": line.due_on,
        "due_state": line.due_state,
        "received_qty": row.got.total,
        "rejected_qty": row.got.rejected,
        "remaining_qty": row.left,
    }


def order_view(db: Session, workspace_id: int, order: PurchaseOrder) -> dict:
    """발주서 한 장과 거래처에 보낼 글."""
    rows = read_lines(db, workspace_id, [order.id])[order.id]
    status = order_status(row.line.status for row in rows)
    to_send = letter(  # 취소한 상품은 글에서 뺀다
        (
            (row.line.id, row.name, row.product.shown_option, row.line.qty, row.line.unit_price)
            for row in rows
            if row.line.status != "cancelled"
        ),
        db.get_one(Workspace, workspace_id).name,  # 첫 줄에 넣을 가게 이름
        order.asks_price,
        units={row.line.id: row.line.stock_unit for row in rows},  # 그때 거래처에 주문한 단위
    )
    already = defaultdict(int)  # 다른 주문으로 이미 오는 중인 수량
    if status == "approved":  # 보내기 전에만 알린다. 두 번 주문하는 것을 막는다
        mine = [row.line.product_id for row in rows if row.line.status == "approved"]
        for line, left in incoming_lines(db, workspace_id, mine):
            already[line.product_id] += left
    line_ids = [row.line.id for row in rows]  # 이 주문의 줄만 찾는다
    events = alive_events(db, workspace_id, line_ids)  # 도착 이력을 한 번만 읽는다
    batches = {event.batch_id for event in events if event.action == "receive"}  # 되돌리지 않은 도착 묶음
    return {
        "id": order.id,
        "supplier": supplier_ref(read_supplier(db, workspace_id, order)),
        "status": status,
        "approved_on": approved_on(order),
        "ordered_on": order.ordered_on,
        "received_on": max((row.got.last_on for row in rows if row.got.last_on), default=None),
        "is_direct": order.approved_at is None,
        "asks_price": order.asks_price,
        "total": total_view(rows),
        "message": letter_text(to_send),
        "letter": to_send,
        "last_receipt": last_receipt(db, workspace_id, order, line_ids, events, batches),  # 최근 도착
        "receipt_letters": receipt_letters(db, workspace_id, order, batches),  # 앞선 글도 보관한다
        "already_incoming": [
            {"product_id": product_id, "qty": qty} for product_id, qty in already.items() if qty
        ],
        "lines": [line_view(row) for row in rows],
    }


def receipt_letters(  # 도착 때 저장한 원문을 그대로 읽는다
    db: Session, workspace_id: int, order: PurchaseOrder, batches: set[UUID],  # 우리 주문의 도착 묶음
) -> list[dict]:
    """되돌리지 않은 도착 글 전체. 가게 이름이 바뀌어도 다시 만들지 않는다."""
    if not batches:  # 도착 기록이 없으면 읽지 않는다
        return []
    receipts = db.scalars(  # 이 사업장의 이 주문만 읽는다
        scoped(workspace_id, Receipt).where(  # 로그인한 사업장으로 제한한다
            Receipt.order_id == order.id, Receipt.batch_id.in_(batches), Receipt.message.is_not(None),
        ).order_by(Receipt.id.desc())  # 최근 글부터 보여 준다
    )
    return [  # 예전 기록에 받은 날이 없으면 자료 없음으로 보낸다
        {"batch_id": row.batch_id, "arrived_on": (row.arrival or {}).get("arrived_on"), "message": row.message}
        for row in receipts  # 정상 도착으로 앞선 글을 덮어쓰지 않는다
    ]


def alive_events(db: Session, workspace_id: int, line_ids: Iterable[int]) -> list[OrderLineEvent]:
    """아직 되돌리지 않은 변경들. 줄마다 최근 것이 먼저다."""
    events = db.scalars(
        scoped(workspace_id, OrderLineEvent)
        .where(OrderLineEvent.line_id.in_(line_ids))
        .order_by(OrderLineEvent.line_id, OrderLineEvent.version.desc())
    ).all()
    undone = {(event.line_id, event.reverses_version) for event in events}  # 이미 되돌린 번호
    return [e for e in events if e.action != "undo" and (e.line_id, e.version) not in undone]


def can_undo(events: list[OrderLineEvent], batch_id: UUID) -> bool:
    """도착을 되돌릴 수 있는지. 그 도착이 줄마다 마지막에 한 일이어야 한다."""
    last = {}  # 줄마다 마지막에 한 일의 묶음
    for event in events:
        # 날짜, 수량, 단가를 고친 것은 되돌리는 버튼이 없어서, 막으면 영영 되돌릴 수 없다
        if event.action not in ("edit", "confirm"):
            last.setdefault(event.line_id, event.batch_id)
    return all(last[e.line_id] == batch_id for e in events if e.batch_id == batch_id)


def last_receipt(
    db: Session, workspace_id: int, order: PurchaseOrder, line_ids: list[int],  # 도착 수량을 읽을 줄
    events: list[OrderLineEvent], batches: set[UUID],  # 되돌리기와 도착 묶음을 확인할 기록
) -> dict | None:
    """되돌리지 않은 마지막 도착. 없으면 None."""
    receipt = db.scalar(
        scoped(workspace_id, Receipt)
        .where(
            Receipt.order_id == order.id,
            Receipt.batch_id.in_(batches),  # 되돌리지 않은 도착만 읽는다
        )
        .order_by(Receipt.id.desc())
        .limit(1)
    )
    if receipt is None:
        return None
    got = received_by_line(db, workspace_id, line_ids, [receipt.batch_id])
    arrived = db.scalars(
        live_receipts(workspace_id).where(StockEvent.batch_id == receipt.batch_id)
    ).all()
    inside = {row.order_line_id for row in arrived if row.in_count_event_id}  # 이미 세어 둔 물건
    extras = {row.product_id: row for row in arrived if row.order_line_id is None}
    goods = dict(db.execute(  # 주문 줄마다 어느 상품인지
        scoped(workspace_id, PurchaseOrderLine)
        .where(PurchaseOrderLine.id.in_(line_ids))
        .with_only_columns(PurchaseOrderLine.id, PurchaseOrderLine.product_id)
    ).all())
    rules = read_rules(db, workspace_id, {*goods.values(), *extras})  # 세트 상품의 답

    def unit(product_id: int) -> dict:  # 도착을 적을 때 세던 단위. 일반 상품은 비운다
        rule = rule_on(rules[product_id].when(receipt.created_at), date.max)
        return {"stock_unit": rule.unit} if rule else {}

    inside_batch = {goods[e.line_id] for e in events if e.batch_id == receipt.batch_id} | set(extras)
    moved = any(  # 그 뒤에 세는 단위를 바꿨으면 되돌릴 수 없다
        receipt.created_at < change.created_at for i in inside_batch for change, _ in rules[i].past
    )

    named = db.execute(  # 주문하지 않았는데 와서 팔기로 한 상품
        scoped(workspace_id, Product)
        .join(ProductGroup, ProductGroup.id == Product.group_id)
        .add_columns(ProductGroup)
        .where(Product.id.in_(extras))
        .order_by(Product.id)
    )
    return {
        "batch_id": receipt.batch_id,
        "lines": [
            {
                "line_id": e.line_id,
                "arrived_qty": got[e.line_id].total,
                "rejected_qty": got[e.line_id].rejected,
                "in_count": e.line_id in inside,  # 센 재고에 들어 있어서 더하지 않았는지
                **unit(goods[e.line_id]),
            }
            for e in events
            if e.batch_id == receipt.batch_id
        ],
        "extras": [
            {
                "product_id": product.id,
                "name": group.short_name or clean_name(group.name),
                "option_name": product.shown_option,
                "qty": extras[product.id].quantity,
                "in_count": extras[product.id].in_count_event_id is not None,
                **unit(product.id),
            }
            for product, group in named
        ],
        "message": receipt.message,
        "arrival": receipt.arrival,  # 되돌린 뒤 다시 열 내용
        "can_undo": can_undo(events, receipt.batch_id) and not moved,
    }


def read_supplier(db: Session, workspace_id: int, order: PurchaseOrder) -> Supplier | None:
    """발주서의 거래처. 모르면 None."""
    return db.scalar(scoped(workspace_id, Supplier).where(Supplier.id == order.supplier_id))


def order_summaries(db: Session, workspace_id: int) -> list[dict]:
    """지난 주문 목록. 최근 것이 먼저다."""
    # shortcut: 모든 주문을 한 번에 준다. 주문이 수백 장이 되면 나눠서 준다
    lines = read_lines(db, workspace_id)
    suppliers = {row.id: row for row in db.scalars(scoped(workspace_id, Supplier))}
    found = []
    for order in db.scalars(scoped(workspace_id, PurchaseOrder)):
        rows = lines[order.id]
        status = order_status(row.line.status for row in rows)
        alive = [row for row in rows if row.line.status != "cancelled"] or rows  # 모두 취소면 전부
        dues = [row.line.due_on for row in rows if row.left and row.line.due_on]  # 아직 올 것의 날
        found.append(
            {
                "id": order.id,
                "supplier": supplier_ref(suppliers.get(order.supplier_id)),
                "status": status,
                "on": order.ordered_on or approved_on(order),
                "first_item": full_name(alive[0].name, alive[0].product.shown_option),
                "line_count": len(alive),
                "total": total_view(rows),
                "due_on": min(dues, default=None),
                # 일부만 왔고 더 올 것이 있다
                "partly_received": status == "ordered" and any(row.got.total for row in rows),
            }
        )
    return sorted(found, key=lambda row: (row["on"], row["id"]), reverse=True)


def changed_elsewhere(db: Session, workspace_id: int, order: PurchaseOrder) -> AppError:
    """화면을 연 뒤에 다른 곳에서 바뀌었다. 지금 모습을 함께 준다."""
    message = "그 사이에 바뀐 내용이 있어요. 지금 내용을 확인해 주세요"
    details = order_view(db, workspace_id, order)
    return AppError(409, "CHANGED_ELSEWHERE", message, details)
