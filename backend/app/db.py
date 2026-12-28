"""DB 연결을 만들고 요청마다 하나씩 빌려준다."""

from collections.abc import Iterator  # 하나씩 내주는 함수의 타입
from datetime import datetime  # 날짜와 시각
from typing import Annotated, ClassVar  # 타입에 설명을 덧붙이는 도구

from fastapi import Depends  # 요청마다 필요한 것을 넣어 주는 기능
from sqlalchemy import BigInteger, DateTime, Text, create_engine  # 칸의 종류, DB 연결
from sqlalchemy.dialects.postgresql import JSONB  # 여러 값을 묶어 담는 칸
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker  # 표의 부모, DB 작업 단위

from app.config import settings  # 환경 변수에서 읽은 설정

engine = create_engine(
    settings.database_url,  # DB 주소
    hide_parameters=True,  # 오류 글에서 저장하려던 값을 뺀다. DB가 붙이는 값은 errors.py에서 막는다
    pool_pre_ping=True,  # 연결이 끊겼는지 확인하고 쓴다
    connect_args={"connect_timeout": 5},  # DB가 꺼져 있으면 5초 안에 포기한다
)
SessionLocal = sessionmaker(bind=engine)  # 요청마다 새 작업 단위를 찍어 내는 틀


class Base(DeclarativeBase):
    """모든 표의 부모. 표를 만들면 여기에 모인다."""

    # 파이썬 타입을 DB의 어떤 칸으로 만들지 한 번만 정한다
    type_annotation_map: ClassVar = {
        int: BigInteger,  # 번호, 수량, 금액은 모두 큰 정수
        str: Text,  # 길이 제한이 없는 글자
        datetime: DateTime(timezone=True),  # 시각에는 늘 시간대가 붙는다
        # 계산에 쓴 값처럼 모양이 바뀔 수 있는 묶음. None은 글자 null이 아니라 빈 칸으로 저장한다
        dict: JSONB(none_as_null=True),
    }


def get_db() -> Iterator[Session]:
    """요청 하나에 DB 작업 단위를 하나 빌려주고, 끝나면 닫는다."""
    with SessionLocal() as db:  # 저장하지 않은 일은 닫힐 때 버려진다
        yield db  # 요청을 처리하는 동안 빌려준다


DB = Annotated[Session, Depends(get_db)]  # 함수에서 `db: DB`라고만 쓰면 된다
