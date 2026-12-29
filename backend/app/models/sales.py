"""쇼핑몰에서 받은 판매 파일. 파일 원본, 파일 이름, 주문번호 원문, 구매자 정보는 저장하지 않는다."""

from datetime import date, datetime  # 날짜와 시각
from uuid import UUID  # 겹치지 않는 무작위 번호

from sqlalchemy import CheckConstraint, ForeignKey, Index, UniqueConstraint  # 조건, 외래 키, 색인
from sqlalchemy.dialects.postgresql import JSONB  # 여러 값을 묶어 담는 칸
from sqlalchemy.orm import Mapped, mapped_column  # 표의 칸

from app.db import Base  # 모든 표의 부모
from app.models.base import Owned, one_of, own_key, same_workspace

CHANNELS = ("smartstore", "coupang")  # 파일을 읽을 수 있는 쇼핑몰


class MallItem(Owned, Base):
    """쇼핑몰에 올린 상품 하나. 어느 우리 상품인지는 바뀔 수 있어 이력이 아니다."""

    __tablename__ = "mall_items"
    __table_args__ = (
        own_key(),
        same_workspace("product_id", "products"),
        same_workspace("same_as_id", "mall_items"),
        one_of("ck_mall_items_channel", "channel", *CHANNELS),
        UniqueConstraint("workspace_id", "channel", "name", "option_name"),
    )

    channel: Mapped[str]  # 어느 쇼핑몰인지
    name: Mapped[str]  # 파일에 적힌 상품 이름
    # 파일에 적힌 옵션. 없으면 빈 글자다. null로 두면 같은 상품이 두 줄 생기는 것을 못 막는다
    option_name: Mapped[str] = mapped_column(server_default="")
    product_id: Mapped[int | None]  # 우리 상품. 되돌리지 않은 파일에 안 나오면 비운다
    same_as_id: Mapped[int | None]  # 같은 쇼핑몰에서 이름만 다른 같은 상품의 첫 줄


class SalesFile(Owned, Base):
    """넣은 파일 하나. 어느 쇼핑몰의 며칠부터 며칠까지인지만 남긴다."""

    __tablename__ = "sales_files"
    __table_args__ = (
        own_key(),
        one_of("ck_sales_files_channel", "channel", *CHANNELS),
        CheckConstraint("from_on <= to_on", name="ck_sales_files_period"),
    )

    channel: Mapped[str]  # 어느 쇼핑몰인지
    from_on: Mapped[date]  # 확보한 첫날
    to_on: Mapped[date]  # 확보한 마지막 날
    # 기간 안이지만 자료 없음으로 볼 날. 파일에 빠졌다고 답한 날과 못 읽은 줄이 있던 날이다
    missing: Mapped[list] = mapped_column(JSONB, server_default="[]")
    columns: Mapped[dict]  # 고른 칸의 이름. 다음 파일에 다시 쓴다
    # 처음 보는 상태에 답한 것. 예) {"특별처리": "sold"}. 다음 파일에 다시 쓴다
    statuses: Mapped[dict] = mapped_column(server_default="{}")
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))  # 올린 사람


class SalesFileUndo(Owned, Base):
    """파일을 되돌린 기록. 파일을 지우지 않고, 이 줄이 있으면 없던 파일로 본다."""

    __tablename__ = "sales_file_undos"
    __table_args__ = (
        own_key(),
        same_workspace("file_id", "sales_files"),
        UniqueConstraint("workspace_id", "file_id"),  # 한 번만 되돌린다
    )

    file_id: Mapped[int]  # 되돌린 파일
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))  # 되돌린 사람


class SalesLine(Owned, Base):
    """파일 하나에 적힌 주문 하나. 이미 넣은 주문도 파일마다 다시 적는다.

    주문의 판매 수량 = 되돌리지 않은 파일들에 적힌 수량 가운데 가장 작은 값
    """

    __tablename__ = "sales_lines"
    __table_args__ = (
        own_key(),
        same_workspace("file_id", "sales_files"),
        same_workspace("item_id", "mall_items"),
        UniqueConstraint("workspace_id", "file_id", "order_key"),
        CheckConstraint(
            "sold_qty >= 0 AND returned_qty >= 0 AND exchanged_qty >= 0",
            name="ck_sales_lines_not_negative",
        ),
        Index("ix_sales_lines_sold", "workspace_id", "sold_on"),  # 최근 판매 찾기
        Index("ix_sales_lines_item", "workspace_id", "item_id"),  # 쇼핑몰 상품별 찾기
    )

    file_id: Mapped[int]  # 어느 파일인지
    item_id: Mapped[int]  # 쇼핑몰의 어느 상품인지
    order_key: Mapped[str]  # 주문번호를 되돌릴 수 없게 바꾼 식별값
    sold_on: Mapped[date]  # 주문한 날
    sold_at: Mapped[datetime | None]  # 주문한 시각. 파일에 있을 때만
    sold_qty: Mapped[int]  # 팔린 수. 취소면 0
    returned_qty: Mapped[int] = mapped_column(server_default="0")  # 반품이 끝난 수
    exchanged_qty: Mapped[int] = mapped_column(server_default="0")  # 교환이 끝난 수


class CountDaySale(Owned, Base):
    """재고를 센 날, 센 뒤에 더 팔린 수의 답. 파일에 주문 시각이 없을 때만 묻는다.

    센 기록과 쇼핑몰마다 가장 나중 줄을 쓴다. 재고에서는 답과 그날의 지금 판매 가운데 작은 쪽을 뺀다.
    예) 47개를 센 뒤 10개가 더 팔렸다고 답하면 37. 그중 6개가 취소돼 그날 판매가 4개면 43
    """

    __tablename__ = "count_day_sales"
    __table_args__ = (
        own_key(),
        same_workspace("count_event_id", "stock_events"),
        one_of("ck_count_day_sales_channel", "channel", *CHANNELS),
        CheckConstraint("qty BETWEEN 0 AND sold_qty", name="ck_count_day_sales_qty"),
        Index("ix_count_day_sales_count", "workspace_id", "count_event_id"),  # 센 기록별 찾기
    )

    count_event_id: Mapped[int]  # 어느 때 센 기록인지
    channel: Mapped[str]  # 어느 쇼핑몰인지
    sold_qty: Mapped[int]  # 답할 때 화면에서 본 그날의 판매. 이보다 늘면 다시 묻는다
    qty: Mapped[int | None]  # 센 뒤에 팔린 수. 답을 되돌렸으면 비운다
    batch_id: Mapped[UUID]  # 한 번에 답한 줄들의 묶음
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))  # 답한 사람
