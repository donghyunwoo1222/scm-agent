"""로그인, 로그아웃, Origin 확인의 테스트. 카카오에는 실제로 묻지 않는다."""

import logging  # 기록 확인
import os  # 환경 변수
import subprocess  # 서버를 따로 켜 보는 도구
import sys  # 지금 쓰는 파이썬
from concurrent.futures import ThreadPoolExecutor  # 동시에 실행하는 도구
from datetime import timedelta  # 시간의 길이
from threading import Barrier  # 함께 출발시키는 도구
from urllib.parse import parse_qs, urlsplit  # 주소를 나누는 도구

import httpx2  # 가짜 카카오 답을 만드는 도구
import pytest  # 테스트 도구
from fastapi.testclient import TestClient  # 가짜 요청 도구
from sqlalchemy import func, select  # 개수 세기, 찾기

from app import clock, legal_text  # 지금 시각, 약관의 글
from app.auth import kakao  # 카카오에 묻는 일
from app.auth.router import STATE_COOKIE  # 카카오에 다녀오는 쿠키 이름
from app.auth.session import SESSION_COOKIE, log_in, token_hash  # 로그인 함수
from app.config import Settings, settings  # 설정
from app.db import SessionLocal  # DB 작업 단위를 만드는 틀
from app.main import app  # 시험할 서버
from app.models import LoginSession, Membership, User, Workspace  # 로그인에 쓰는 표

START = "/api/auth/kakao/start"  # 카카오로 보내는 주소
CALLBACK = "/api/auth/kakao/callback"  # 카카오에서 돌아오는 주소


@pytest.fixture
def kakao_keys(monkeypatch):
    """카카오 개발자 앱이 있는 것처럼 가짜 값을 넣는다."""
    monkeypatch.setattr(settings, "kakao_rest_api_key", "test-key")
    monkeypatch.setattr(settings, "kakao_client_secret", "test-secret")
    monkeypatch.setattr(settings, "kakao_redirect_uri", f"http://localhost:3010{CALLBACK}")


@pytest.fixture
def member(monkeypatch, kakao_keys):
    """카카오가 늘 회원번호 77을 알려 주는 것으로 바꾼다."""
    monkeypatch.setattr(kakao, "fetch_member_id", lambda code: 77)


def start(client) -> str:
    """로그인을 시작하고 state 값을 돌려준다."""
    response = client.get(START, follow_redirects=False)  # 카카오로 따라가지 않는다
    assert response.status_code == 303
    return parse_qs(urlsplit(response.headers["location"]).query)["state"][0]


def finish(client, state: str):
    """카카오에서 돌아온 것처럼 부른다."""
    return client.get(CALLBACK, params={"code": "c", "state": state}, follow_redirects=False)


def test_kakao_not_ready(client, monkeypatch):
    """키가 없으면 카카오로 보내지 않고 준비 중이라고 답한다."""
    monkeypatch.setattr(settings, "kakao_rest_api_key", "")
    response = client.get(START, follow_redirects=False)
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "KAKAO_NOT_READY"


def test_kakao_start_asks_only_what_is_needed(client, kakao_keys):
    """카카오 주소에 비밀 값이 없고, 이메일 같은 추가 정보를 요구하지 않는다."""
    response = client.get(START, follow_redirects=False)
    url = urlsplit(response.headers["location"])
    query = parse_qs(url.query)
    assert f"{url.scheme}://{url.netloc}{url.path}" == kakao.AUTHORIZE_URL
    assert set(query) == {"client_id", "redirect_uri", "response_type", "state"}  # scope가 없다
    assert query["response_type"] == ["code"]
    assert "test-secret" not in response.headers["location"]


