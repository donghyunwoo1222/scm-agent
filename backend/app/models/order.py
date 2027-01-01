"""제안과 주문."""

from datetime import date, datetime  # 날짜와 시각
from uuid import UUID  # 겹치지 않는 무작위 번호

from sqlalchemy import (  # 표를 적는 도구
    CheckConstraint,
    ForeignKey,
    Index,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column  # 표의 칸

from app.db import Base  # 모든 표의 부모
from app.models.base import Owned, one_of, own_key, same_workspace


class Suggestion(Owned, Base):
    """제안 하나. 나중에 "왜 170개였지?"에 답할 수 있게 계산에 쓴 값도 함께 남긴다."""

    __tablename__ = "suggestions"
    __table_args__ = (
        own_key(),
        same_workspace("product_id", "products"),
        one_of("ck_suggestions_status", "status", "open", "approved", "held", "ended", "replaced"),
        one_of("ck_suggestions_basis", "basis", "due", "weekend_ahead", "soon", "moved"),
        CheckConstraint(
            "suggested_qty >= 0 AND final_qty >= 0", name="ck_suggestions_not_negative"
        ),
        # 열린 제안은 상품마다 하나
        Index(
            "uq_suggestions_open_product",
            "workspace_id",
            "product_id",
            unique=True,
            postgresql_where=text("status = 'open'"),
        ),
    )

    product_id: Mapped[int]  # 어느 상품인지
    status: Mapped[str] = mapped_column(
        server_default="open"
    )  # open 대기, approved 승인, held 보류, ended 끝냄, replaced 새 계산으로 바뀜
    basis: Mapped[str]  # 왜 나왔는지: due 때가 됨, weekend_ahead 주말 미리, soon 곧, moved 옮김
    inputs: Mapped[dict]  # 계산에 쓴 값. 가정인지 실제 기록인지도 여기에 적는다
    result: Mapped[dict]  # 계산 결과
    suggested_qty: Mapped[int]  # 화면에 보여 준 수량
    final_qty: Mapped[int | None]  # 사용자가 정한 수량
    data_as_of: Mapped[date | None]  # 자료 기준일. 자료가 없으면 비운다
    computed_on: Mapped[date]  # 계산한 날(한국 날짜)
    responded_at: Mapped[datetime | None]  # 사용자가 답한 시각


class PurchaseOrder(Owned, Base):
    """발주서 한 장. 진행 상태는 상품마다 다를 수 있어 아래 상품 줄에만 둔다."""

    __tablename__ = "purchase_orders"
    __table_args__ = (own_key(), same_workspace("supplier_id", "suppliers"))

    supplier_id: Mapped[int | None]  # 실제로 주문한 거래처. 모르면 비운다
    # 가격부터 묻는 글로 시작했는지. 상품마다 어떻게 됐는지 답해야 '오는 중'이 된다. 주문한 뒤에도 그대로 둔다
    asks_price: Mapped[bool] = mapped_column(server_default=text("false"))
    approved_at: Mapped[datetime | None]  # 승인한 시각. 직접 적은 주문은 비운다
    ordered_on: Mapped[date | None]  # 거래처에 주문한 날(한국 날짜). 주문 전이면 비운다
    rule: Mapped[dict | None]  # 주문할 때의 거래처 이름과 날짜 규칙. 나중에 바뀌어도 이 값은 그대로


class PurchaseOrderLine(Owned, Base):
    """발주서의 상품 한 줄."""

    __tablename__ = "purchase_order_lines"
    __table_args__ = (
        own_key(),
        same_workspace("order_id", "purchase_orders"),
        same_workspace("product_id", "products"),
        same_workspace("suggestion_id", "suggestions"),
        one_of(
            "ck_purchase_order_lines_status",
            "status",
            "approved",
            "ordered",
            "received",
            "closed",
            "cancelled",
        ),
        one_of(
            "ck_purchase_order_lines_due_state",
            "due_state",
            "estimated",
            "confirmed",
            "unknown",
        ),
        CheckConstraint("qty > 0", name="ck_purchase_order_lines_qty"),
        CheckConstraint("unit_price >= 0", name="ck_purchase_order_lines_unit_price"),
        # 아직 주문하지 않은 줄은 상품마다 하나. 두 기기에서 함께 승인해도 하나만 남는다
        Index(
            "uq_purchase_order_lines_approved_product",
            "workspace_id",
            "product_id",
            unique=True,
            postgresql_where=text("status = 'approved'"),
        ),
        # 제안 하나로는 주문 줄을 하나만 만든다(취소한 줄은 세지 않는다)
        Index(
            "uq_purchase_order_lines_suggestion",
            "workspace_id",
            "suggestion_id",
            unique=True,
            postgresql_where=text("status <> 'cancelled'"),
        ),
        Index("ix_purchase_order_lines_order", "workspace_id", "order_id"),  # 발주서의 줄 찾기
        Index("ix_purchase_order_lines_product", "workspace_id", "product_id"),  # 오는 중 찾기
    )

    order_id: Mapped[int]  # 어느 발주서인지
    product_id: Mapped[int]  # 어느 상품인지
    suggestion_id: Mapped[int | None]  # 어느 제안에서 나왔는지. 직접 적은 주문은 비운다
    qty: Mapped[int]  # 주문 수량
    stock_unit: Mapped[str | None]  # 세트 상품을 주문한 당시의 단위
    unit_price: Mapped[int | None]  # 주문할 때의 단가(원). 모르면 비운다
    status: Mapped[
        str
    ]  # approved 주문 전, ordered 오는 중, received 도착, closed 마감, cancelled 취소
    due_on: Mapped[date | None]  # 도착 예정일
    due_state: Mapped[str | None]  # estimated 계산한 날, confirmed 확인한 날, unknown 모름
    due_answered_on: Mapped[date | None]  # 예정일을 마지막으로 답한 날
    # 늦었다고 알린 예정일(모르면 답한 날). 지금 값과 다르면 새로 늦은 것이다. 알렸다고 적는 것은
    # 주문이 바뀐 것이 아니어서 version과 이력을 그대로 둔다
    due_told_on: Mapped[date | None]
    version: Mapped[int] = mapped_column(server_default="1")  # 바뀐 횟수. 바꿀 때마다 1씩 올린다


class OrderLineEvent(Owned, Base):
    """상품 줄이 바뀐 이력. 재고 이력처럼 더하기만 한다."""

    __tablename__ = "order_line_events"
    __table_args__ = (
        same_workspace("line_id", "purchase_order_lines"),
        UniqueConstraint("line_id", "version"),  # 같은 번째 변경은 한 번만 적힌다
    )

    line_id: Mapped[int]  # 어느 줄인지
    version: Mapped[int]  # 몇 번째 변경인지
    action: Mapped[str]  # 무엇을 했는지
    before: Mapped[dict]  # 바꾸기 전 값. 되돌릴 때 쓴다
    reverses_version: Mapped[int | None]  # 되돌리기라면 몇 번째 변경을 되돌렸는지
    batch_id: Mapped[UUID | None]  # 도착 '끝내기' 한 번에 함께 바뀐 줄들의 묶음
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))  # 바꾼 사람


