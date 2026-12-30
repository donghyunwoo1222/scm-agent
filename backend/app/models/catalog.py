"""무엇을 어디에서 사는지: 거래처, 상품, 옵션."""

from datetime import date  # 날짜

from sqlalchemy import CheckConstraint, Index, text  # 값의 조건, 찾기 표, SQL 조각
from sqlalchemy.orm import Mapped, mapped_column, relationship  # 표의 칸과 연결

from app.db import Base  # 모든 표의 부모
from app.message import clean_option  # 칸 이름을 뺀 옵션
from app.models.base import Owned, delivery_checks, one_of, own_key, same_workspace


class Supplier(Owned, Base):
    """거래처. 비어 있는 날짜 규칙은 사업장 값을 쓴다는 뜻이다."""

    __tablename__ = "suppliers"
    __table_args__ = (
        own_key(),
        *delivery_checks("suppliers"),
        CheckConstraint("min_order_amount >= 0", name="ck_suppliers_min_order_amount"),
    )

    name: Mapped[str]  # 거래처 이름
    lead_days: Mapped[int | None]  # 도착까지 걸리는 날
    count_weekends: Mapped[bool | None]  # 걸리는 날에 주말도 넣어 세는지. 답할 때 정해 둔다
    delivers_weekend: Mapped[bool | None]  # 주말에도 물건이 오는지
    span_days: Mapped[int | None]  # 이 거래처에서 며칠치를 살지
    min_order_amount: Mapped[int | None]  # 최소 주문 금액(원). 비어 있으면 모름
    closures: Mapped[list["SupplierClosure"]] = relationship(lazy="selectin", viewonly=True)  # 휴일 이력

    @property
    def current_closures(self) -> list["SupplierClosure"]:
        """그 뒤에 고치거나 지우거나 되돌린 기록이 없는 줄."""
        replaced = {row.previous_id for row in self.closures}  # 새 줄로 바꾼 예전 줄 번호
        return sorted(  # 날짜가 빠른 순서로 보여 준다
            (row for row in self.closures if row.id not in replaced),
            key=lambda row: (row.start_on, row.id),
        )


class SupplierClosure(Owned, Base):
    """거래처의 쉬는 날. 바뀔 때마다 새 줄을 남긴다."""

    __tablename__ = "supplier_closures"  # DB에서 쓰는 표 이름
    __table_args__ = (  # 같은 사업장의 거래처와 이력만 잇는다
        own_key(),
        same_workspace("supplier_id", "suppliers"),
        same_workspace("previous_id", "supplier_closures"),
        CheckConstraint("end_on >= start_on", name="ck_supplier_closures_range"),
        Index("ix_supplier_closures_supplier", "workspace_id", "supplier_id"),
    )

    supplier_id: Mapped[int]  # 쉬는 거래처
    previous_id: Mapped[int | None] = mapped_column(unique=True)  # 직전 기록은 한 번만 바꾼다
    start_on: Mapped[date]  # 쉬는 첫날
    end_on: Mapped[date]  # 쉬는 끝날
    deleted: Mapped[bool]  # 화면에서 지운 상태인지


class ProductGroup(Owned, Base):
    """상품 이름 하나. 색과 크기가 여러 개여도 이름과 짧은 이름은 여기에 한 번만 적는다."""

    __tablename__ = "product_groups"
    __table_args__ = (own_key(),)

    name: Mapped[str]  # 쇼핑몰에 올린 원래 이름
    short_name: Mapped[str | None]  # 보낼 글에 쓰는 짧은 이름


class Product(Owned, Base):
    """재고를 세는 단위. 옵션마다 한 줄이고, 옵션이 없는 상품도 한 줄이다."""

    __tablename__ = "products"
    __table_args__ = (
        own_key(),
        same_workspace("group_id", "product_groups"),
        same_workspace("supplier_id", "suppliers"),
        # "일주일에 70개"처럼 개수와 기간은 늘 함께 있거나 함께 없다
        CheckConstraint(
            "(sales_answer_qty IS NULL) = (sales_answer_days IS NULL)",
            name="ck_products_sales_answer_pair",
        ),
        CheckConstraint("sales_answer_qty >= 0", name="ck_products_sales_answer_qty"),
        CheckConstraint("sales_answer_days IN (1, 7, 30)", name="ck_products_sales_answer_days"),
        CheckConstraint("unit_price >= 0", name="ck_products_unit_price"),
        CheckConstraint("box_size > 0", name="ck_products_box_size"),
        one_of("ck_products_status", "status", "active", "stopped"),
    )

    group_id: Mapped[int]  # 어느 상품의 옵션인지
    option_name: Mapped[str | None]  # "검정 / L" 같은 옵션. 없으면 비운다
    supplier_id: Mapped[int | None]  # 늘 사는 거래처. 첫 제안을 본 뒤에 정하므로 비어 있어도 된다
    sales_answer_qty: Mapped[int | None]  # 사용자가 답한 판매량
    sales_answer_days: Mapped[int | None]  # 그 판매량의 기간: 하루 1, 일주일 7, 한 달 30
    unit_price: Mapped[int | None]  # 단가(원). 비어 있으면 0원이 아니라 "가격 모름"
    box_size: Mapped[int | None]  # 한 박스에 몇 개인지
    status: Mapped[str] = mapped_column(server_default="active")  # stopped는 "이제 안 팔아요"
    stopped_on: Mapped[date | None]  # 그만 판 날. 파는 중이면 비운다
    resell_no_on: Mapped[date | None]  # "다시 파나요?"에 "아니요"라고 답한 날. 있으면 또 묻지 않는다
    # "내일까지 떨어져요"를 알렸는지. 다시 안 급해지면 푼다
    urgent_told: Mapped[bool] = mapped_column(server_default=text("false"))

    def stop(self, on: date) -> None:
        """그만 판다."""
        self.status, self.stopped_on, self.resell_no_on = "stopped", on, None

    def restart(self) -> None:
        """다시 판다."""
        self.status, self.stopped_on, self.resell_no_on = "active", None, None

    @property
    def shown_option(self) -> str | None:
        """화면과 글에 보일 옵션. 저장한 원래 이름은 바꾸지 않는다. 예) "색상: 검정" → "검정"."""
        return self.option_name and clean_option(self.option_name)
