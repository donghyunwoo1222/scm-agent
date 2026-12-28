"""제안과 주문."""

from datetime import date, datetime  # 날짜와 시각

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
    unit_price: Mapped[int | None]  # 주문할 때의 단가(원). 모르면 비운다
    status: Mapped[
        str
    ]  # approved 주문 전, ordered 오는 중, received 도착, closed 마감, cancelled 취소
    due_on: Mapped[date | None]  # 도착 예정일
    due_state: Mapped[str | None]  # estimated 계산한 날, confirmed 확인한 날, unknown 모름
    due_answered_on: Mapped[date | None]  # 예정일을 마지막으로 답한 날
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
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))  # 바꾼 사람
