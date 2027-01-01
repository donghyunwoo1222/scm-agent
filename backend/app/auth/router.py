"""로그인 주소들과 /api/me."""

import secrets  # 짐작할 수 없는 무작위 값과 안전한 비교

from fastapi import APIRouter, Request, Response  # 주소 묶음, 요청, 응답
from fastapi.responses import RedirectResponse  # 다른 화면으로 보내는 응답

from app.account import withdrawal  # 복구 선택 상태
from app.auth import kakao  # 카카오에 묻는 일
from app.auth.session import (  # 로그인 함수들
    SESSION_COOKIE,
    SESSION_DAYS,
    Me,
    devices,
    log_in,
    log_out,
    token_hash,
)
from app.calc.notify import DEFAULT_HOUR  # 시간을 고르지 않았을 때
from app.clock import seoul_today  # 한국 날짜로 오늘
from app.config import settings  # 환경 변수에서 읽은 설정
from app.db import DB  # 요청마다 빌리는 DB 작업 단위
from app.errors import AppError  # 업무 오류
from app.legal import needs_terms, published  # 약관 동의와 공개한 글
from app.models import Workspace  # 사업장 표
from app.push import public_key  # 알림을 신청할 때 쓰는 키

router = APIRouter(prefix="/api")  # 모든 주소가 /api로 시작한다

STATE_COOKIE = "scm_kakao_state"  # 카카오에 다녀오는 동안만 쓰는 쿠키
STATE_PATH = "/api/auth/kakao"  # 그 쿠키를 보내는 주소 범위
DEV_KAKAO_ID = -1  # 시험용 사용자. 진짜 회원번호와 겹치지 않게 0보다 작은 수를 쓴다


def set_cookie(response: Response, name: str, value: str, seconds: int, path: str) -> None:
    """화면 코드가 읽을 수 없는 쿠키를 넣는다."""
    response.set_cookie(
        name,
        value,
        max_age=seconds,  # 이만큼 지나면 브라우저가 버린다
        path=path,  # 이 주소 아래로만 보낸다
        httponly=True,  # 화면 코드가 읽지 못한다
        samesite="lax",  # 다른 사이트가 몰래 보내는 요청에는 붙지 않는다
        secure=not settings.is_dev,  # 배포에서는 https로만 보낸다
    )


def set_session_cookie(response: Response, token: str) -> None:
    """로그인 쿠키를 넣는다."""
    set_cookie(response, SESSION_COOKIE, token, SESSION_DAYS * 24 * 60 * 60, "/")


@router.get("/auth/kakao/start")
def kakao_start() -> Response:
    """카카오 로그인 화면으로 보낸다."""
    if not kakao.is_ready():  # 카카오 개발자 앱이 아직 없다
        raise AppError(503, "KAKAO_NOT_READY", "카카오 로그인은 아직 준비 중이에요")
    state = secrets.token_urlsafe(32)  # 이번 로그인만의 무작위 값
    response = RedirectResponse(kakao.login_url(state), 303)
    set_cookie(response, STATE_COOKIE, state, 600, STATE_PATH)  # 10분 안에 돌아와야 한다
    return response


@router.get("/auth/kakao/callback")
def kakao_callback(
    request: Request, db: DB, code: str = "", state: str = "", error: str = ""
) -> Response:
    """카카오에서 돌아온 사람을 로그인시킨다. 실패하면 첫 화면으로 보내고 이유만 붙인다."""
    saved = request.cookies.get(STATE_COOKIE, "")  # 시작할 때 이 브라우저에 넣어 둔 값
    target = "/"  # 성공하면 첫 화면으로 간다
    token = None  # 아직 로그인하지 않았다
    if error == "access_denied":  # 사용자가 카카오 화면에서 그만뒀다
        target = "/?login=cancelled"
    elif not (code and saved and secrets.compare_digest(saved.encode(), state.encode())):
        target = "/?login=failed"  # 다른 브라우저에서 시작했거나 이미 쓴 주소다
    else:
        try:
            token = log_in(db, kakao.fetch_member_id(code))
        except kakao.KakaoError:  # 카카오가 거절했거나 답이 없다
            target = "/?login=failed"
    response = RedirectResponse(target, 303)
    response.delete_cookie(STATE_COOKIE, path=STATE_PATH)  # 성공하든 실패하든 한 번만 쓴다
    if token:
        set_session_cookie(response, token)
    return response


@router.post("/auth/dev-login", status_code=204)
def dev_login(db: DB, response: Response) -> None:
    """카카오 없이 정해 둔 시험용 사용자로 들어간다. 개발할 때 켜 둔 경우에만 있다."""
    if not (settings.is_dev and settings.dev_login_enabled):
        raise AppError(404, "NOT_FOUND", "찾을 수 없어요")  # 없는 주소처럼 답한다
    set_session_cookie(response, log_in(db, DEV_KAKAO_ID))


@router.post("/auth/logout", status_code=204)
def logout(request: Request, db: DB, response: Response) -> None:
    """로그아웃한다. 이미 로그아웃했어도 똑같이 답한다."""
    log_out(db, request.cookies.get(SESSION_COOKIE, ""))  # 서버에서 끊는다
    response.delete_cookie(SESSION_COOKIE, path="/")  # 브라우저에서도 지운다


@router.get("/legal")
def read_legal() -> dict:
    """공개한 처리방침과 이용약관. 로그인 전에도 읽는다. 미완성이면 null이다."""
    return {"legal": published()}


@router.get("/me")
def read_me(me: Me, db: DB) -> dict:
    """로그인한 사업장의 이름과 기본값. 비어 있는(null) 값은 아직 답하지 않은 것이다."""
    workspace = db.get_one(Workspace, me.workspace_id)  # 로그인 정보의 사업장만 읽는다
    return {
        "workspace": {
            "name": workspace.name,
            "safety_days": workspace.safety_days,
            "span_days": workspace.span_days,
            "lead_days": workspace.lead_days,
            "count_weekends": workspace.count_weekends,
            "delivers_weekend": workspace.delivers_weekend,
        },
        # 걸리는 날은 앱이 대신 채우지 않고 꼭 묻는 값이라, 답했으면 첫 설정을 마친 것으로 본다
        "setup_done": workspace.lead_days is not None,
        "withdrawal": withdrawal(workspace, seoul_today()),  # 선택 전 업무 화면을 열지 않는다
        "needs_terms": needs_terms(db, me.workspace_id, me.user_id),  # 동의 전에도 열지 않는다
        # 화면이 적던 내용을 계정마다 나눠 두는 데 쓰는 뜻 없는 글자. 번호를 그대로 보여 주지 않는다
        "account_key": token_hash(f"{me.workspace_id}:{me.user_id}")[:16],
        "notify": {
            "on": workspace.notify_on,  # 비어 있으면 아직 묻지 않았다
            "hour": DEFAULT_HOUR if workspace.notify_hour is None else workspace.notify_hour,
            "public_key": public_key(),  # 비어 있으면 서버에서 알림을 켜지 않은 것이다
            "devices": len(db.scalars(devices(me.workspace_id)).all()),  # 알림을 받을 기기 수
        },
        "today": seoul_today(),  # 화면이 휴대폰 시각을 믿지 않게 서버의 한국 날짜를 준다
    }
