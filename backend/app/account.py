"""설정 요약, 탈퇴 선택과 사업장 하나의 자료 삭제."""

from datetime import date, timedelta  # 한국 날짜와 날수
from typing import Literal  # 확인한 값만 허용

from fastapi import APIRouter  # 업무 주소
from pydantic import BaseModel  # 요청 검사
from sqlalchemy import delete, func, select, text, update  # 자료 읽기와 삭제
from sqlalchemy.orm import Session  # DB 작업 단위

from app import clock, legal  # 서버 시각, 약관
from app.auth import kakao  # 카카오 연결 끊기
from app.auth.session import Me  # 로그인 정보
from app.config import settings  # 환경 변수
from app.db import DB, Base  # DB와 등록된 표
from app.errors import AppError  # 업무 오류
from app.idempotency import RunOnce, lock_workspace  # 중복 방지와 사업장 잠금
from app.models import (  # 설정과 집계에 쓰는 표
    LoginSession,  # 로그인한 기기
    Membership,  # 사용자 소속
    Product,  # 상품
    PurchaseOrder,  # 발주서
    PurchaseOrderLine,  # 발주서 상품
    Supplier,  # 거래처
    TermsAgreement,  # 약관 동의 기록
    User,  # 사용자
    Workspace,  # 사업장
)
from app.shop.facts import SAFETY_DAYS, SPAN_DAYS, first  # 기존 계산 기본값

router = APIRouter(prefix="/api/account", tags=["설정과 탈퇴"])  # 설정 주소
RETENTION_DAYS = 30  # 확정된 복구 기간


def withdrawal(workspace: Workspace, today: date) -> dict | None:  # 날짜를 밖에서 받는다
    """선택 전 화면에서 보여 줄 삭제 날짜와 복구 가능 여부."""
    if workspace.withdrawn_on is None:  # 사용 중인 사업장
        return None  # 탈퇴하지 않았다
    delete_on = workspace.withdrawn_on + timedelta(days=RETENTION_DAYS)  # 삭제 날짜
    return {"delete_on": delete_on, "can_restore": today < delete_on}  # 당일부터 복구 불가


@router.get("")  # 설정과 탈퇴 전 요약
def read_account(me: Me, db: DB) -> dict:  # 사업장은 로그인에서만 받는다
    workspace = db.get_one(Workspace, me.workspace_id)  # 우리 사업장
    today = clock.seoul_today()  # 한국 날짜
    counts = {}  # 이름 왼쪽, 숫자 오른쪽으로 보여 줄 개수
    for name, model in (("products", Product), ("suppliers", Supplier), ("orders", PurchaseOrder)):
        counts[name] = db.scalar(  # 저장된 자료 수
            select(func.count()).select_from(model).where(model.workspace_id == me.workspace_id)
        )  # 실제 개수이므로 빈 목록은 0이다
    counts["incoming"] = db.scalar(  # 오는 중인 발주서 수
        select(func.count(func.distinct(PurchaseOrderLine.order_id))).where(
            PurchaseOrderLine.workspace_id == me.workspace_id,  # 우리 사업장만
            PurchaseOrderLine.status == "ordered",  # 아직 도착하지 않은 주문
        )
    )
    defaults = {}  # 직접 선택한 값과 앱 기본값
    for name, fallback in (("lead_days", None), ("span_days", SPAN_DAYS), ("safety_days", SAFETY_DAYS)):
        value = getattr(workspace, name)  # 저장된 값
        defaults[name] = {"value": first(value, fallback), "source": "app" if value is None else "user"}
    return {  # 화면에 필요한 요약만 준다
        "counts": counts,  # 자료 개수
        "defaults": defaults,  # 값의 출처
        "delete_on": (workspace.withdrawn_on or today) + timedelta(days=RETENTION_DAYS),
        "support_url": settings.support_url if settings.support_url.startswith(("https://", "http://")) else None,
    }


