"""로그인을 저장하고, 요청마다 누구인지 확인한다."""

import hashlib  # 값을 되돌릴 수 없는 지문(해시)으로 바꾸는 도구
import secrets  # 짐작할 수 없는 무작위 값을 만드는 도구
from dataclasses import dataclass  # 값 묶음을 짧게 적는 도구
from datetime import timedelta  # 시간의 길이
from typing import Annotated  # 타입에 설명을 덧붙이는 도구

from fastapi import Depends, Request  # 요청에서 값을 꺼내는 기능
from sqlalchemy import Select, select, update  # 찾는 문장, 고치는 문장
from sqlalchemy.dialects.postgresql import insert  # 이미 있으면 넘어가는 저장
from sqlalchemy.orm import Session  # DB 작업 단위

from app import clock  # 지금 시각
from app.auth.kakao import KakaoError  # 로그인하는 사이 카카오 연결이 끊겼을 때
from app.db import DB  # 요청마다 빌리는 DB 작업 단위
from app.errors import AppError  # 업무 오류
from app.legal import needs_terms  # 약관 동의가 필요한지
from app.models import LoginSession, Membership, RequestKey, User, Workspace  # 로그인에 쓰는 표

SESSION_COOKIE = "scm_session"  # 로그인 쿠키 이름
SESSION_DAYS = 30  # [임시] 로그인이 유지되는 날수


@dataclass(frozen=True)
class LoginUser:
    """로그인한 사람. 업무 코드는 사업장 번호를 여기에서만 가져온다."""

    user_id: int  # 사용자 번호
    workspace_id: int  # 사업장 번호


def token_hash(token: str) -> str:
    """쿠키 값의 지문. DB가 새어 나가도 지문으로는 로그인할 수 없다."""
    return hashlib.sha256(token.encode()).hexdigest()


def log_in(db: Session, kakao_id: int) -> str:
    """회원번호로 로그인하고 쿠키에 넣을 값을 돌려준다. 처음이면 사업장도 만든다."""
    # 같은 사람의 첫 로그인이 겹치면 두 번째는 첫 번째가 저장을 마칠 때까지 여기서 기다린다
    db.execute(
        insert(User).values(kakao_id=kakao_id).on_conflict_do_nothing(index_elements=["kakao_id"])
    )
    # 카카오 연결을 끊는 중이거나 같은 사람의 다른 로그인이 가게를 만드는 중이면 끝날 때까지 기다린다
    user_id = db.scalar(  # 사용자 번호
        select(User.id).where(User.kakao_id == kakao_id).with_for_update(key_share=True)
    )
    if user_id is None:  # 기다리는 동안 연결이 끊겼다. 카카오 로그인부터 다시 해야 한다
        db.rollback()  # 잠금과 읽은 값을 버린다
        raise KakaoError
    workspace_id = db.scalar(
        select(Membership.workspace_id).where(Membership.user_id == user_id)
    )  # 속한 사업장
    if workspace_id is None:  # 처음 온 사람이면
        workspace = Workspace()  # 빈 사업장을 만든다. 답하지 않은 값은 비워 둔다
        db.add(workspace)
        db.flush()  # 사업장 번호를 받는다
        workspace_id = workspace.id
        db.add(Membership(workspace_id=workspace_id, user_id=user_id))  # 이 사람을 넣는다
        db.flush()  # 로그인 줄이 소속을 가리키므로 먼저 저장한다
    current = db.scalar(  # 탈퇴와 로그인 순서를 맞춘다
        select(Workspace.id).where(Workspace.id == workspace_id).with_for_update()
    )
    if current is None:  # 잠금을 기다리는 동안 자료를 지웠다
        db.rollback()  # 이미 사라진 소속은 버린다
        return log_in(db, kakao_id)  # 새 가게로 들어간다
    token = secrets.token_urlsafe(32)  # 쿠키에 넣을 무작위 값
    db.add(
        LoginSession(
            workspace_id=workspace_id,
            user_id=user_id,
            token_hash=token_hash(token),  # 원래 값은 저장하지 않는다
            expires_at=clock.now() + timedelta(days=SESSION_DAYS),
        )
    )
    db.commit()  # 사용자, 사업장, 로그인을 한 번에 확정한다
    return token