def test_kakao_login_flow(client, member, db):
    """카카오로 처음 로그인하면 빈 사업장이 생기고 /api/me가 열린다."""
    response = finish(client, start(client))
    assert response.status_code == 303
    assert response.headers["location"] == "/"
    cookie = next(c for c in response.headers.get_list("set-cookie") if SESSION_COOKIE in c)
    for part in ("HttpOnly", "SameSite=lax", "Path=/", "Max-Age=2592000"):  # 30일
        assert part in cookie
    assert "Secure" not in cookie  # 내 컴퓨터는 https가 아니다
    me = client.get("/api/me")
    assert me.status_code == 200
    assert me.headers["cache-control"] == "no-store"
    shown = me.json()
    assert len(shown.pop("account_key")) == 16  # 번호가 아니라 뜻 없는 글자다
    assert shown == {
        "today": clock.seoul_today().isoformat(),
        "workspace": {
            "name": None,
            "safety_days": None,
            "span_days": None,
            "lead_days": None,
            "count_weekends": None,
            "delivers_weekend": None,
        },
        "setup_done": False,
        "withdrawal": None,  # 사용 중이면 복구할 자료가 없다
        "needs_terms": False,  # 약관을 공개하기 전에는 묻지 않는다
        "notify": {"on": None, "hour": 9, "public_key": None, "devices": 0},  # 아직 안 물었다
    }
    # DB에는 쿠키 값이 아니라 지문만 있다
    token = client.cookies[SESSION_COOKIE]
    assert db.scalars(select(LoginSession.token_hash)).all() == [token_hash(token)]
    assert token != token_hash(token)
    # 걸리는 날을 답하면 첫 설정을 마친 것이다
    workspace = db.scalars(select(Workspace)).one()
    workspace.name, workspace.lead_days = "예시 가게", 5
    db.commit()
    assert client.get("/api/me").json()["setup_done"] is True


def test_cookie_is_secure_in_production(client, member, monkeypatch):
    """배포에서는 https로만 쿠키를 보낸다."""
    state = start(client)
    monkeypatch.setattr(settings, "app_env", "production")
    response = finish(client, state)
    cookie = next(c for c in response.headers.get_list("set-cookie") if SESSION_COOKIE in c)
    assert "Secure" in cookie


def test_kakao_state_mismatch(client, member, db):
    """시작할 때 준 값과 다르거나 시작한 적이 없으면 로그인시키지 않는다."""
    state = start(client)
    for bad in (state + "x", "", "한글"):  # 다른 값, 빈 값, 영문이 아닌 값
        client.cookies.set(STATE_COOKIE, state, domain="testserver.local", path="/api/auth/kakao")
        assert finish(client, bad).headers["location"] == "/?login=failed"
    fresh = TestClient(app)  # 시작하지 않은 다른 브라우저
    assert finish(fresh, state).headers["location"] == "/?login=failed"
    assert client.get("/api/me").status_code == 401
    assert db.scalar(select(func.count()).select_from(User)) == 0


def test_kakao_state_used_once(client, member, db):
    """한 번 쓴 주소를 다시 열면 거절한다."""
    state = start(client)
    assert finish(client, state).headers["location"] == "/"
    assert finish(client, state).headers["location"] == "/?login=failed"
    assert db.scalar(select(func.count()).select_from(LoginSession)) == 1


def test_kakao_cancelled(client, member):
    """카카오 화면에서 그만두면 첫 화면으로 돌아온다."""
    state = start(client)
    response = client.get(
        CALLBACK, params={"error": "access_denied", "state": state}, follow_redirects=False
    )
    assert response.headers["location"] == "/?login=cancelled"
    assert client.get("/api/me").status_code == 401


def fake_kakao(monkeypatch, answer):
    """진짜 카카오 대신 answer가 답하게 한다."""
    real = httpx2.Client  # 원래 도구
    monkeypatch.setattr(
        kakao.httpx2, "Client", lambda **kw: real(transport=httpx2.MockTransport(answer), **kw)
    )


