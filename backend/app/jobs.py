"""매일 하는 계산과 알림. `python -m app.jobs`는 한 번 돌고 끝난다. 5분마다 부른다.

사업장마다: 잠금 → 할 차례인지 보기 → 다시 계산 → 보낼 말 정하기 → 저장 → 잠금 밖에서 보내기.
보내기 전에 "했다"고 저장하므로 두 실행이 겹치거나 중간에 꺼져도 두 번 보내지 않는다.
"""

from datetime import date, datetime, timedelta  # 날짜, 시각, 날수
from typing import NamedTuple  # 이름 붙은 묶음

from sqlalchemy import delete, select, update  # 지우는 문장, 찾는 문장, 고치는 문장
from sqlalchemy.orm import Session  # DB 작업 단위

from app import clock  # 지금 시각
from app.account import left_users, purge_due, unlink_left  # 30일 지난 사업장 삭제, 카카오 끊기
from app.auth.session import devices  # 알림을 받을 기기
from app.calc.notify import (  # 언제, 어떤 말로 보낼지
    DEFAULT_HOUR,
    NIGHT_HOUR,
    STOP_TEXT,
    Goods,
    Turn,
    is_away,
    may_tell,
    notice,
    whose_turn,
)
from app.db import SessionLocal  # DB 작업 단위를 만드는 틀
from app.idempotency import lock_workspace  # 사업장 잠그기
from app.models import LoginSession, PurchaseOrderLine, RequestKey, Workspace  # 표
from app.push import public_key, send_push  # 키가 있는지, 보내기
from app.shop.facts import Facts, first, oldest_place  # 상품에 대해 읽고 계산한 것
from app.shop.speed import refresh_speeds  # 판매 속도 질문을 최신 자료에 맞춘다
from app.shop.suggestions import refresh_suggestions  # 다시 계산해 저장하기

KEEP_DAYS = 30  # 끝난 로그인과 요청 기록을 두는 날수. 개인정보 처리방침에 적은 기간과 같아야 한다


class Outbox(NamedTuple):
    """잠금을 푼 뒤 보낼 것."""

    workspace_id: int  # 어느 사업장의 알림인지
    text: str  # 보낼 말
    until: datetime  # 이때부터는 보내지 않는다
    to: list[tuple[int, dict]]  # (로그인 번호, 구독 정보)


def ends_soon(facts: Facts) -> bool:
    """내일까지 다 떨어지는지. 재고를 모르면 떨어진다고 말하지 않는다."""
    day = facts.usual and facts.usual.result.stockout_on
    return day is not None and day <= facts.today + timedelta(days=1)


def refilled(facts: Facts) -> bool:
    """오는 물건을 빼고도 내일 팔 것이 있는지. 예정일이 되었을 뿐 아직 안 온 것은 넣지 않는다."""
    return None not in (facts.stock, facts.daily) and facts.stock.quantity > facts.daily


def late_since(line: PurchaseOrderLine) -> date:
    """무엇을 기준으로 늦었는지: 예정일, 모르면 답한 날, 답한 적도 없으면 적은 날."""
    due = None if line.due_state == "unknown" else line.due_on
    return first(due, line.due_answered_on, line.created_at.astimezone(clock.SEOUL).date())


def new_late(facts: Facts) -> list[PurchaseOrderLine]:
    """아직 알리지 않은 늦은 줄."""
    return [line for line, _ in facts.questions if line.due_told_on != late_since(line)]


def goods_of(facts: Facts) -> Goods:
    """상품 하나에서 알림에 쓰는 것만 고른다.

    보류한 상품은 wanted에서 이미 빠진다. 다른 곳에서 주문한 것은 보류 중이어도 알린다.
    """
    if facts.product.status == "stopped":  # 안 파는 상품은 알리지 않는다
        return Goods()
    to_do = facts.wanted or facts.approved or facts.questions  # 사용자가 할 일이 있는지
    return Goods(
        urgent=bool(to_do) and ends_soon(facts) and not facts.product.urgent_told,
        wanted=facts.wanted,
        waiting=facts.approved is not None,
        late=bool(new_late(facts)),
        delivers_weekend=facts.rule is not None and facts.rule.delivers_weekend,
        closure=bool(facts.closure_alerts),  # 쉬기 전 주문 알림은 주말에도 보낸다
    )