@router.post("/leave")  # 탈퇴 선택
def leave(me: Me, db: DB, once: RunOnce) -> dict:  # 같은 요청은 한 번만
    def work() -> dict:  # 잠근 뒤 실행한다
        workspace = db.get_one(Workspace, me.workspace_id)  # 로그인한 사업장
        workspace.withdrawn_on = clock.seoul_today()  # 오늘부터 30일
        workspace.notify_on, workspace.seen_on = False, None  # 알림과 계산 중단
        db.execute(  # 모든 기기에서 로그아웃한다
            update(LoginSession).where(LoginSession.workspace_id == me.workspace_id)
            .values(revoked_at=clock.now(), push=None)  # 구독 정보도 비운다
        )
        return {"delete_on": workspace.withdrawn_on + timedelta(days=RETENTION_DAYS)}  # 안내 날짜
    return once(None, work)  # 탈퇴와 응답을 함께 저장한다


class Agree(BaseModel):  # 이용약관 동의
    version: int  # 화면에서 본 약관의 판


@router.post("/agree")  # 이용약관에 동의
def agree(body: Agree, me: Me, db: DB, once: RunOnce) -> dict:  # 같은 요청은 한 번만
    def work() -> dict:  # 잠근 뒤 실행한다
        now = legal.published()  # 지금 공개한 글
        if now is None or now["version"] != body.version:  # 보는 사이에 글이 바뀌었다
            raise AppError(409, "TERMS_CHANGED", "이용약관이 바뀌었어요. 화면을 새로 열어 주세요")
        if legal.needs_terms(db, me.workspace_id, me.user_id):  # 다른 기기에서 먼저 했으면 그대로 둔다
            db.add(TermsAgreement(  # 고치지 않고 판마다 한 줄씩 남긴다
                workspace_id=me.workspace_id, user_id=me.user_id,
                version=body.version, agreed_at=clock.now(),
            ))
        return {"agreed": True}  # 업무를 열 수 있다
    return once(body, work)  # 동의와 응답을 함께 저장한다


@router.post("/logout-all")  # 모든 기기에서 로그아웃
def logout_all(me: Me, db: DB, once: RunOnce) -> dict:  # 같은 요청은 한 번만
    def work() -> dict:  # 잠근 뒤 실행한다
        db.execute(  # 본인의 살아 있는 로그인만 끊는다
            update(LoginSession).where(
                LoginSession.workspace_id == me.workspace_id,  # 우리 사업장
                LoginSession.user_id == me.user_id,  # 로그인한 본인
                LoginSession.revoked_at.is_(None),  # 이미 끊은 시각은 바꾸지 않는다
            ).values(revoked_at=clock.now(), push=None)  # 일반 로그아웃처럼 알림도 끊는다
        )
        return {"logged_out": True}  # 지금 기기도 함께 끊겼다
    return once(None, work)  # 로그아웃과 응답을 함께 저장한다


def pending(db: Session, workspace_id: int, today: date) -> Workspace:  # 선택 상태 검사
    workspace = db.get_one(Workspace, workspace_id)  # 잠근 사업장
    if withdrawal(workspace, today) is None:  # 사용 중이면 지우거나 복구하지 않는다
        raise AppError(409, "NOT_WITHDRAWN", "탈퇴한 가게만 선택할 수 있어요")  # 잘못된 선택
    return workspace  # 선택 대기 중


@router.post("/restore")  # 복구 선택
def restore(me: Me, db: DB, once: RunOnce) -> dict:  # 한 번만 복구한다
    def work() -> dict:  # 잠금 안에서 검사한다
        today = clock.seoul_today()  # 날짜를 한 번 받는다
        workspace = pending(db, me.workspace_id, today)  # 선택 전인지 본다
        if not withdrawal(workspace, today)["can_restore"]:  # 30일 경계
            raise AppError(409, "RESTORE_EXPIRED", "복구할 수 있는 30일이 지났어요")  # 기간 종료
        workspace.withdrawn_on = None  # 계산을 다시 열 수 있다
        return {"restored": True}  # 알림은 꺼진 채 직접 다시 켠다
    return once(None, work)  # 중복 요청에도 같은 응답