def test_fetch_member_id(monkeypatch, kakao_keys):
    """문서대로 코드를 토큰으로 바꾸고 회원번호만 받는다."""
    asked = []  # 카카오에 보낸 요청들

    def answer(request):
        asked.append((request.method, str(request.url)))
        if str(request.url) == kakao.TOKEN_URL:
            form = parse_qs(request.content.decode())
            assert form == {
                "grant_type": ["authorization_code"],
                "client_id": ["test-key"],
                "client_secret": ["test-secret"],
                "redirect_uri": [f"http://localhost:3010{CALLBACK}"],
                "code": ["one-time"],
            }
            return httpx2.Response(200, json={"access_token": "secret-token"})
        assert request.headers["authorization"] == "Bearer secret-token"
        return httpx2.Response(200, json={"id": 123456789, "expires_in": 100, "app_id": 1})

    fake_kakao(monkeypatch, answer)
    assert kakao.fetch_member_id("one-time") == 123456789
    assert asked == [("POST", kakao.TOKEN_URL), ("GET", kakao.TOKEN_INFO_URL)]


@pytest.mark.parametrize(
    "answer",
    [
        httpx2.Response(401, json={"error": "invalid_client"}),  # 카카오가 거절함
        httpx2.Response(200, json={}),  # 토큰이 없음
        httpx2.Response(200, text="<html>"),  # 모르는 모양
        httpx2.ConnectError("secret-token"),  # 연결이 안 됨
    ],
)
def test_kakao_failure_is_quiet(client, monkeypatch, kakao_keys, caplog, answer):
    """카카오가 실패해도 서버 오류가 나지 않고, 비밀 값이 기록에 남지 않는다."""

    def reply(request):
        if isinstance(answer, Exception):
            raise answer
        return answer

    state = start(client)
    fake_kakao(monkeypatch, reply)
    with caplog.at_level(logging.DEBUG):
        response = finish(client, state)
    assert response.headers["location"] == "/?login=failed"
    assert "카카오 로그인 실패" in caplog.text
    ours = [r.getMessage() for r in caplog.records if r.name.startswith("app")]  # 우리 앱의 기록
    assert not any(word in line for line in ours for word in ("secret", "test-key", state))


def test_first_login_twice_at_once(clean, db):
    """첫 로그인이 동시에 두 번 와도 사용자와 사업장은 하나다."""
    for kakao_id in range(1, 11):  # 우연히 통과하지 않게 열 번 해 본다
        gate = Barrier(2)  # 둘이 모이면 함께 출발한다

        def attempt(_, gate=gate, kakao_id=kakao_id):
            with SessionLocal() as session:
                gate.wait()
                return log_in(session, kakao_id)

        with ThreadPoolExecutor(2) as pool:
            assert len(set(pool.map(attempt, range(2)))) == 2  # 로그인은 둘 다 된다
    for table in (User, Workspace, Membership):
        assert db.scalar(select(func.count()).select_from(table)) == 10


def test_login_required(client):
    """로그인하지 않았거나 모르는 쿠키면 막힌다."""
    assert client.get("/api/me").status_code == 401
    client.cookies.set(SESSION_COOKIE, "made-up")
    response = client.get("/api/me")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "LOGIN_REQUIRED"
    assert response.headers["cache-control"] == "no-store"


def test_logout_kills_old_cookie(client, login):
    """로그아웃하면 복사해 둔 예전 쿠키로도 들어갈 수 없다."""
    _, token = login(1)
    _, other = login(1)  # 같은 사람의 다른 기기
    client.cookies.set(SESSION_COOKIE, token)
    assert client.get("/api/me").status_code == 200
    response = client.post("/api/auth/logout")
    assert response.status_code == 204
    assert f'{SESSION_COOKIE}=""' in response.headers["set-cookie"]  # 브라우저 쿠키도 지운다
    old = TestClient(app, cookies={SESSION_COOKIE: token})  # 복사해 둔 쿠키
    assert old.get("/api/me").status_code == 401
    phone = TestClient(app, cookies={SESSION_COOKIE: other})  # 다른 기기는 그대로다
    assert phone.get("/api/me").status_code == 200


