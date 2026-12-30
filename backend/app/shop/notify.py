"""알림을 받을지, 언제 받을지, 어느 기기로 받을지. 보내는 일은 app/jobs.py가 한다."""

from typing import Annotated, Self  # 값의 범위와 현재 요청 타입

from fastapi import APIRouter, Request  # 주소 묶음, 요청
from pydantic import BaseModel, Field, model_validator  # 요청 내용의 모양과 조건
from sqlalchemy import func, select, update  # DB 함수, 찾고 고치는 문장

from app.auth.router import read_me  # 알림 설정까지 보여 주는 함수
from app.auth.session import SESSION_COOKIE, Me, token_hash  # 로그인한 사람과 쿠키
from app.calc.notify import FIRST_HOUR, LAST_HOUR  # 고를 수 있는 시간
from app.clock import seoul_today  # 한국 날짜로 오늘
from app.db import DB  # 요청마다 빌리는 DB 작업 단위
from app.errors import AppError  # 업무 오류
from app.idempotency import RunOnce  # 한 번만 처리하기
from app.models import LoginSession, Workspace  # 표
from app.push import PUSH_ADDRESS, Subscription  # 주소 검사, 구독 정보

router = APIRouter(prefix="/api")  # 모든 주소가 /api로 시작한다


class NotifyChange(BaseModel):
    """받을지와 시간. 시간을 안 보내면 그대로 둔다."""

    on: bool | None = None  # 빼면 받겠다는 답을 그대로 둔다
    hour: Annotated[int, Field(ge=FIRST_HOUR, le=LAST_HOUR)] | None = None  # 빼면 시간을 그대로 둔다

    @model_validator(mode="after")  # 바꿀 값이 있는지 본다
    def has_change(self) -> Self:  # 보낸 값만 검사한다
        if self.on is None and ("on" in self.model_fields_set or self.hour is None):  # 빈 답과 빈 요청
            raise ValueError("알림을 받을지 또는 시간을 골라 주세요")  # 바꿀 값을 알려 달라고 한다
        return self  # 유효한 요청을 넘긴다


@router.put("/push")
def register(body: Subscription, request: Request, me: Me, db: DB, once: RunOnce) -> dict:
    """이 기기의 구독을 지금 로그인에 붙인다. 다른 로그인에 있던 것은 옮겨 온다."""
    if not PUSH_ADDRESS.fullmatch(body.endpoint):  # 알려진 푸시 서버가 아니면
        raise AppError(400, "BAD_PUSH_ADDRESS", "이 브라우저에서는 알림을 받을 수 없어요")
    mine = LoginSession.token_hash == token_hash(request.cookies[SESSION_COOKIE])  # 지금 로그인

    def work() -> dict:
        # 두 계정이 같은 기기를 함께 등록하면 하나씩 한다. 사업장이 달라 사업장 잠금으로는 못 막는다
        db.execute(select(func.pg_advisory_xact_lock(func.hashtext(body.endpoint))))
        same = LoginSession.push["endpoint"].astext == body.endpoint  # 같은 기기
        # 다른 계정의 로그인이어도 비운다. 안 그러면 그 계정의 알림이 이 기기에 계속 뜬다
        db.execute(update(LoginSession).where(same, ~mine).values(push=None))
        alive = LoginSession.revoked_at.is_(None)  # 기다리는 사이 로그아웃하지 않았는지
        saved = db.execute(update(LoginSession).where(mine, alive).values(push=body.model_dump()))
        if not saved.rowcount:  # 끊은 로그인에는 구독을 남기지 않는다
            raise AppError(401, "LOGIN_REQUIRED", "로그인이 필요해요")
        return read_me(me, db)

    return once(body, work)


@router.patch("/notify")
def change(body: NotifyChange, me: Me, db: DB, once: RunOnce) -> dict:
    """알림을 켜고 끄거나 시간을 바꾼다. 사업장 전체에 적용한다."""

    def work() -> dict:
        workspace = db.get_one(Workspace, me.workspace_id)
        if body.on and not workspace.notify_on:  # 지금 켰으면 내일부터 보낸다
            workspace.daily_on = workspace.urgent_on = seoul_today()
        if body.on is not None:  # 시간만 바꾸면 알림을 받을지에 대한 답은 그대로 둔다
            workspace.notify_on = body.on  # 사용자가 고른 답을 저장한다
        if body.hour is not None:
            workspace.notify_hour = body.hour
        db.flush()
        return read_me(me, db)

    return once(body, work)
