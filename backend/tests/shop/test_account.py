"""설정과 탈퇴의 날짜, 복구 선택, 사업장별 삭제를 확인한다."""

from datetime import timedelta  # 삭제 날짜를 계산한다

import pytest  # 테스트 도구
from sqlalchemy import select  # 남은 자료를 읽는다

from app.auth.session import SESSION_COOKIE  # 로그인 쿠키 이름
from app.models import (
    LoginSession,  # 남은 로그인 확인
    Membership,  # 다시 만든 소속 확인
    StockEvent,  # 남은 재고 이력 확인
    SupplierClosure,  # 남은 쉬는 날 이력 확인
    User,  # 남은 회원번호 확인
    Workspace,  # 남은 사업장 확인
)
from tests.shop.conftest import TODAY  # 시험의 오늘


def again(shop, login):  # 탈퇴 뒤 같은 계정으로 다시 로그인한다
    _, token = login(1)  # 복구 선택용 로그인이다
    shop.http.cookies.clear()  # 예전 기기 쿠키를 버린다
    shop.http.cookies.set(SESSION_COOKIE, token)  # 새 쿠키를 붙인다


def test_settings_sources_and_summary(shop):  # 직접 고른 값과 기본값을 구분한다
    supplier = shop.supplier()  # 거래처 하나
    shop.product(supplier=supplier)  # 상품과 재고 이력을 만든다
    data = shop.get("/api/account")  # 설정에 필요한 자료
    assert data["counts"] == {"products": 1, "suppliers": 1, "orders": 0, "incoming": 0}
    assert data["delete_on"] == (TODAY + timedelta(days=30)).isoformat()  # 정확히 30일
    assert data["defaults"]["span_days"] == {"value": 14, "source": "app"}  # 앱 기본값
    shop.patch("/api/workspace", {"span_days": 14})  # 같은 숫자라도 직접 고른 값이다
    assert shop.get("/api/account")["defaults"]["span_days"] == {"value": 14, "source": "user"}


def test_leave_revokes_every_device_and_preserves_history(shop, login, db):  # 바로 멈추고 이력은 남긴다
    shop.product()  # 남겨야 할 재고 이력
    login(1)  # 두 번째 기기
    result = shop.post("/api/account/leave")  # 탈퇴한다
    assert result["delete_on"] == (TODAY + timedelta(days=30)).isoformat()  # 30일 뒤 삭제
    shop.get("/api/me", status=401)  # 현재 기기도 로그아웃한다
    db.expire_all()  # 다른 요청이 저장한 값을 읽는다
    sessions = list(db.scalars(select(LoginSession)))  # 모든 기기
    assert all(row.revoked_at is not None and row.push is None for row in sessions)
    assert db.scalar(select(StockEvent.id)) is not None  # 탈퇴 당일에는 이력을 지우지 않는다
    workspace = db.get(Workspace, shop.me.workspace_id)  # 멈춘 사업장
    assert workspace.notify_on is False and workspace.seen_on is None  # 알림과 계산 중단


def test_pending_login_changes_nothing_and_restore_on_day_29(shop, login, set_day, db):
    product = shop.product()  # 복구할 상품
    shop.post("/api/account/leave")  # 탈퇴한다
    set_day(29)  # 아직 30일 전이다
    again(shop, login)  # 복구 여부를 답하기 전이다
    assert shop.get("/api/me")["withdrawal"]["can_restore"] is True  # 선택 화면만 연다
    shop.get("/api/today", status=403)  # 계산하지 않는다
    shop.patch("/api/workspace", {"name": "바뀌면 안 돼요"}, status=403)  # 설정도 못 바꾼다
    db.expire_all()  # 실제 저장값을 읽는다
    assert db.get(Workspace, shop.me.workspace_id).seen_on is None  # 방문으로도 바꾸지 않는다
    first = shop.post("/api/account/restore", key="restore-once")  # 복구를 선택한다
    assert shop.post("/api/account/restore", key="restore-once") == first  # 한 번만 실행한다
    assert shop.get("/api/me")["withdrawal"] is None  # 업무를 다시 열 수 있다
    assert shop.get("/api/me")["notify"]["on"] is False  # 알림은 직접 다시 켠다
    assert shop.read(product)["id"] == product  # 상품과 재고 이력이 돌아온다


