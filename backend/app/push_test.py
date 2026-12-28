"""휴대폰 알림 시험(2번 이슈). PUSH_TEST_ENABLED를 켰을 때만 main.py가 불러온다."""

import asyncio  # 기다리는 동안 다른 요청을 막지 않게 하는 도구
import json  # 알림 내용을 글자로 바꾸는 도구
import logging  # 서버 기록을 남기는 도구
import re  # 글자 모양을 검사하는 도구
from typing import Annotated  # 타입에 설명을 덧붙이는 도구

import requests  # pywebpush가 알림을 보낼 때 쓰는 도구
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat  # 키의 모양
from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response
from py_vapid import Vapid  # 우리가 보낸 알림이라고 증명하는 키
from py_vapid.utils import b64urlencode  # 키를 주소에 써도 되는 글자로 바꾸는 함수
from pydantic import BaseModel, Field  # 받은 자료의 모양을 검사하는 도구
from pywebpush import WebPushException, webpush  # 알림을 암호화해 보내는 함수

from app.config import settings  # 환경 변수에서 읽은 설정

# 앱 기록은 따로 설정하지 않으면 성공 기록이 안 보인다. 이미 켜져 있는 uvicorn 기록에 함께 남긴다
logger = logging.getLogger("uvicorn.error")
router = APIRouter(prefix="/api/push-test")  # 아래 주소는 모두 이렇게 시작한다

DELAY_SECONDS = 10  # 사용자가 앱을 닫을 시간
MAX_WAITING = 20  # 같은 때에 기다릴 수 있는 알림 수
COOKIE = "push_test"  # 시험용 쿠키 이름

# 알려진 푸시 서버만 허용한다. 아무 주소나 받으면 우리 서버가 남의 서버를 부르는 데 쓰인다.
# 주소를 나눠 읽으면 도구마다 다르게 읽을 수 있어서 처음부터 끝까지 모양으로 검사한다
PUSH_ADDRESS = re.compile(
    r"https://"  # 암호화한 연결만
    r"(fcm\.googleapis\.com"  # 크롬
    r"|updates\.push\.services\.mozilla\.com"  # 파이어폭스
    r"|([a-z0-9-]+\.)+(push\.apple\.com|notify\.windows\.com))"  # 아이폰과 사파리, 엣지
    r"/[\x21-\x7e]+"  # 바로 /가 와야 한다. 그래서 @, 포트, 비슷하게 꾸민 이름이 끼지 못한다
)

# 키나 연락처가 없거나 틀리면 여기에서 멈춰 서버가 켜지지 않는다. 알림이 안 온 뒤에 찾는 것보다 낫다
vapid = Vapid.from_string(settings.vapid_private_key)
vapid.sign({"sub": settings.vapid_subject, "aud": "https://fcm.googleapis.com"})
# 브라우저가 알림을 신청할 때 쓰는 공개 키. 밖에 보여 줘도 된다
public_key = b64urlencode(
    vapid.public_key.public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
)

waiting: set[asyncio.Task[None]] = set()  # 보내기를 기다리는 알림들


class Keys(BaseModel):
    """알림 내용을 그 휴대폰만 읽게 암호화하는 키."""

    p256dh: str = Field(max_length=200)  # 휴대폰의 공개 키
    auth: str = Field(max_length=200)  # 휴대폰과 나눠 갖는 비밀 값


class Subscription(BaseModel):
    """구독 정보: 브라우저가 알려 준, 알림을 받을 곳. DB에 저장하지 않는다."""

    endpoint: str = Field(max_length=2000)  # 알림을 보낼 푸시 서버 주소
    keys: Keys  # 암호화 키


def check_origin(request: Request) -> None:
    """우리 화면에서 보낸 요청인지 본다."""
    if request.headers.get("origin") != settings.app_origin:  # 다른 사이트가 보냈으면
        raise HTTPException(403, "이 앱에서 보낸 요청만 받아요")


