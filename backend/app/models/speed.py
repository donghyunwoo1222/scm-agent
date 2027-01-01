"""판매 속도를 물어 본 기록."""

from datetime import date  # 시각이 없는 날짜

from sqlalchemy import Index  # 사업장과 상품으로 빠르게 찾는 표식
from sqlalchemy.dialects.postgresql import JSONB  # 질문 당시 비교한 판매량
from sqlalchemy.orm import Mapped, mapped_column  # 표의 칸

from app.db import Base  # 모든 표의 바탕
from app.models.base import Owned, one_of, same_workspace  # 사업장과 값의 조건


class SpeedProposal(Owned, Base):
    """질문, 보낸 알림, 답을 한 줄에 남긴다."""

    __tablename__ = "speed_proposals"  # 판매 속도 질문 표
    __table_args__ = (  # 상품과 사업장이 일치하도록 검사한다
        same_workspace("product_id", "products"),  # 우리 상품만 가리킨다
        one_of("ck_speed_direction", "direction", "up", "down"),  # 질문 방향 두 가지
        one_of("ck_speed_answer", "answer", "yes", "no"),  # 가능한 답 두 가지
        Index("ix_speed_workspace_product", "workspace_id", "product_id"),  # 찾는 순서
    )

    product_id: Mapped[int] = mapped_column()  # 물어 본 상품
    direction: Mapped[str] = mapped_column()  # 판매가 늘었는지 줄었는지
    since: Mapped[date] = mapped_column()  # 수락하면 이 날부터의 판매를 쓴다
    last_on: Mapped[date] = mapped_column()  # 질문할 때 자료 기준일
    compared: Mapped[dict] = mapped_column(JSONB)  # 질문할 때 비교한 두 계산
    answer: Mapped[str | None] = mapped_column()  # 아직 답이 없으면 비워 둔다
    answered_on: Mapped[date | None] = mapped_column()  # 답한 날
    told_on: Mapped[date | None] = mapped_column()  # 처음 아침 알림에 넣은 날
    closed_on: Mapped[date | None] = mapped_column()  # 자료가 달라져 질문을 거둔 날