def test_cannot_restore_on_day_30(shop, login, set_day):  # 경계 날짜에는 복구할 수 없다
    shop.post("/api/account/leave")  # 탈퇴한다
    set_day(30)  # 삭제 날짜 당일
    again(shop, login)  # 로그인만으로 되살리지 않는다
    assert shop.get("/api/me")["withdrawal"]["can_restore"] is False  # 복구 선택 불가
    shop.post("/api/account/restore", status=409)  # 자료가 남아 있어도 복구를 막는다


def test_reset_requires_confirmation_and_runs_once(shop, login, db, monkeypatch):  # 새 시작을 확인한다
    from app.auth import kakao  # 실제 연결을 끊는 대신 호출을 기록한다

    calls = []  # 호출한 회원번호
    monkeypatch.setattr(kakao, "unlink", calls.append)  # 가짜 함수
    shop.product()  # 지울 업무 자료
    supplier = shop.supplier()  # 쉬는 날을 적을 거래처
    path = f"/api/suppliers/{supplier}/closures"  # 거래처의 쉬는 날 주소
    saved = shop.post(path, {"start_on": TODAY.isoformat(), "end_on": TODAY.isoformat()})  # 쉬는 날을 하루 적는다
    shop.patch(f"{path}/{saved['changed']['id']}", {"deleted": True})  # 지운 기록까지 두 줄을 남긴다
    shop.post("/api/account/leave")  # 탈퇴한다
    again(shop, login)  # 새 시작을 선택할 수 있다
    shop.post("/api/account/reset", {"confirm": False}, status=422)  # 확인 없이는 못 지운다
    assert calls == []  # 확인 전에는 연결을 건드리지 않는다
    answer = shop.post("/api/account/reset", {"confirm": True}, key="reset-once")  # 확인한다
    assert shop.post("/api/account/reset", {"confirm": True}, key="reset-once") == answer
    assert calls == []  # 계속 쓸 사람의 카카오 연결은 그대로 둔다
    assert shop.get("/api/account")["counts"]["products"] == 0  # 새로 시작한다
    assert shop.get("/api/me")["setup_done"] is False  # 처음 설정부터 다시 한다
    db.expire_all()  # 저장한 이력을 확인한다
    assert db.scalar(select(StockEvent.id)) is None  # 확인한 사업장의 자료만 지운다
    assert db.scalar(select(SupplierClosure.id)) is None  # 지운 쉬는 날의 원본 이력도 없어진다


def test_daily_purge_only_due_workspace(open_shop, login, set_day, monkeypatch, db):
    from app import jobs  # 실제 매일 일
    from app.auth import kakao  # 가짜 연결 끊기

    gone, kept = open_shop(1), open_shop(2)  # 서로 다른 사업장
    supplier = gone.supplier()  # 삭제할 거래처
    closure_dates = {"start_on": TODAY.isoformat(), "end_on": TODAY.isoformat()}  # 두 사업장에 같은 날짜를 적는다
    gone.post(f"/api/suppliers/{supplier}/closures", closure_dates)  # 탈퇴할 사업장의 쉬는 날
    kept_supplier = kept.supplier()  # 남겨 둘 사업장의 거래처
    kept.post(f"/api/suppliers/{kept_supplier}/closures", closure_dates)  # 남겨 둘 사업장의 쉬는 날
    product = gone.product(supplier=supplier)  # 삭제 대상의 재고 이력
    gone.arrive(gone.direct(supplier, [{"product_id": product, "qty": 5}]))  # 도착 이력도 만든다
    kept_product = kept.product()  # 남길 사업장의 재고 이력
    gone.post("/api/account/leave")  # 첫 사업장만 탈퇴한다
    calls = []  # 외부 연결 대신 호출만 기록한다
    monkeypatch.setattr(kakao, "unlink", calls.append)  # 실제 카카오를 부르지 않는다
    set_day(29)  # 삭제 전날
    jobs.run()  # 매일 일
    assert calls == []  # 아직 연결을 끊지 않는다
    set_day(30)  # 정확히 삭제 날짜
    jobs.run()  # 한 사업장만 지운다
    jobs.run()  # 다시 실행해도 한 번이다
    db.expire_all()  # 삭제 결과를 읽는다
    assert db.get(Workspace, gone.me.workspace_id) is None  # 대상 사업장 삭제
    assert db.get(Workspace, kept.me.workspace_id) is not None  # 다른 사업장 보존
    kept.http.cookies.set(SESSION_COOKIE, login(2)[1])  # 30일이 지나면 두 번째 가게도 다시 로그인한다
    assert kept.read(kept_product)["id"] == kept_product  # 다른 사업장의 자료도 그대로
    assert calls == [1]  # 삭제하는 날 한 번만 연결 끊기
    assert set(db.scalars(select(StockEvent.workspace_id))) == {kept.me.workspace_id}
    assert set(db.scalars(select(SupplierClosure.workspace_id))) == {kept.me.workspace_id}  # 다른 사업장의 쉬는 날을 보존한다


