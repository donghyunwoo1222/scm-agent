"""누가 쓰는지: 사용자, 사업장, 소속, 로그인, 요청 번호."""

from datetime import date, datetime  # 날짜와 시각

from sqlalchemy import (  # 표를 적는 도구
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB  # 여러 값을 묶어 담는 칸
from sqlalchemy.orm import Mapped, mapped_column  # 표의 칸

from app.db import Base  # 모든 표의 부모
from app.models.base import HasId, Owned, delivery_checks


class User(HasId, Base):
    """사용자. 카카오 회원번호만 갖고 이름과 이메일은 받지 않는다."""

    __tablename__ = "users"

    kakao_id: Mapped[int] = mapped_column(unique=True)  # 카카오 회원번호. 한 사람은 한 줄


class Workspace(HasId, Base):
    """사업장(가게). 비어 있는 값은 사용자가 아직 답하지 않아 앱이 처음 값을 쓴다는 뜻이다."""

    __tablename__ = "workspaces"
    __table_args__ = (
        CheckConstraint("safety_days IN (1, 3, 7)", name="ck_workspaces_safety_days"),
        CheckConstraint("notify_hour BETWEEN 7 AND 20", name="ck_workspaces_notify_hour"),
        *delivery_checks("workspaces"),
    )

    name: Mapped[str | None]  # 보낼 글에 넣는 가게 이름. 첫 글을 만들 때 묻는다
    safety_days: Mapped[int | None]  # 여유 일수
    span_days: Mapped[int | None]  # 며칠치를 살지
    lead_days: Mapped[int | None]  # "며칠 만에 와요?"의 답
    count_weekends: Mapped[bool | None]  # 걸리는 날에 주말도 넣어 세는지
    delivers_weekend: Mapped[bool | None]  # 주말에도 물건이 오는지
    notify_on: Mapped[bool | None]  # 알림을 받을지. 비어 있으면 아직 묻지 않았다
    notify_hour: Mapped[int | None]  # 매일 알림을 받을 시간. 비어 있으면 9시
    # 아래 세 칸은 사업장을 잠근 뒤에만 바꾼다. 그래야 두 실행이 겹쳐도 한 번만 보낸다
    daily_on: Mapped[date | None]  # 매일 묶음을 마지막으로 처리한 날. 보낼 것이 없던 날도 적는다
    urgent_on: Mapped[date | None]  # 오후 3시 계산을 마지막으로 한 날
    seen_on: Mapped[date | None]  # 오늘 화면을 마지막으로 연 날. 비어 있으면 매일 계산도 쉰다
    withdrawn_on: Mapped[date | None]  # 탈퇴한 한국 날짜. 30일 뒤 자료를 지운다
    # 주문번호를 식별값으로 바꾸는 이 사업장만의 비밀 값. 처음 파일을 넣을 때 만들고 밖으로 주지 않는다
    sales_key: Mapped[str | None]
    # "어디서 파세요?"의 답. smartstore, coupang, other의 일부. 비어 있으면 아직 묻지 않았다
    sells_on: Mapped[list | None] = mapped_column(JSONB(none_as_null=True))


class Membership(Base):
    """누가 어느 사업장에 속하는지. 지금은 한 사람이 한 곳에만 속한다."""

    __tablename__ = "memberships"

    workspace_id: Mapped[int] = mapped_column(
        ForeignKey("workspaces.id"), primary_key=True
    )  # 사업장
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id"), primary_key=True, unique=True
    )  # 사용자. 첫 로그인이 겹쳐도 사업장이 두 개 생기지 않게 한 번만 허용한다


class LoginSession(Owned, Base):
    """로그인 한 번. 쿠키의 값은 저장하지 않고 되돌릴 수 없는 해시(지문)만 둔다."""

    __tablename__ = "login_sessions"
    __table_args__ = (
        # 소속이 사라지면 그 사람의 로그인도 함께 사라진다
        ForeignKeyConstraint(
            ["workspace_id", "user_id"],
            ["memberships.workspace_id", "memberships.user_id"],
            ondelete="CASCADE",
        ),
        # 기기 하나는 로그인 하나에만 묶인다. 다른 계정의 알림이 같은 휴대폰에 뜨지 않게 한다
        Index("uq_login_sessions_push_endpoint", text("(push ->> 'endpoint')"), unique=True),
    )

    user_id: Mapped[int]  # 로그인한 사용자
    token_hash: Mapped[str] = mapped_column(unique=True)  # 쿠키 값의 SHA-256 해시
    expires_at: Mapped[datetime]  # 이때부터 쓸 수 없다
    revoked_at: Mapped[datetime | None]  # 로그아웃한 시각
    push: Mapped[dict | None]  # 이 기기의 구독 정보(보낼 주소와 암호화 키). 로그아웃하면 비운다


class TermsAgreement(Base):
    """이용약관에 동의한 기록. 고치지 않고 약관의 판마다 한 줄씩 남긴다."""

    __tablename__ = "terms_agreements"
    __table_args__ = (
        # 계정을 지우면 동의 기록도 함께 사라진다
        ForeignKeyConstraint(
            ["workspace_id", "user_id"],
            ["memberships.workspace_id", "memberships.user_id"],
            ondelete="CASCADE",
        ),
    )

    workspace_id: Mapped[int] = mapped_column(primary_key=True)  # 사업장
    user_id: Mapped[int] = mapped_column(primary_key=True)  # 동의한 사람
    version: Mapped[int] = mapped_column(primary_key=True)  # 약관의 판
    agreed_at: Mapped[datetime]  # 동의한 시각


class RequestKey(Base):
    """이미 처리한 요청과 그 답. 같은 요청이 또 오면 저장된 답을 그대로 돌려준다."""

    __tablename__ = "request_keys"

    workspace_id: Mapped[int] = mapped_column(
        ForeignKey("workspaces.id"), primary_key=True
    )  # 사업장
    key: Mapped[str] = mapped_column(primary_key=True)  # 화면이 만든 요청 번호
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))  # 보낸 사람
    method: Mapped[str]  # POST, PATCH 같은 요청 종류
    path: Mapped[str]  # 요청한 주소
    body_hash: Mapped[str]  # 요청 내용의 해시. 같은 번호에 다른 내용인지 알아낸다
    response: Mapped[dict]  # 처음 돌려준 답
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())  # 처리한 시각