def clear_business(db: Session, workspace_id: int) -> None:  # 확인한 사업장만 비운다
    db.execute(  # 기존 이력 보호 장치의 사업장 한정 예외를 쓴다
        text("SELECT set_config('app.purge_workspace', :workspace, true)"),
        {"workspace": str(workspace_id)},  # 이 작업 안에서만 허용한다
    )
    keep = {"workspaces", "users", "memberships", "login_sessions", "terms_agreements"}  # 로그인과 동의
    for table in reversed(Base.metadata.sorted_tables):  # 참조하는 자료부터 지운다
        if table.name not in keep and "workspace_id" in table.c:  # 사업장 소유 자료만
            db.execute(delete(table).where(table.c.workspace_id == workspace_id))  # 반드시 한 곳
    db.execute(text("SELECT set_config('app.purge_workspace', '', true)"))  # 삭제 허용을 닫는다


class Reset(BaseModel):  # 즉시 삭제 확인
    confirm: Literal[True]  # 확인하지 않으면 거절한다


@router.post("/reset")  # 비우고 새로 시작
def reset(body: Reset, me: Me, db: DB, once: RunOnce) -> dict:  # 확인과 중복 방지
    def work() -> dict:  # 잠근 뒤만 삭제한다
        workspace = pending(db, me.workspace_id, clock.seoul_today())  # 탈퇴 상태만
        # 계속 쓸 사람이라 카카오 연결은 끊지 않는다. 회원번호가 바뀌면 새 가게로 못 들어온다
        clear_business(db, me.workspace_id)  # 이 사업장의 업무 자료만 지운다
        for column in Workspace.__table__.columns:  # 설정도 처음으로 되돌린다
            if column.nullable:  # 번호와 만든 시각은 유지한다
                setattr(workspace, column.name, None)  # 미응답으로 되돌린다
        return {"reset": True}  # 처음 설정으로 간다
    return once(body, work)  # 새 시작도 한 번만


def purge_due(db: Session, workspace_id: int, today: date) -> bool:  # 날짜를 인자로 받는다
    """30일이 지난 사업장을 지운다. 회원번호는 unlink_left가 카카오 연결을 끊은 뒤 지운다."""
    lock_workspace(db, workspace_id)  # 복구와 삭제가 겹치지 않게 한다
    workspace = db.get(Workspace, workspace_id)  # 앞선 실행이 이미 지웠을 수 있다
    state = withdrawal(workspace, today) if workspace else None  # 삭제 대상인지 본다
    if state is None or state["can_restore"]:  # 사용 중이거나 아직 30일 전
        return False  # 아무것도 바꾸지 않는다
    clear_business(db, workspace_id)  # 이력도 해당 사업장만 지운다
    db.execute(delete(LoginSession).where(LoginSession.workspace_id == workspace_id))  # 기기 삭제
    db.execute(delete(Membership).where(Membership.workspace_id == workspace_id))  # 소속 삭제
    db.execute(delete(Workspace).where(Workspace.id == workspace_id))  # 사업장 삭제
    db.commit()  # 카카오가 답하지 않아도 자료 삭제는 여기서 끝난다
    return True  # 삭제 완료


def left_users(db: Session) -> list[int]:  # 연결을 끊을 사람
    """소속이 없는 사용자. 소속은 purge_due만 지우므로 모두 삭제일이 지난 사람이다."""
    return list(db.scalars(
        select(User.id).outerjoin(Membership, Membership.user_id == User.id)
        .where(Membership.user_id.is_(None)).order_by(User.id)  # 오래된 순서
    ))


def unlink_left(db: Session, user_id: int) -> None:  # 한 사람씩 확정한다
    """카카오 연결을 끊고 회원번호를 지운다. 못 끊으면 KakaoError가 나고 다음 실행에서 다시 한다."""
    user = db.scalar(  # 겹친 실행이 잡고 있으면 건너뛴다. 로그인은 이 잠금이 풀릴 때까지 기다린다
        select(User).where(User.id == user_id).with_for_update(skip_locked=True)
    )
    # 소속은 잠근 뒤에 따로 본다. 그 사이 다시 로그인해 새 가게를 만든 사람은 끊으면 안 된다
    if user is None or db.scalar(select(Membership.user_id).where(Membership.user_id == user_id)):
        return
    if user.kakao_id > 0:  # 시험용 로그인(-1)은 카카오에 없는 사람이다
        kakao.unlink(user.kakao_id)
    db.delete(user)  # 마지막으로 남은 회원번호를 지운다
    db.commit()  # 여기서 꺼져도 다음 실행은 "이미 끊김"을 받고 지운다
