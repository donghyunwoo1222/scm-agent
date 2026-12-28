"""휴대폰 알림 시험 주소의 테스트. 실제 푸시 서버로는 아무것도 보내지 않는다."""

import asyncio  # 기다렸다 보내는 함수를 돌리는 도구
import base64  # 키를 글자로 바꾸는 도구
import logging  # 기록 단계 이름
import secrets  # 무작위 값을 만드는 도구
import time  # 잠깐 기다리는 도구

import pytest  # 테스트 도구
import requests  # 알림을 보낼 때 쓰는 도구
from cryptography.hazmat.primitives.asymmetric import ec  # 휴대폰 역할의 키를 만드는 도구
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat  # 키의 모양
from fastapi import FastAPI
from fastapi.testclient import TestClient  # 서버를 띄우지 않고 요청하는 도구

from app.config import settings  # 앱 설정

ORIGIN = {"Origin": settings.app_origin}  # 우리 화면에서 보낸 것처럼 붙이는 표시
SECRET_PATH = "secret-device-token"  # 기록에 남으면 안 되는 구독 주소 끝부분


def b64(raw: bytes) -> str:
    """브라우저가 보내는 것과 같은 모양의 글자로 바꾼다."""
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def subscription(endpoint: str = f"https://fcm.googleapis.com/fcm/send/{SECRET_PATH}") -> dict:
    """휴대폰이 보내는 구독 정보를 만든다."""
    phone = ec.generate_private_key(ec.SECP256R1()).public_key()  # 휴대폰의 공개 키
    point = phone.public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)  # 글자로 바꿀 모양
    keys = {"p256dh": b64(point), "auth": b64(secrets.token_bytes(16))}
    return {"endpoint": endpoint, "expirationTime": None, "keys": keys}  # 브라우저와 같은 모양


@pytest.fixture(scope="module")
def push_test():
    """시험용 키를 넣은 뒤에 시험할 파일을 불러온다."""
    settings.vapid_private_key = secrets.token_urlsafe(32)  # README의 명령과 같은 방법으로 만든다
    settings.vapid_subject = "mailto:test@example.com"  # 예시 연락처
    from app import push_test as module  # 키를 넣은 뒤에 불러와야 한다

    return module


@pytest.fixture
def push_client(push_test):
    """알림 시험을 켠 서버."""
    app = FastAPI()  # 진짜 서버는 꺼진 채로 두고 따로 만든다
    app.include_router(push_test.router)  # 시험 주소만 넣는다
    with TestClient(app) as client:  # 끝나면 기다리던 알림도 취소된다
        yield client


@pytest.fixture
def push_server(monkeypatch):
    """푸시 서버인 척한다. 받은 요청을 모으고 정해 둔 답을 준다."""
    calls = []  # 받은 요청들
    reply = requests.Response()  # 돌려줄 답
    reply.status_code = 201  # 처음에는 성공으로 답한다
    reply._content = b""  # 답의 내용은 비운다

    def fake_send(self, request, **kwargs):
        """실제 연결 대신 불리는 함수."""
        calls.append(request)
        reply.request, reply.url = request, request.url  # requests가 기대하는 칸을 채운다
        return reply

    monkeypatch.setattr(requests.adapters.HTTPAdapter, "send", fake_send)  # 네트워크 바로 앞을 막는다
    return calls, reply


def test_off_by_default(client):
    """따로 켜지 않으면 주소가 없는 것처럼 404다."""
    assert client.get("/api/push-test/state").status_code == 404
    response = client.post("/api/push-test/send", json=subscription(), headers=ORIGIN)
    assert response.status_code == 404
    assert client.post("/api/push-test/send", content="깨진 자료").status_code == 404


def test_state_sets_cookie_once(push_client, push_test):
    """처음에는 쿠키를 넣고, 다음부터는 남아 있다고 알려 준다."""
    first = push_client.get("/api/push-test/state")
    assert first.json() == {"public_key": push_test.public_key, "had_cookie": False}
    assert "HttpOnly" in first.headers["set-cookie"]  # 화면 코드가 읽지 못해야 한다
    assert first.headers["cache-control"] == "no-store"  # 중간에 저장되면 안 된다
    second = push_client.get("/api/push-test/state")
    assert second.json()["had_cookie"] is True
    assert "set-cookie" not in second.headers  # 다시 넣지 않는다


def test_cookie_is_secure_on_https(push_client, monkeypatch):
    """https 주소로 열면 쿠키도 https로만 오간다."""
    monkeypatch.setattr(settings, "app_origin", "https://app.example")
    assert "Secure" in push_client.get("/api/push-test/state").headers["set-cookie"]


@pytest.mark.parametrize(
    "endpoint",
    [
        "https://fcm.googleapis.com/fcm/send/abc:def",  # 크롬
        "https://web.push.apple.com/QAbc_-123",  # 아이폰
        "https://updates.push.services.mozilla.com/wpush/v2/abc",  # 파이어폭스
        "https://db5.notify.windows.com/w/?token=a%2bb",  # 엣지
    ],
)
def test_known_push_servers_pass(push_test, endpoint):
    """실제 브라우저가 주는 모양의 주소는 받는다."""
    assert push_test.PUSH_ADDRESS.fullmatch(endpoint)