def test_legal_needs_every_value(client, monkeypatch, terms):
    """두 글은 로그인 없이 읽고, 글이나 값이 하나라도 비면 모두 숨긴다."""
    assert client.get("/api/legal").json()["legal"] == {  # 빈칸을 모두 채운다
        "privacy": "service_name privacy_officer privacy_contact",
        "terms": "2027년 1월 31일 operator support_contact aws_entity aws_contact",
        "version": 1,
    }
    missing = [(settings, n, " ") for n in Settings.model_fields if n.startswith("legal_")]
    missing = [(where, n, None if n == "legal_effective_on" else v) for where, n, v in missing]
    assert len(missing) == 8  # 환경 변수 여덟 개를 모두 본다
    missing += [(legal_text, "PRIVACY", ""), (legal_text, "TERMS", ""), (legal_text, "TERMS", "{OTHER}")]
    for where, name, value in missing:
        with monkeypatch.context() as one:  # 하나만 비우고 되돌린다
            one.setattr(where, name, value)
            assert client.get("/api/legal").json() == {"legal": None}, name


def test_session_expires_after_30_days(client, login, monkeypatch):
    """30일이 지나면 다시 로그인해야 한다."""
    _, token = login(1)
    client.cookies.set(SESSION_COOKIE, token)
    real = clock.now()
    monkeypatch.setattr(clock, "now", lambda: real + timedelta(days=30, seconds=-60))
    assert client.get("/api/me").status_code == 200
    monkeypatch.setattr(clock, "now", lambda: real + timedelta(days=30))
    assert client.get("/api/me").status_code == 401


def test_dev_login(client, monkeypatch, db):
    """켜 두었을 때만 있고, 여러 번 들어가도 같은 사업장이다."""
    assert client.post("/api/auth/dev-login").status_code == 404  # 기본은 꺼짐
    monkeypatch.setattr(settings, "dev_login_enabled", True)
    for _ in range(2):
        response = client.post("/api/auth/dev-login")
        assert response.status_code == 204
        assert response.headers["cache-control"] == "no-store"
        assert client.get("/api/me").status_code == 200
    assert db.scalar(select(func.count()).select_from(Workspace)) == 1
    monkeypatch.setattr(settings, "app_env", "production")  # 배포라면 켜져 있어도 없다
    assert (
        client.post("/api/auth/dev-login", headers={"Origin": settings.app_origin}).status_code
        == 404
    )


@pytest.mark.parametrize(
    "origin", [None, "null", "https://evil.example", "http://localhost:3010.evil.example"]
)
def test_bad_origin(client, login, origin):
    """다른 사이트에서 왔거나 어디서 왔는지 모르는 저장 요청은 막는다."""
    _, token = login(1)
    outside = TestClient(app, cookies={SESSION_COOKIE: token})  # Origin을 붙이지 않는 도구
    headers = {"Origin": origin} if origin else {}
    response = outside.post("/api/auth/logout", headers=headers)
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "BAD_ORIGIN"
    assert outside.get("/api/me").status_code == 200  # 로그아웃되지 않았다


def test_local_origins():
    """개발에서는 127.0.0.1도 받고, 배포에서는 정한 주소만 받는다."""
    dev = Settings(app_env="development", app_origin="http://localhost:3010", database_url="x")
    assert dev.allowed_origins == {"http://localhost:3010", "http://127.0.0.1:3010"}
    live = Settings(app_env="production", app_origin="https://shop.example", database_url="x")
    assert live.allowed_origins == {"https://shop.example"}


