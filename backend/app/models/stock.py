"""재고 이력. 더하기만 하고 고치거나 지우지 않는다."""

from datetime import date, datetime  # 날짜와 시각
from uuid import UUID  # 겹치지 않는 무작위 번호

from sqlalchemy import CheckConstraint, ForeignKey, Index  # 조건, 외래 키, 색인
from sqlalchemy.orm import Mapped, mapped_column  # 표의 칸

from app.db import Base  # 모든 표의 부모
from app.models.base import Owned, one_of, own_key, same_workspace


class StockEvent(Owned, Base):
    """재고에 생긴 일 하나. 지금 재고 = 마지막으로 센 수량 + 그 뒤에 온 수량 − 보낸 수량 − 판매.

    count(세어 봄): quantity가 센 재고 자체다. 예) 선반 50, 안 보낸 주문 3이면 47
    receipt(도착): quantity만큼 늘어난다. 불량은 빼고 rejected_qty에 따로 적는다
    return(반품): 돌아와서 다시 팔 수 있는 수가 quantity, 못 파는 수가 rejected_qty다
    exchange(교환): 돌아온 것은 반품과 같고, 새로 보낸 수를 sent_qty에 적는다. 예) 47 + 2 − 3 = 46
    void(정정): reverses_id가 가리키는 줄을 없던 일로 본다. 수량은 그 줄에서 보므로 여기는 0이다
    """

    __tablename__ = "stock_events"
    __table_args__ = (
        own_key(),
        same_workspace("product_id", "products"),
        same_workspace("order_line_id", "purchase_order_lines"),
        same_workspace("in_count_event_id", "stock_events"),
        same_workspace("reverses_id", "stock_events"),
        one_of("ck_stock_events_kind", "kind", "count", "receipt", "return", "exchange", "void"),
        CheckConstraint(
            "quantity >= 0 AND shelf_qty >= 0 AND unshipped_qty >= 0 AND rejected_qty >= 0"
            " AND sent_qty >= 0",
            name="ck_stock_events_not_negative",
        ),
        # 새로 보낸 수는 교환에만 있다
        CheckConstraint(
            "(kind = 'exchange') = (sent_qty IS NOT NULL)", name="ck_stock_events_sent"
        ),
        # 세어 본 기록에는 선반 수량과 안 보낸 주문이 꼭 있다. 나중에 왜 47인지 알 수 있다
        CheckConstraint(
            "kind <> 'count' OR (shelf_qty IS NOT NULL AND unshipped_qty IS NOT NULL)",
            name="ck_stock_events_count_parts",
        ),
        # 정정에만 되돌릴 줄이 있고, 정정의 수량은 늘 0이다
        CheckConstraint(
            "(kind = 'void') = (reverses_id IS NOT NULL) AND (kind <> 'void' OR quantity = 0)",
            name="ck_stock_events_void",
        ),
        Index("ix_stock_events_product", "workspace_id", "product_id", "id"),  # 상품별 이력 찾기
        Index("ix_stock_events_order_line", "workspace_id", "order_line_id"),  # 주문별 도착 찾기
    )

    product_id: Mapped[int]  # 어느 상품인지
    kind: Mapped[str]  # 무슨 일인지
    quantity: Mapped[int]  # 재고에 쓰는 수량
    shelf_qty: Mapped[int | None]  # 선반에 있던 수량
    unshipped_qty: Mapped[int | None]  # 아직 안 보낸 주문
    rejected_qty: Mapped[int | None]  # 불량이라 못 파는 수량
    sent_qty: Mapped[int | None]  # 교환으로 새로 보낸 수량
    order_line_id: Mapped[int | None]  # 어느 주문의 도착인지. 주문하지 않은 물건이면 비운다
    in_count_event_id: Mapped[
        int | None
    ]  # 이 물건이 이미 들어 있는 '센 재고'. 있으면 더하지 않는다
    happened_on: Mapped[date]  # 일이 생긴 날(한국 날짜)
    date_known: Mapped[bool] = mapped_column(server_default="true")  # 그 날짜를 사용자가 아는지
    happened_at: Mapped[datetime | None]  # 시각까지 알면 적는다
    batch_id: Mapped[UUID | None]  # '끝내기' 한 번에 함께 적은 줄들의 묶음
    reverses_id: Mapped[int | None] = mapped_column(unique=True)  # 되돌린 줄. 한 번만 되돌린다
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))  # 적은 사람

    @property
    def change(self) -> int:
        """재고에 더할 수량. 교환은 보낸 것을 빼서 0보다 작을 수 있다."""
        return self.quantity - (self.sent_qty or 0)