def log_out(db: Session, token: str) -> None:
    """이 쿠키의 로그인을 끊고 알림도 멈춘다. 복사해 둔 쿠키로도 다시 들어올 수 없다."""
    db.execute(
        update(LoginSession)
        .where(LoginSession.token_hash == token_hash(token), LoginSession.revoked_at.is_(None))
        .values(revoked_at=clock.now(), push=None)
    )
    db.commit()


def devices(workspace_id: int) -> Select[tuple[LoginSession]]:
    """알림을 받을 기기들. 로그인 기간이 끝났어도 로그아웃하지 않았으면 계속 받는다."""
    return select(LoginSession).where(
        LoginSession.workspace_id == workspace_id,
        LoginSession.revoked_at.is_(None),
        LoginSession.push.is_not(None),
    )


def get_me(request: Request, db: DB) -> LoginUser:
    """쿠키로 누구인지 찾는다. 없거나, 끝났거나, 로그아웃한 쿠키면 401."""
    token = request.cookies.get(SESSION_COOKIE, "")  # 쿠키가 없으면 빈 값이라 아래에서 못 찾는다
    from app.idempotency import lock_workspace  # 서로 불러오는 순환을 피한다

    match = LoginSession.token_hash == token_hash(token)  # 해당 기기의 쿠키
    workspace_id = db.scalar(select(LoginSession.workspace_id).where(match))  # 잠글 번호만 읽는다
    if workspace_id is None:  # 맞는 쿠키가 없다
        raise AppError(401, "LOGIN_REQUIRED", "로그인이 필요해요")  # 새 로그인이 필요하다
    if request.method != "GET":  # 읽기까지 잠그면 같은 가게의 화면 요청이 줄을 선다
        lock_workspace(db, workspace_id)  # 탈퇴·복구·삭제와 바꾸는 요청이 겹치지 않는다
    found = db.scalar(select(LoginSession).where(match))  # 잠금 뒤 기기 상태를 읽는다
    if found is None or found.expires_at <= clock.now():  # 지워졌거나 만료됐다
        raise AppError(401, "LOGIN_REQUIRED", "로그인이 필요해요")  # 새 로그인이 필요하다
    path = request.url.path  # 주소와 방식이 모두 맞아야 선택 화면을 연다
    if found.revoked_at is not None:  # 탈퇴나 전체 로그아웃의 응답을 못 받은 기기의 재전송만 허용한다
        saved = db.get(RequestKey, (workspace_id, request.headers.get("Idempotency-Key", "")))  # 응답
        if not (  # 새 작업은 허용하지 않는다
            saved and saved.user_id == found.user_id and saved.method == request.method == "POST"
            and saved.path == path and path in ("/api/account/leave", "/api/account/logout-all")
        ):
            raise AppError(401, "LOGIN_REQUIRED", "로그인이 필요해요")  # 끊긴 기기
        return LoginUser(user_id=found.user_id, workspace_id=workspace_id)  # 저장된 응답만 돌려준다
    workspace = db.get_one(Workspace, workspace_id)  # 잠근 사업장
    allowed = {  # 선택에 필요한 읽기와 명시한 선택만 허용한다
        ("GET", "/api/me"), ("GET", "/api/account"),  # 읽기
        ("POST", "/api/account/restore"), ("POST", "/api/account/reset"),  # 선택
    }
    if workspace.withdrawn_on is not None and (request.method, path) not in allowed:  # 선택 전 차단
        raise AppError(403, "ACCOUNT_WITHDRAWN", "자료를 되살릴지 먼저 골라 주세요")  # 업무는 멈춘다
    agreeing = {  # 동의하지 않는 사람도 로그아웃하거나 탈퇴할 수 있다
        ("GET", "/api/me"), ("GET", "/api/account"), ("POST", "/api/account/agree"),
        ("POST", "/api/account/logout-all"), ("POST", "/api/account/leave"),
    }
    if (
        workspace.withdrawn_on is None  # 되살릴지부터 고른 뒤에 묻는다
        and (request.method, path) not in agreeing
        and needs_terms(db, workspace_id, found.user_id)
    ):
        raise AppError(403, "TERMS_REQUIRED", "이용약관에 먼저 동의해 주세요")  # 업무는 아직 열지 않는다
    return LoginUser(user_id=found.user_id, workspace_id=found.workspace_id)


Me = Annotated[LoginUser, Depends(get_me)]  # 함수에서 `me: Me`라고만 쓰면 로그인을 확인한다
