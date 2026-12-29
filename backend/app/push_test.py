"""휴대폰 알림 시험(2번 이슈). PUSH_TEST_ENABLED를 켰을 때만 main.py가 불러온다."""

import asyncio  # 기다리는 동안 다른 요청을 막지 않게 하는 도구
import logging  # 서버 기록을 남기는 도구
from typing import Annotated  # 타입에 설명을 덧붙이는 도구

from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response

from app import push  # 키 읽기
from app.config import settings  # 환경 변수에서 읽은 설정
from app.push import PUSH_ADDRESS, Subscription, send_push  # 주소 검사, 구독 정보, 보내기

# 앱 기록은 따로 설정하지 않으면 성공 기록이 안 보인다. 이미 켜져 있는 uvicorn 기록에 함께 남긴다
logger = logging.getLogger("uvicorn.error")
router = APIRouter(prefix="/api/push-test")  # 아래 주소는 모두 이렇게 시작한다

DELAY_SECONDS = 10  # 사용자가 앱을 닫을 시간
MAX_WAITING = 20  # 같은 때에 기다릴 수 있는 알림 수
COOKIE = "push_test"  # 시험용 쿠키 이름

# 시험을 켰는데 키나 연락처가 없거나 틀리면 여기에서 멈춰 서버가 켜지지 않는다.
# 알림이 안 온 뒤에 찾는 것보다 낫다
public_key = push.public_key()
if public_key is None:
    raise ValueError("알림 시험을 켜려면 VAPID_PRIVATE_KEY를 적어 주세요")

waiting: set[asyncio.Task[None]] = set()  # 보내기를 기다리는 알림들


def check_origin(request: Request) -> None:
    """우리 화면에서 보낸 요청인지 본다."""
    if request.headers.get("origin") != settings.app_origin:  # 다른 사이트가 보냈으면
        raise HTTPException(403, "이 앱에서 보낸 요청만 받아요")


def deliver(subscription: Subscription) -> None:
    """알림을 한 번 보내고 결과만 기록한다. 구독 주소와 키는 기록하지 않는다."""
    # 휴대폰이 잠깐 끊겨 있으면 10분까지 맡아 달라고 한다
    sent, result = send_push(subscription.model_dump(), "시험 알림이 도착했어요", 600)
    if sent:
        logger.info("시험 알림: 푸시 서버가 받았어요 (%s)", result)
    else:
        logger.warning("시험 알림: 보내지 못했어요 (%s)", result)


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