class NoRedirectSession(requests.Session):
    """다른 주소로 넘기는 응답을 따라가지 않는다. 허용한 주소를 벗어나지 않게 하려는 것이다."""

    def post(self, url, **kwargs):
        """pywebpush가 부르는 보내기 함수."""
        return super().post(url, allow_redirects=False, **kwargs)


def deliver(subscription: Subscription) -> None:
    """알림을 한 번 보내고 결과만 기록한다. 구독 주소와 키는 기록하지 않는다."""
    try:
        with NoRedirectSession() as session:  # 보낸 뒤 연결을 닫는다
            response = webpush(
                subscription.model_dump(),  # 받을 곳
                # 잠금 화면에 보이므로 상품명, 금액, 거래처명을 넣지 않는다
                json.dumps({"title": "발주 에이전트", "body": "시험 알림이 도착했어요"}),
                vapid_private_key=vapid,  # 우리가 보냈다는 증명
                vapid_claims={"sub": settings.vapid_subject},  # 연락처
                ttl=600,  # 휴대폰이 잠깐 끊겨 있으면 10분까지 맡아 달라고 한다
                timeout=10,  # 답이 없으면 10초 뒤 포기한다
                requests_session=session,  # 위에서 만든 연결을 쓴다
            )
        logger.info("시험 알림: 푸시 서버가 받았어요 (%s)", response.status_code)
    except WebPushException as error:  # 푸시 서버가 거절했을 때
        status = error.response.status_code if error.response is not None else "응답 없음"
        logger.warning("시험 알림: 보내지 못했어요 (%s)", status)
    except Exception as error:  # noqa: BLE001 - 오류 글에 구독 주소가 들어 있어 종류만 남긴다
        logger.warning("시험 알림: 보내지 못했어요 (%s)", type(error).__name__)


async def deliver_later(subscription: Subscription) -> None:
    """앱을 닫을 시간을 준 뒤 보낸다."""
    await asyncio.sleep(DELAY_SECONDS)  # 다른 요청을 막지 않고 기다린다
    await asyncio.to_thread(deliver, subscription)  # 답을 기다리는 일은 따로 돌린다


@router.get("/state")
def state(response: Response, push_test: Annotated[str | None, Cookie()] = None) -> dict:
    """공개 키와 시험용 쿠키가 남아 있었는지 알려 준다. 쿠키가 없으면 새로 넣는다."""
    response.headers["Cache-Control"] = "no-store"  # 중간에 저장된 옛 답이 나오지 않게 한다
    if push_test is None:  # 처음 열었거나 쿠키가 지워졌으면
        response.set_cookie(
            COOKIE,
            "1",  # 누구인지 알 수 있는 값은 넣지 않는다
            max_age=30 * 24 * 60 * 60,  # 30일 동안 남긴다
            path=router.prefix,  # 시험 주소에만 보낸다
            httponly=True,  # 화면 코드가 읽지 못한다. 나중에 쓸 로그인 쿠키와 같은 조건이다
            secure=settings.app_origin.startswith("https://"),  # https면 https로만 보낸다
            samesite="lax",  # 다른 사이트가 보낸 요청에는 붙이지 않는다
        )
    return {"public_key": public_key, "had_cookie": push_test is not None}


@router.post("/send", status_code=202, dependencies=[Depends(check_origin)])
async def send(subscription: Subscription) -> dict[str, int]:
    """10초 뒤 시험 알림을 보내기로 하고 바로 답한다."""
    if not PUSH_ADDRESS.fullmatch(subscription.endpoint):  # 알려진 푸시 서버가 아니면
        raise HTTPException(400, "알림을 보낼 수 없는 주소예요")
    if len(waiting) >= MAX_WAITING:  # 너무 많이 기다리고 있으면
        raise HTTPException(429, "기다리는 알림이 많아요. 잠시 뒤에 다시 눌러 주세요")
    task = asyncio.create_task(deliver_later(subscription))  # 따로 돌게 맡긴다
    waiting.add(task)  # 끝날 때까지 붙잡아 둔다. 안 그러면 중간에 사라질 수 있다
    task.add_done_callback(waiting.discard)  # 끝나면 자리를 비운다
    return {"delay_seconds": DELAY_SECONDS}