def mark_told(shop: dict[int, Facts], turn: Turn, today: date) -> None:
    """이번에 알린 것을 적는다. 급한 상품과 늦은 줄은 한 번만 알린다."""
    for facts in shop.values():
        goods = goods_of(facts)
        if not may_tell(today, goods):  # 주말에 쉰 상품은 월요일에 알린다
            continue
        if goods.urgent:
            facts.product.urgent_told = True
        if turn == "daily" and goods.late:  # 늦은 줄은 매일 묶음에서만 알린다
            for line in new_late(facts):
                line.due_told_on = late_since(line)


def check(db: Session, workspace_id: int) -> Outbox | None:
    """사업장 한 곳을 계산하고 저장까지 한다. 할 차례가 아니면 None."""
    lock_workspace(db, workspace_id)  # 앞선 실행이나 화면의 저장이 끝날 때까지 기다린다
    now = clock.now().astimezone(clock.SEOUL)  # 기다린 뒤 한 번만 본다. 날짜와 시각이 안 어긋난다
    today = now.date()
    workspace = db.get(Workspace, workspace_id)  # 이미 삭제됐을 수도 있다
    if workspace is None or workspace.withdrawn_on is not None:  # 탈퇴하면 계산도 멈춘다
        return None  # 선택 전에는 아무것도 바꾸지 않는다
    hour = first(workspace.notify_hour, DEFAULT_HOUR)
    turn = whose_turn(now, hour, workspace.daily_on, workspace.urgent_on)
    if turn is None or workspace.seen_on is None:
        return None
    shop = refresh_suggestions(db, workspace_id, today)  # 알림을 안 받아도 계산은 한다
    for facts in shop.values():
        if facts.product.urgent_told and refilled(facts):
            facts.product.urgent_told = False  # 다시 급해지면 또 알린다
    if turn == "daily":
        workspace.daily_on = today
    else:
        workspace.urgent_on = today
    to = []  # 푸시 키가 없거나 알림을 껐으면 아무에게도 보내지 않는다
    if public_key() and workspace.notify_on:
        to = [(row.id, row.push) for row in db.scalars(devices(workspace_id))]
    if turn == "daily" and is_away(today, workspace.seen_on):
        text = STOP_TEXT
        workspace.seen_on = None  # 오늘 화면을 다시 열 때까지 계산도 쉰다
    else:
        oldest = oldest_place(db, workspace_id, today)  # 가장 묵은 판매 자료
        days_old = oldest and oldest["days_old"]
        speeds = refresh_speeds(db, workspace_id, today, shop) if turn == "daily" else []  # 아침 질문
        untold = [row for row in speeds if row.told_on is None]  # 처음 알리는 질문만 센다
        text = notice(turn, today, map(goods_of, shop.values()), days_old, len(untold))
        if text and to:  # 받을 기기가 없으면 알린 것이 아니다
            mark_told(shop, turn, today)
            for row in untold:  # 다음 아침부터는 이미 알린 질문으로 본다
                row.told_on = today  # 다른 알림과 함께 저장한다
    db.commit()  # 잠금이 풀린다
    night = now.replace(hour=NIGHT_HOUR, minute=0, second=0)  # 밤 9시가 지나면 버리게 한다
    return Outbox(workspace_id, text or "", night, to if text else [])


def still_wants(box: Outbox, session_id: int, push: dict) -> bool:
    """앞 기기의 답을 기다리는 동안 로그아웃하거나, 다른 계정으로 옮기거나, 알림을 끄지 않았는지."""
    same = devices(box.workspace_id).where(
        LoginSession.id == session_id, LoginSession.push["endpoint"].astext == push["endpoint"]
    )
    with SessionLocal() as db:
        workspace = db.get(Workspace, box.workspace_id)  # 기다리는 동안 삭제됐을 수도 있다
        return bool(  # 탈퇴 뒤에는 보내지 않는다
            workspace and workspace.withdrawn_on is None and workspace.notify_on and db.scalar(same)
        )