class ProductHold(Owned, Base):
    """제안을 잠시 멈춘 상품. 끝나는 날이 되면 ended_at을 적고 다시 제안한다."""

    __tablename__ = "product_holds"
    __table_args__ = (
        same_workspace("product_id", "products"),
        one_of("ck_product_holds_reason", "reason", "later", "skip_once", "supplier_out"),
        # 다시 들어오는 날은 "거래처에 물건이 없어요"에만 있고, 그때는 꼭 있다
        CheckConstraint(
            "(reason = 'supplier_out') = (until_on IS NOT NULL)", name="ck_product_holds_until"
        ),
        CheckConstraint("until_on > held_on", name="ck_product_holds_until_after"),
        # 끝나지 않은 보류는 상품마다 하나
        Index(
            "uq_product_holds_active_product",
            "workspace_id",
            "product_id",
            unique=True,
            postgresql_where=text("ended_at IS NULL"),
        ),
    )

    product_id: Mapped[int]  # 어느 상품인지
    reason: Mapped[str]  # later 나중에, skip_once 이번만 빼기, supplier_out 거래처에 물건이 없어요
    held_on: Mapped[date]  # 미룬 날(한국 날짜)
    until_on: Mapped[date | None]  # 물건이 다시 들어오는 날. 이날 다시 제안한다
    ended_at: Mapped[datetime | None]  # 끝난 시각. 비어 있으면 아직 보류 중이다


class Receipt(Owned, Base):
    """도착 '끝내기' 한 번. 수량은 재고 이력에 있고, 여기에는 어느 발주서인지와 보낼 글만 남긴다."""

    __tablename__ = "receipts"
    __table_args__ = (
        same_workspace("order_id", "purchase_orders"),
        UniqueConstraint("workspace_id", "batch_id"),
        Index("ix_receipts_order", "workspace_id", "order_id"),  # 발주서의 마지막 도착 찾기
    )

    order_id: Mapped[int]  # 어느 발주서인지
    batch_id: Mapped[UUID]  # 재고 이력과 줄 이력에 함께 적힌 묶음 번호
    message: Mapped[str | None]  # 덜 왔거나 불량이거나 돌려보낼 때 거래처에 보낼 글. 없으면 비운다
    arrival: Mapped[dict | None]  # 끝낼 때 화면에 적은 그대로. 되돌리면 이것을 다시 연다


class ReceiptDraft(Owned, Base):
    """도착한 물건을 세던 수량. '끝내기' 전까지 여기에만 있고 재고는 바뀌지 않는다."""

    __tablename__ = "receipt_drafts"
    __table_args__ = (
        same_workspace("order_id", "purchase_orders"),
        UniqueConstraint("workspace_id", "order_id"),  # 발주서마다 하나
    )

    order_id: Mapped[int]  # 어느 발주서인지
    content: Mapped[dict]  # 세던 수량과 화면을 연 때의 줄별 version