@pytest.mark.parametrize(
    ("change", "starts"),
    [
        ({}, True),  # 올바른 배포 설정
        ({"DEV_LOGIN_ENABLED": "true"}, False),  # 시험용 로그인이 켜져 있음
        ({"APP_ORIGIN": "http://shop.example"}, False),  # https가 아님
        ({"APP_ORIGIN": "https://shop.example/"}, False),  # 끝에 /가 있어 모든 저장이 막힘
        ({"APP_ORIGIN": ""}, False),  # 빠뜨림
        ({"APP_ENV": "", "DEV_LOGIN_ENABLED": "true"}, False),  # 환경을 비우면 배포로 본다
        ({"APP_ENV": "development", "DEV_LOGIN_ENABLED": "true"}, False),  # 개발이어도 https로 열었다
    ],
)
def test_production_start(change, starts):
    """배포 설정이 위험하면 서버가 시작하지 않고, 그 오류에 비밀번호가 찍히지 않는다."""
    env = {
        **os.environ,
        "APP_ENV": "production",
        "APP_ORIGIN": "https://shop.example",
        "DEV_LOGIN_ENABLED": "false",
        "DATABASE_URL": "postgresql+psycopg://scm:hidden_pw@127.0.0.1:1/none",
        "KAKAO_CLIENT_SECRET": "hidden_secret",
        "PYTHONUTF8": "1",
        **change,
    }
    done = subprocess.run(
        [sys.executable, "-c", "import app.main"],
        env=env,
        capture_output=True,
        encoding="utf-8",
        check=False,  # 실패하는지 보는 시험이라 오류로 멈추지 않는다
    )  # 서버가 시작할 때처럼 앱을 불러온다
    assert (done.returncode == 0) is starts, done.stderr
    assert "hidden" not in done.stderr


def test_unlink_request(monkeypatch):
    """문서대로 어드민 키와 회원번호를 보내고, 5초까지만 기다린다."""
    asked = []  # 카카오에 보낸 요청들

    def answer(request):
        asked.append(request)
        return httpx2.Response(200, json={"id": 77})

    monkeypatch.setattr(settings, "kakao_admin_key", "admin-secret")
    fake_kakao(monkeypatch, answer)
    kakao.unlink(77)  # 오류가 나지 않으면 성공이다
    (request,) = asked
    assert (request.method, str(request.url)) == ("POST", kakao.UNLINK_URL)
    assert request.headers["authorization"] == "KakaoAK admin-secret"
    assert parse_qs(request.content.decode()) == {"target_id_type": ["user_id"], "target_id": ["77"]}
    assert set(request.extensions["timeout"].values()) == {5}


def test_unlink_already_done(monkeypatch):
    """이미 끊긴 사람(-101)은 성공으로 본다."""
    monkeypatch.setattr(settings, "kakao_admin_key", "admin-secret")
    fake_kakao(monkeypatch, lambda request: httpx2.Response(400, json={"code": -101, "msg": "x"}))
    kakao.unlink(77)


@pytest.mark.parametrize(
    "answer",
    [
        httpx2.Response(401, json={"code": -401, "msg": "admin-secret 77"}),  # 키나 IP가 틀림
        httpx2.Response(400, json={"code": -1}),  # 카카오 안의 잠깐 장애. 400으로 온다
        httpx2.Response(503, text="<html>"),  # 모르는 모양
        httpx2.Response(500, json=[]),  # 묶음이 아닌 답
        httpx2.ReadTimeout("admin-secret 77"),  # 답이 늦음
    ],
)
def test_unlink_failure_is_quiet(monkeypatch, caplog, answer):
    """실패를 알리되 키와 회원번호는 기록하지 않는다."""

    def reply(request):
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(settings, "kakao_admin_key", "admin-secret")
    fake_kakao(monkeypatch, reply)
    with pytest.raises(kakao.KakaoError):
        kakao.unlink(77)
    ours = [r.getMessage() for r in caplog.records if r.name == kakao.__name__]
    assert len(ours) == 1 and "연결 끊기 실패" in ours[0]
    assert "admin-secret" not in caplog.text and "77" not in ours[0]


def test_unlink_without_key(monkeypatch, caplog):
    """키가 없으면 카카오에 묻지 않고 실패로 남긴다."""
    monkeypatch.setattr(settings, "kakao_admin_key", "")
    fake_kakao(monkeypatch, lambda request: pytest.fail("카카오에 물으면 안 된다"))
    with pytest.raises(kakao.KakaoError):
        kakao.unlink(77)
    assert "KAKAO_ADMIN_KEY" in caplog.text
