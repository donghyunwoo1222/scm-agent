"""서버의 시작점."""

import logging  # 서버 기록을 남기는 도구

from fastapi import FastAPI, Request, Response  # 서버, 요청, 응답
from sqlalchemy import text  # SQL 문장을 그대로 보낼 때 쓴다
from sqlalchemy.exc import SQLAlchemyError  # DB에서 난 오류

from app import account  # 설정과 탈퇴 주소
from app.auth.router import router as auth_router  # 로그인 주소들
from app.config import settings  # 환경 변수에서 읽은 설정
from app.db import DB  # 요청마다 빌리는 DB 작업 단위
from app.errors import AppError, error_response, register_error_handlers  # 오류 응답
from app.push import public_key  # 푸시 키 확인
from app.shop import (
    approve,
    counts,
    history,
    holds,
    learn,
    lines,
    notify,
    orders,
    pairs,
    products,
    receive,
    sales,
    sales_todo,
    speed,  # 판매 속도에 답하는 주소
    stock_file,
    today,
)  # 업무 주소들
from app.shop import closures  # 거래처 쉬는 날 주소
from app.shop import settings as shop_settings  # 위의 settings(환경 변수)와 이름이 같다

logger = logging.getLogger(__name__)  # 이 파일의 기록 이름
app = FastAPI(
    title="scm-agent",  # API 설명 화면의 제목
    docs_url="/docs" if settings.is_dev else None,  # API 설명 화면은 개발할 때만 연다
    redoc_url=None,  # 같은 설명 화면이 두 개일 필요가 없다
    openapi_url="/openapi.json" if settings.is_dev else None,  # 설명의 원본도 개발할 때만 연다
)
register_error_handlers(app)  # 오류 응답을 한 모양으로 맞춘다
app.include_router(auth_router)  # 로그인 주소를 붙인다
parts = (
    account,  # 설정과 탈퇴
    shop_settings,
    closures,  # 거래처 쉬는 날
    products,
    counts,
    today,
    approve,
    orders,
    lines,
    holds,
    receive,
    history,
    notify,
    learn,
    sales,
    sales_todo,
    stock_file,
    pairs,
    speed,  # 판매 속도에 답하는 주소
)
for part in parts:
    app.include_router(part.router)
MAX_BODY = 8_000_000  # 요청 하나의 크기. 5MB 파일을 글자로 바꾸면 7MB쯤 된다 [임시]
public_key()  # 푸시 키를 적었는데 틀렸으면 여기에서 멈춘다. 알림이 안 온 뒤에 찾는 것보다 낫다
if settings.push_test_enabled:  # 켰을 때만 주소가 생긴다. 꺼져 있으면 모두 404다
    from app.push_test import router as push_test_router  # 키를 읽으므로 켰을 때만 불러온다

    app.include_router(push_test_router)  # 휴대폰 알림 시험


def too_large(request: Request) -> bool:
    """받지 않을 만큼 큰 요청인지. 판매 파일은 크기를 알리지 않고 나눠 보내는 것도 막는다."""
    size = request.headers.get("content-length")
    if size is None:
        uploads = ("/api/sales", "/api/stock/file")  # 파일을 받는 주소
        return request.url.path.startswith(uploads) and "transfer-encoding" in request.headers
    return int(size) > MAX_BODY  # 숫자가 아니면 서버 프로그램이 먼저 거절한다


@app.middleware("http")
async def guard(request: Request, call_next) -> Response:
    """모든 요청이 지나는 문. 다른 사이트가 몰래 보낸 저장을 막고, 답을 남겨 두지 못하게 한다."""
    reads_only = request.method in ("GET", "HEAD")  # 보기만 하는 요청인지
    if not reads_only and request.headers.get("origin") not in settings.allowed_origins:
        # 브라우저가 붙이는 Origin(요청을 보낸 화면 주소)이 없거나 우리 화면이 아니다
        response = error_response(403, "BAD_ORIGIN", "이 화면에서는 바꿀 수 없어요")
    elif too_large(request):  # 내용을 메모리에 담기 전에 막는다
        message = "파일이 너무 커요. 한 달 치만 받아서 올려 주세요"
        response = error_response(413, "FILE_TOO_LARGE", message)
    else:
        response = await call_next(request)  # 원래 하려던 일을 한다
    if request.url.path.startswith("/api/"):  # 업무 자료가 든 답은
        response.headers["Cache-Control"] = "no-store"  # 브라우저나 중간 서버가 저장하지 않는다
    return response


@app.get("/health")
def health(db: DB) -> dict[str, str]:
    """서버와 DB가 살아 있는지 알려 준다."""
    try:
        db.execute(text("SELECT 1"))  # 가장 가벼운 질문을 DB에 보내 본다
    except SQLAlchemyError:
        logger.exception("DB에 연결하지 못했어요")  # 원인은 서버 기록에만 남긴다
        # 밖에는 이유를 자세히 알리지 않는다
        raise AppError(503, "DB_DOWN", "DB에 연결하지 못했어요") from None
    return {"status": "ok"}  # 여기까지 왔으면 둘 다 살아 있다