@pytest.mark.parametrize(
    "endpoint",
    [
        "https://evil.test/a",  # 모르는 서버
        "http://fcm.googleapis.com/a",  # 암호화하지 않은 연결
        "https://fcm.googleapis.com.evil.test/a",  # 뒤에 붙여 꾸민 이름
        "https://evilfcm.googleapis.com/a",  # 앞에 붙여 꾸민 이름
        "https://evilpush.apple.com/a",  # 점 없이 붙인 이름
        "https://user@evil.test/a",  # 아이디처럼 꾸민 주소
        "https://fcm.googleapis.com@evil.test/a",  # 허용한 이름을 아이디 자리에 넣은 주소
        "https://evil.test\\.push.apple.com/a",  # 도구마다 다르게 읽는 글자
        "https://evil.test/.push.apple.com/a",  # 허용한 이름을 뒷부분에 넣은 주소
        "https://evil.test#.push.apple.com/a",  # 위와 같음
        "https://fcm.googleapis.com:8443/a",  # 다른 포트
        "https://127.0.0.1/a",  # 우리 서버 자신
        "https://fcm.googleapis.com/a\nb",  # 줄바꿈
        "",  # 빈 값
    ],
)
def test_other_addresses_are_rejected(push_client, push_server, endpoint):
    """허용하지 않은 주소는 400이고 아무것도 보내지 않는다."""
    body = subscription(endpoint)
    response = push_client.post("/api/push-test/send", json=body, headers=ORIGIN)
    assert response.status_code == 400
    assert push_server[0] == []


@pytest.mark.parametrize("headers", [{}, {"Origin": "https://evil.test"}, {"Origin": "null"}])
def test_other_origin_is_rejected(push_client, push_server, headers):
    """우리 화면에서 보낸 요청이 아니면 403이다."""
    response = push_client.post("/api/push-test/send", json=subscription(), headers=headers)
    assert response.status_code == 403
    assert push_server[0] == []


def test_send_reaches_push_server(push_client, push_test, push_server, monkeypatch):
    """받은 뒤에 암호화한 알림을 푸시 서버로 한 번 보낸다."""
    monkeypatch.setattr(push_test, "DELAY_SECONDS", 0)  # 기다리지 않는다
    response = push_client.post("/api/push-test/send", json=subscription(), headers=ORIGIN)
    assert response.status_code == 202
    deadline = time.monotonic() + 5  # 길어도 5초만 기다린다
    while push_test.waiting and time.monotonic() < deadline:
        time.sleep(0.01)
    assert not push_test.waiting  # 끝나면 자리를 비운다
    calls, _ = push_server
    assert len(calls) == 1
    assert calls[0].headers["content-encoding"] == "aes128gcm"  # 암호화했다
    assert "시험".encode() not in calls[0].body  # 내용이 그대로 보이면 안 된다


def test_too_many_waiting(push_client, push_test, push_server):
    """20개까지만 기다리게 하고 21번째는 429다."""
    codes = [
        push_client.post("/api/push-test/send", json=subscription(), headers=ORIGIN).status_code
        for _ in range(21)
    ]
    assert codes == [202] * 20 + [429]


@pytest.mark.parametrize("status", [201, 302, 410])
def test_log_has_result_but_no_secrets(push_test, push_server, monkeypatch, caplog, status):
    """결과 번호는 기록하고 주소와 키는 남기지 않는다. 넘겨주는 주소로도 가지 않는다."""
    caplog.set_level(logging.DEBUG)  # 가장 자세한 기록까지 본다
    monkeypatch.setattr(push_test, "DELAY_SECONDS", 0)  # 기다리지 않는다
    calls, reply = push_server
    reply.status_code = status
    reply.headers["Location"] = "https://evil.test/"  # 302일 때 다른 곳으로 보내려 한다
    reply._content = SECRET_PATH.encode()  # 답에 주소가 섞여 와도 기록하지 않아야 한다
    body = subscription()
    asyncio.run(push_test.deliver_later(push_test.Subscription(**body)))
    assert len(calls) == 1  # 302여도 한 번만 보낸다
    assert str(status) in caplog.text
    for secret in (SECRET_PATH, body["keys"]["p256dh"], body["keys"]["auth"]):
        assert secret not in caplog.text


def test_connection_error_hides_address(push_test, monkeypatch, caplog):
    """연결이 안 되면 오류 종류만 남긴다. 오류 글에는 구독 주소가 들어 있다."""

    def broken(self, request, **kwargs):
        """연결하지 못한 것처럼 군다."""
        raise requests.ConnectionError(f"{request.url}에 연결하지 못함")

    monkeypatch.setattr(requests.adapters.HTTPAdapter, "send", broken)
    push_test.deliver(push_test.Subscription(**subscription()))
    assert "ConnectionError" in caplog.text
    assert SECRET_PATH not in caplog.text