def test_pending_blocks_notifications_and_calculation(shop, login, monkeypatch):
    from app import jobs  # 매일 일을 시험한다

    shop.product()  # 계산할 상품
    shop.today()  # 매일 계산 대상에 넣는다
    shop.post("/api/account/leave")  # 탈퇴하면 멈춘다
    again(shop, login)  # 선택 전 로그인
    shop.patch("/api/notify", {"on": True}, status=403)  # 알림을 못 켠다
    shop.post("/api/suppliers", {"name": "새 거래처"}, status=403)  # 업무를 못 바꾼다
    calls = []  # 계산 횟수
    monkeypatch.setattr(jobs, "refresh_suggestions", lambda *args: calls.append(args))
    jobs.run()  # 매일 계산도 멈춘다
    assert calls == []  # 계산하지 않았다


def test_reset_keeps_other_workspace(open_shop, login):
    gone, kept = open_shop(1), open_shop(2)  # 두 사업장
    gone.product()  # 지울 상품
    product = kept.product()  # 남길 상품
    before = kept.read(product)  # 남길 자료 그대로 비교한다
    gone.post("/api/account/leave")  # 탈퇴한다
    again(gone, login)  # 새 시작을 고른다
    gone.post("/api/account/reset", {"confirm": True})  # 확인한 곳만 지운다
    assert kept.read(product) == before  # 남의 자료는 그대로다


def test_active_account_cannot_reset_or_restore(shop):
    shop.post("/api/account/restore", status=409)  # 탈퇴한 사업장만 복구한다
    shop.post("/api/account/reset", {"confirm": True}, status=409)  # 사용 중이면 못 지운다


def test_support_url_is_optional(shop, monkeypatch):
    from app.config import settings  # 환경 설정

    monkeypatch.setattr(settings, "support_url", "")  # 주소가 없으면 숨긴다
    assert shop.get("/api/account")["support_url"] is None  # 빈 링크를 만들지 않는다
    monkeypatch.setattr(settings, "support_url", "https://example.com/help")  # 시험용 주소
    assert shop.get("/api/account")["support_url"] == "https://example.com/help"


def test_leave_retry_only_replays_the_same_request(shop):  # 끊긴 쿠키로 새 작업은 못 한다
    answer = shop.post("/api/account/leave", key="leave-once")  # 첫 응답
    assert shop.post("/api/account/leave", key="leave-once") == answer  # 저장된 응답만 받는다
    shop.post("/api/account/leave", key="different-key", status=401)  # 새 요청은 거절한다


def test_terms_block_business_until_agreed(shop, monkeypatch, db, terms):  # 이미 가입한 사람에게도 묻는다
    from app import legal_text  # 약관의 판
    from app.models import TermsAgreement  # 동의 기록

    assert shop.get("/api/me")["needs_terms"] is True  # 동의를 받아야 한다
    assert shop.get("/api/today", status=403)["code"] == "TERMS_REQUIRED"  # 읽지도
    shop.patch("/api/workspace", {"name": "새 이름"}, status=403)  # 바꾸지도 못한다
    shop.get("/api/account")  # 탈퇴 화면에 필요한 요약은 열린다
    shop.post("/api/account/agree", {"version": 2}, status=409)  # 보지 않은 판에는 동의할 수 없다
    shop.post("/api/account/agree", {"version": 1}, key="agree-once")  # 동의한다
    shop.post("/api/account/agree", {"version": 1}, key="agree-once")  # 같은 요청
    shop.post("/api/account/agree", {"version": 1})  # 다른 기기의 요청
    assert shop.get("/api/me")["needs_terms"] is False  # 더 묻지 않는다
    shop.get("/api/today")  # 업무가 열린다
    monkeypatch.setattr(legal_text, "TERMS_VERSION", 2)  # 약관을 고쳤다
    shop.get("/api/today", status=403)  # 다시 묻는다
    shop.post("/api/account/agree", {"version": 2})  # 새 판에 동의한다
    assert sorted(db.scalars(select(TermsAgreement.version))) == [1, 2]  # 앞 판의 기록도 남는다


