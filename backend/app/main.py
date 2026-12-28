"""서버의 시작점."""

import logging  # 서버 기록을 남기는 도구

from fastapi import FastAPI, HTTPException  # 서버와 오류 응답
from sqlalchemy import text  # SQL 문장을 그대로 보낼 때 쓴다
from sqlalchemy.exc import SQLAlchemyError  # DB에서 난 오류

from app.config import settings  # 환경 변수에서 읽은 설정
from app.db import DB  # 요청마다 빌리는 DB 작업 단위

logger = logging.getLogger(__name__)  # 이 파일의 기록 이름
is_dev = settings.app_env == "development"  # 개발 환경인지
app = FastAPI(
    title="scm-agent",  # API 설명 화면의 제목
    docs_url="/docs" if is_dev else None,  # API 설명 화면은 개발할 때만 연다
    redoc_url=None,  # 같은 설명 화면이 두 개일 필요가 없다
    openapi_url="/openapi.json" if is_dev else None,  # 설명의 원본도 개발할 때만 연다
)
if settings.push_test_enabled:  # 켰을 때만 주소가 생긴다. 꺼져 있으면 모두 404다
    from app.push_test import router as push_test_router  # 키를 읽으므로 켰을 때만 불러온다

    app.include_router(push_test_router)  # 휴대폰 알림 시험


@app.get("/health")
def health(db: DB) -> dict[str, str]:
    """서버와 DB가 살아 있는지 알려 준다."""
    try:
        db.execute(text("SELECT 1"))  # 가장 가벼운 질문을 DB에 보내 본다
    except SQLAlchemyError:
        logger.exception("DB에 연결하지 못했어요")  # 원인은 서버 기록에만 남긴다
        raise HTTPException(503, "DB에 연결하지 못했어요") from None  # 밖에는 이유를 자세히 알리지 않는다
    return {"status": "ok"}  # 여기까지 왔으면 둘 다 살아 있다
