"""웹 푸시(앱을 닫아도 뜨는 알림)를 보내는 곳. 매일 알림과 알림 시험이 함께 쓴다."""

import json  # 알림 내용을 글자로 바꾸는 도구
import re  # 글자 모양을 검사하는 도구
from functools import lru_cache  # 한 번 구한 답을 기억하는 도구

import requests  # pywebpush가 알림을 보낼 때 쓰는 도구
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat  # 키의 모양
from py_vapid import Vapid  # 우리가 보낸 알림이라고 증명하는 키
from py_vapid.utils import b64urlencode  # 키를 주소에 써도 되는 글자로 바꾸는 함수
from pydantic import BaseModel, Field  # 받은 자료의 모양을 검사하는 도구
from pywebpush import WebPushException, webpush  # 알림을 암호화해 보내는 함수

from app.config import settings  # 환경 변수에서 읽은 설정

# 알려진 푸시 서버만 허용한다. 아무 주소나 받으면 우리 서버가 남의 서버를 부르는 데 쓰인다.
# 주소를 나눠 읽으면 도구마다 다르게 읽을 수 있어서 처음부터 끝까지 모양으로 검사한다
PUSH_ADDRESS = re.compile(
    r"https://"  # 암호화한 연결만
    r"(fcm\.googleapis\.com"  # 크롬
    r"|updates\.push\.services\.mozilla\.com"  # 파이어폭스
    r"|([a-z0-9-]+\.)+(push\.apple\.com|notify\.windows\.com))"  # 아이폰과 사파리, 엣지
    r"/[\x21-\x7e]+"  # 바로 /가 와야 한다. 그래서 @, 포트, 비슷하게 꾸민 이름이 끼지 못한다
)


KEY_TEXT = r"^[A-Za-z0-9_=-]+$"  # 주소에 써도 되는 글자(base64url)만 받는다


class Keys(BaseModel):
    """알림 내용을 그 휴대폰만 읽게 암호화하는 키."""

    p256dh: str = Field(max_length=200, pattern=KEY_TEXT)  # 휴대폰의 공개 키
    auth: str = Field(max_length=200, pattern=KEY_TEXT)  # 휴대폰과 나눠 갖는 비밀 값


class Subscription(BaseModel):
    """구독 정보: 브라우저가 알려 준, 알림을 받을 곳."""

    endpoint: str = Field(max_length=2000)  # 알림을 보낼 푸시 서버 주소
    keys: Keys  # 암호화 키


@lru_cache  # 요청마다 다시 읽지 않는다
def read_key(private_key: str, subject: str) -> tuple[Vapid, str]:
    """비밀 키와 공개 키. 키나 연락처가 틀리면 여기에서 오류가 난다."""
    vapid = Vapid.from_string(private_key)
    vapid.sign({"sub": subject, "aud": "https://fcm.googleapis.com"})  # 한 번 써 본다
    point = vapid.public_key.public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
    return vapid, b64urlencode(point)


def public_key() -> str | None:
    """브라우저가 알림을 신청할 때 쓰는 공개 키. 비밀 키를 안 적었으면 None이고 알림은 꺼진다."""
    if not settings.vapid_private_key:
        return None
    return read_key(settings.vapid_private_key, settings.vapid_subject)[1]


class NoRedirectSession(requests.Session):
    """다른 주소로 넘기는 응답을 따라가지 않는다. 허용한 주소를 벗어나지 않게 하려는 것이다."""

    def post(self, url, **kwargs):
        """pywebpush가 부르는 보내기 함수."""
        return super().post(url, allow_redirects=False, **kwargs)


def send_push(subscription: dict, text: str, ttl: int) -> tuple[bool, int | str]:
    """알림을 한 번 보내고 (받았는지, 답 번호나 오류 종류)를 준다. 구독 주소와 키는 주지 않는다.

    text는 잠금 화면에 보이므로 상품명, 금액, 거래처명을 넣지 않는다.
    """
    try:
        with NoRedirectSession() as session:  # 보낸 뒤 연결을 닫는다
            response = webpush(
                subscription,  # 받을 곳
                json.dumps({"title": "발주 에이전트", "body": text}),
                # 우리가 보냈다는 증명
                vapid_private_key=read_key(settings.vapid_private_key, settings.vapid_subject)[0],
                vapid_claims={"sub": settings.vapid_subject},  # 연락처
                ttl=ttl,  # 휴대폰이 꺼져 있으면 이만큼(초) 맡아 달라고 한다
                timeout=10,  # 답이 없으면 10초 뒤 포기한다
                requests_session=session,  # 위에서 만든 연결을 쓴다
            )
        return True, response.status_code
    except WebPushException as error:  # 푸시 서버가 거절했을 때
        return False, error.response.status_code if error.response is not None else "응답 없음"
    except Exception as error:  # noqa: BLE001 - 오류 글에 구독 주소가 들어 있어 종류만 남긴다
        return False, type(error).__name__