def test_terms_not_asked_before_publish(shop):  # 글을 공개하기 전에는 막지 않는다
    assert shop.get("/api/me")["needs_terms"] is False  # 묻지 않는다
    shop.post("/api/account/agree", {"version": 1}, status=409)  # 없는 약관에는 동의할 수 없다


def test_terms_disagree_can_leave_and_purge(shop, login, set_day, db, terms):  # 동의하지 않아도 나갈 수 있다
    from app import jobs  # 매일 일
    from app.models import TermsAgreement  # 동의 기록

    shop.post("/api/account/leave")  # 동의 없이 탈퇴한다
    again(shop, login)  # 다시 로그인한다
    shop.post("/api/account/restore")  # 되살리기가 먼저다
    shop.get("/api/today", status=403)  # 그다음 동의를 묻는다
    shop.post("/api/account/agree", {"version": 1})  # 동의한다
    shop.post("/api/account/leave")  # 다시 탈퇴한다
    again(shop, login)  # 새로 시작하려고 로그인한다
    shop.post("/api/account/reset", {"confirm": True})  # 업무 자료를 비운다
    assert shop.get("/api/me")["needs_terms"] is False  # 같은 사람의 동의는 남는다
    shop.post("/api/account/leave")  # 마지막으로 탈퇴한다
    set_day(30)  # 삭제 날짜
    jobs.run()  # 계정을 지운다
    assert db.scalar(select(TermsAgreement.version)) is None  # 동의 기록도 사라진다


def test_logout_all_revokes_only_my_devices(shop, login, db):  # 본인 로그인만 모두 끊는다
    from app.auth.session import LoginUser, token_hash  # 로그인 정보와 쿠키 지문
    from app.models import Membership, User  # 같은 가게의 다른 사람을 만든다

    _, phone = login(1)  # 본인의 두 번째 기기
    _, other = login(2)  # 다른 가게 사람
    mate = User(kakao_id=3)  # 같은 가게의 다른 사람
    db.add(mate)  # 사용자를 넣는다
    db.flush()  # 사용자 번호를 받는다
    db.add(Membership(workspace_id=shop.me.workspace_id, user_id=mate.id))  # 같은 가게에 넣는다
    db.commit()  # 로그인하기 전에 확정한다
    joined, friend = login(3)  # 같은 가게 사람의 로그인
    assert joined == LoginUser(mate.id, shop.me.workspace_id)  # 정말 같은 가게인지 본다
    for row in db.scalars(select(LoginSession)):  # 모든 기기에 알림을 켠다
        row.push = {"endpoint": f"https://push.example/{row.id}"}  # 기기마다 다른 가짜 주소
    db.commit()  # 알림을 확정한다
    answer = shop.post("/api/account/logout-all", key="logout-all-once")  # 모두 로그아웃한다
    assert shop.post("/api/account/logout-all", key="logout-all-once") == answer  # 다시 보내도 같다
    shop.post("/api/account/logout-all", key="another-key", status=401)  # 끊긴 쿠키로 새 요청은 못 한다
    shop.post("/api/account/leave", key="logout-all-once", status=401)  # 같은 번호로 탈퇴도 못 한다
    shop.get("/api/me", status=401)  # 지금 기기
    shop.http.cookies.set(SESSION_COOKIE, phone)  # 본인의 다른 기기
    shop.get("/api/me", status=401)  # 함께 끊겼다
    db.expire_all()  # 저장한 값을 다시 읽는다
    kept = {token_hash(other), token_hash(friend)}  # 남아야 할 두 사람
    for row in db.scalars(select(LoginSession)):  # 모든 로그인을 본다
        alive = row.token_hash in kept  # 남의 로그인인지
        assert (row.revoked_at is None) is alive and (row.push is not None) is alive