def deliver(box: Outbox) -> list[bool]:
    """기기마다 한 번 보내고 받았는지를 준다. 실패해도 다시 보내지 않는다."""
    results = []
    for session_id, push in box.to:
        # shortcut: 차례로 보내서 답이 없는 기기마다 10초를 기다린다. 사업장이 수십 곳이 되면 나눠 보낸다
        if not still_wants(box, session_id, push):
            continue
        left = int((box.until - clock.now()).total_seconds())  # 푸시 서버가 맡아 둘 시간(초)
        if left <= 0:  # 기다리는 동안 밤이 됐다
            break
        sent, answer = send_push(push, box.text, left)
        results.append(sent)
        if answer in (404, 410):  # 앱을 지웠거나 알림을 끈 기기다
            with SessionLocal() as db:
                gone = LoginSession.push["endpoint"].astext == push["endpoint"]
                # 그 사이 새로 등록한 구독은 지우지 않는다
                db.execute(
                    update(LoginSession)
                    .where(LoginSession.id == session_id, gone)
                    .values(push=None)
                )
                db.commit()
    return results


def purge_old(db: Session, now: datetime) -> None:
    """끝난 지 30일 지난 로그인과 30일 지난 요청 기록을 모든 사업장에서 지운다."""
    limit = now - timedelta(days=KEEP_DAYS)  # 이 시각까지의 기록을 지운다
    # 로그아웃했으면 그때부터, 아니면 로그인 기간이 끝난 때부터 30일을 센다
    ended = LoginSession.revoked_at.is_(None) & (LoginSession.expires_at <= limit)
    db.execute(delete(LoginSession).where(
        # 기간이 끝나도 로그아웃하지 않은 기기는 알림을 계속 받으므로 남긴다
        (LoginSession.revoked_at <= limit) | (ended & LoginSession.push.is_(None))
    ))
    # shortcut: 5분마다 표를 모두 읽는다. 요청 기록이 수십만 줄이 되면 created_at 색인을 더한다
    db.execute(delete(RequestKey).where(RequestKey.created_at <= limit))
    db.commit()  # 둘을 함께 확정한다


def unlink_all() -> int:
    """자료를 지운 사람들의 카카오 연결을 끊고, 못 끊은 수를 준다. 다음 실행이 다시 한다."""
    with SessionLocal() as db:
        ids = left_users(db)
    failed = 0
    for user_id in ids:
        # shortcut: 차례로 끊어서 카카오가 멈추면 한 사람에 5초쯤 기다린다. 수십 명이 밀리면 나눠 한다
        try:
            with SessionLocal() as db:  # 실패하면 닫히면서 잠금이 풀리고 회원번호가 남는다
                unlink_left(db, user_id)
        except Exception:  # noqa: BLE001 - 한 사람이 안 돼도 다음 사람으로 간다
            failed += 1
    return failed


def run() -> str:
    """모든 사업장을 한 번 돌고 개수만 적은 한 줄을 준다. 이름과 구독 주소는 남기지 않는다."""
    unpurged = ""  # 오래된 기록을 못 지웠을 때만 적는다
    try:
        with SessionLocal() as db:  # 오류가 나면 되돌리고 5분 뒤에 다시 한다
            purge_old(db, clock.now())
    except Exception as error:  # noqa: BLE001 - 못 지워도 계산과 알림은 계속한다
        unpurged = f", 오래된 기록 못 지움({type(error).__name__})"
    with SessionLocal() as db:
        ids = db.scalars(select(Workspace.id).where(  # 계산 대상과 삭제 대상을 함께 찾는다
            Workspace.seen_on.is_not(None) | Workspace.withdrawn_on.is_not(None)
        )).all()
    done, broken, results = 0, [], []
    for workspace_id in ids:
        try:
            with SessionLocal() as db:  # 오류가 나면 닫히면서 되돌아간다. 5분 뒤에 다시 한다
                if purge_due(db, workspace_id, clock.seoul_today()):  # 날짜는 밖에서 전달한다
                    continue  # 지운 사업장은 계산하지 않는다
                box = check(db, workspace_id)
            if box:
                done += 1
                results += deliver(box)
        except Exception as error:  # noqa: BLE001 - 한 곳이 틀려도 다음 곳으로 간다
            broken.append(type(error).__name__)  # 오류 글에는 상품명이 들어 있을 수 있다
    line = f"계산 {done}곳, 보냄 {sum(results)}건, 실패 {results.count(False)}건"
    if broken:
        line += f", 계산 못 한 곳 {len(broken)}곳({', '.join(sorted(set(broken)))})"
    left = unlink_all()  # 카카오가 느려도 알림이 늦지 않게 맨 뒤에 한다
    return line + unpurged + (f", 카카오 연결 못 끊은 계정 {left}개" if left else "")


if __name__ == "__main__":
    print(run())
