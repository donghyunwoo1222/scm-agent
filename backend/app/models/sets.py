"""세트 답변을 고친 순서대로 남긴다."""

from datetime import date  # 판매에 적용할 날

from sqlalchemy import JSON, CheckConstraint, Index  # 저장할 칸과 조건
from sqlalchemy.orm import Mapped, mapped_column  # 표의 칸

from app.db import Base  # 모든 표의 시작점
from app.models.base import Owned, one_of, same_workspace  # 사업장과 값 확인


class ProductSetRule(Owned, Base):
    """1건에 몇 개가 나가는지에 대한 답과 단위를 바꿀 때 확인한 오는 중."""

    __tablename__ = "product_set_rules"  # 답을 남기는 표
    __table_args__ = (
        same_workspace("product_id", "products"),  # 우리 상품의 답만 남긴다
        same_workspace("count_event_id", "stock_events"),  # 같은 사업장에서 센 기록
        one_of("ck_product_set_rules_unit", "unit", "piece", "set"),  # 두 가지 단위
        CheckConstraint("per_sale > 0 AND (unit = 'piece' OR per_sale = 1)",
                        name="ck_product_set_rules_per_sale"),  # 세트는 항상 1이다
        Index("ix_product_set_rules_product", "workspace_id", "product_id", "id"),  # 답한 순서
    )

    product_id: Mapped[int]  # 어느 상품인지
    unit: Mapped[str]  # 낱개인지 세트인지
    per_sale: Mapped[int]  # 판매 1건에 빠지는 수량
    effective_on: Mapped[date | None]  # 비었으면 지난 판매 전체에 적용한다
    count_event_id: Mapped[int | None]  # 단위를 바꾸며 다시 센 기록
    incoming: Mapped[dict[str, int] | None] = mapped_column(JSON, nullable=True)  # 주문 줄별 남은 수량
