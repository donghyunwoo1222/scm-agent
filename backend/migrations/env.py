"""Alembic(DB 표의 변경 이력 도구)이 실행될 때 읽는 파일.

alembic.ini는 Windows에서 한글을 잘못 읽어 설명을 여기에 적는다. DB 주소도 그 파일에 적지 않고
환경 변수에서 읽는다. 저장소가 공개라 주소를 올리면 안 되기 때문이다.
"""

from logging.config import fileConfig  # 기록 설정을 읽는 함수

from alembic import context  # Alembic이 넘겨주는 실행 정보

import app.models  # noqa: F401  표를 모두 불러와야 빠진 표가 없는지 비교할 수 있다
from app.db import Base, engine  # 표의 부모와 DB 연결

if context.config.config_file_name:  # 설정 파일이 있으면
    # 테스트에서 켜 둔 다른 기록을 끄지 않게 한다
    fileConfig(context.config.config_file_name, disable_existing_loggers=False)

with engine.connect() as connection:  # DB에 연결한다
    # compare_type: 표를 비교할 때 칸의 종류까지 본다
    context.configure(connection=connection, target_metadata=Base.metadata, compare_type=True)
    with context.begin_transaction():  # 중간에 실패하면 모두 되돌린다
        context.run_migrations()  # 밀린 변경을 차례로 적용한다