def test_logout_all_keeps_old_time_and_allows_new_login(shop, login, db):  # 다시 들어올 수 있다
    again(shop, login)  # 두 번째 기기로 바꾼다
    shop.http.post("/api/auth/logout")  # 두 번째 기기만 로그아웃한다
    before = db.scalar(select(LoginSession.revoked_at).where(LoginSession.revoked_at.is_not(None)))
    again(shop, login)  # 세 번째 기기로 들어온다
    shop.post("/api/account/logout-all")  # 모두 로그아웃한다
    db.expire_all()  # 저장한 값을 다시 읽는다
    times = list(db.scalars(select(LoginSession.revoked_at)))  # 끊은 시각들
    assert len(times) == 3 and None not in times and before in times  # 먼저 끊은 시각은 그대로다
    again(shop, login)  # 그 뒤의 새 로그인
    assert shop.get("/api/me")  # 정상으로 열린다


def test_request_waiting_for_leave_sees_revoked_session(shop, monkeypatch):  # 탈퇴와 겹친 저장
    from sqlalchemy import update  # 다른 요청이 저장한 결과를 흉내 낸다

    from app import clock, idempotency  # 지금 시각과 사업장 잠금

    lock = idempotency.lock_workspace  # 실제 잠금도 잡는다

    def revoke_then_lock(db, workspace_id):  # 첫 로그인 조회와 두 번째 조회 사이
        db.execute(  # 다른 요청이 끊은 쿠키를 DB에서 다시 읽어야 한다
            update(LoginSession).where(LoginSession.workspace_id == workspace_id)
            .values(revoked_at=clock.now()).execution_options(synchronize_session=False)
        )
        lock(db, workspace_id)  # 기다리던 잠금을 얻는다

    monkeypatch.setattr(idempotency, "lock_workspace", revoke_then_lock)  # 탈퇴가 먼저 끝난다
    shop.patch("/api/workspace", {"name": "바뀐 가게"}, status=401)  # 잠금 전 읽었던 쿠키로 통과하면 안 된다


@pytest.fixture
def leftover(shop, set_day, monkeypatch):  # 카카오가 답하지 않는 날에 삭제일이 된 가게
    from app import jobs  # 매일 일
    from app.auth import kakao  # 가짜 연결 끊기

    def fail(_):  # 실제 카카오는 부르지 않는다
        raise kakao.KakaoError  # 연결 끊기 실패

    shop.product()  # 삭제할 자료
    shop.post("/api/account/leave")  # 삭제 예약
    set_day(30)  # 삭제 날짜
    monkeypatch.setattr(kakao, "unlink", fail)  # 실패를 재현한다
    assert "카카오 연결 못 끊은 계정 1개" in jobs.run()  # 못 끊은 것을 보고한다
    return shop  # 회원번호만 남은 상태


def test_failed_unlink_deletes_data_and_retries(leftover, db, monkeypatch):  # 삭제도 끊기도 지킨다
    from app import jobs  # 매일 일
    from app.auth import kakao  # 가짜 연결 끊기

    db.expire_all()  # 저장된 결과
    assert db.get(Workspace, leftover.me.workspace_id) is None  # 카카오와 상관없이 지운다
    assert db.scalar(select(StockEvent.id)) is None  # 이력도 지운다
    assert db.scalar(select(LoginSession.id)) is None  # 로그인도 지운다
    assert list(db.scalars(select(User.kakao_id))) == [1]  # 다시 시도할 회원번호만 남는다
    calls = []  # 다음 실행은 성공한다
    monkeypatch.setattr(kakao, "unlink", calls.append)  # 호출을 기록한다
    assert jobs.run() == jobs.run() == "계산 0곳, 보냄 0건, 실패 0건"  # 두 번 실행한다
    assert calls == [1]  # 한 번만 끊는다
    db.expire_all()  # 다시 읽는다
    assert db.scalar(select(User.id)) is None  # 회원번호도 사라진다


