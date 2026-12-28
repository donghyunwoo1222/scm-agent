"""DB 연결을 만들고 요청마다 하나씩 빌려준다."""

from collections.abc import Iterator  # 하나씩 내주는 함수의 타입
from typing import Annotated  # 타입에 설명을 덧붙이는 도구

from fastapi import Depends  # 요청마다 필요한 것을 넣어 주는 기능
from sqlalchemy import create_engine  # DB 연결 묶음을 만드는 함수
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker  # 표의 부모, DB 작업 단위

from app.config import settings  # 환경 변수에서 읽은 설정

engine = create_engine(
    settings.database_url,  # DB 주소
    hide_parameters=True,  # 오류 기록에 저장하려던 값이 남지 않게 숨긴다
    pool_pre_ping=True,  # 연결이 끊겼는지 확인하고 쓴다
    connect_args={"connect_timeout": 5},  # DB가 꺼져 있으면 5초 안에 포기한다
)
SessionLocal = sessionmaker(bind=engine)  # 요청마다 새 작업 단위를 찍어 내는 틀


class Base(DeclarativeBase):
    """모든 표의 부모. 표를 만들면 여기에 모인다."""


def get_db() -> Iterator[Session]:
    """요청 하나에 DB 작업 단위를 하나 빌려주고, 끝나면 닫는다."""
    with SessionLocal() as db:  # 저장하지 않은 일은 닫힐 때 버려진다
        yield db  # 요청을 처리하는 동안 빌려준다


DB = Annotated[Session, Depends(get_db)]  # 함수에서 `db: DB`라고만 쓰면 된다