def test_login_before_retry_keeps_the_link(leftover, login, db, monkeypatch):  # 돌아온 사람
    from app import jobs  # 매일 일
    from app.account import unlink_left  # 한 사람 끊기
    from app.auth import kakao  # 가짜 연결 끊기

    calls = []  # 끊은 회원번호
    monkeypatch.setattr(kakao, "unlink", calls.append)  # 이제는 성공할 수 있다
    me, _ = login(1)  # 다시 끊기 전에 새로 시작한다
    jobs.run()  # 매일 일
    unlink_left(db, me.user_id)  # 목록을 읽은 뒤에 로그인한 경우와 같다
    assert calls == []  # 쓰고 있는 사람의 연결은 그대로다
    assert db.scalar(select(Membership.workspace_id)) == me.workspace_id  # 새 가게도 그대로다


def test_two_logins_before_retry_share_one_shop(leftover, db):  # 두 기기에서 함께 돌아온다
    from concurrent.futures import ThreadPoolExecutor  # 동시에 실행한다
    from threading import Barrier  # 함께 출발시킨다

    from app.auth.session import log_in  # 실제 로그인 함수
    from app.db import SessionLocal  # 따로 연결한다

    start = Barrier(6)  # 여섯 기기가 모이면 출발한다

    def enter(_):  # 기기마다 다른 연결을 쓴다
        with SessionLocal() as other:
            start.wait()
            return log_in(other, 1)

    with ThreadPoolExecutor(6) as pool:
        assert len(set(pool.map(enter, range(6)))) == 6  # 모두 로그인한다
    db.expire_all()  # 저장된 결과
    assert len(db.scalars(select(Membership)).all()) == 1  # 가게는 하나만 생긴다


def test_login_during_unlink_starts_over(leftover, monkeypatch):  # 끊는 순간에 겹친 로그인
    from concurrent.futures import ThreadPoolExecutor  # 동시에 실행한다
    from concurrent.futures import TimeoutError as Waiting  # 아직 기다리는 중

    from app import jobs  # 매일 일
    from app.auth import kakao  # 가짜 연결 끊기
    from app.auth.session import log_in  # 실제 로그인 함수
    from app.db import SessionLocal  # 따로 연결한다

    def enter():  # 다른 연결에서 로그인한다
        with SessionLocal() as other:
            return log_in(other, 1)

    with ThreadPoolExecutor() as pool:
        logins = []  # 겹친 로그인

        def slow(_):  # 카카오가 답하는 동안 로그인이 들어온다
            logins.append(pool.submit(enter))
            with pytest.raises(Waiting):  # 연결 끊기가 끝나기를 기다린다
                logins[0].result(timeout=0.5)

        monkeypatch.setattr(kakao, "unlink", slow)
        assert "못 끊은" not in jobs.run()  # 끊기는 끝난다
        with pytest.raises(kakao.KakaoError):  # 연결이 사라진 채로 들어오지 않고 다시 로그인하게 한다
            logins[0].result(timeout=5)


def test_overlapping_unlink_calls_kakao_once(leftover, db, monkeypatch):  # 두 실행이 겹친다
    from app import jobs  # 매일 일
    from app.auth import kakao  # 가짜 연결 끊기

    calls = []  # 끊은 회원번호

    def slow(member):  # 끊는 도중에 다른 실행이 시작된다
        calls.append(member)
        if len(calls) == 1:  # 한 번만 겹치게 한다
            jobs.run()  # 잠긴 사람은 건너뛴다

    monkeypatch.setattr(kakao, "unlink", slow)
    jobs.run()
    assert calls == [1]  # 카카오에는 한 번만 묻는다


def test_dev_user_is_deleted_without_kakao(open_shop, set_day, db, monkeypatch):  # 시험용 로그인
    from app import jobs  # 매일 일
    from app.auth import kakao  # 가짜 연결 끊기
    from app.auth.router import DEV_KAKAO_ID  # 카카오에 없는 번호

    calls = []  # 끊은 회원번호
    monkeypatch.setattr(kakao, "unlink", calls.append)
    open_shop(DEV_KAKAO_ID).post("/api/account/leave")  # 탈퇴한다
    set_day(30)  # 삭제 날짜
    jobs.run()
    assert calls == []  # 카카오에 묻지 않는다
    assert db.scalar(select(User.id)) is None  # 사용자는 지운다
