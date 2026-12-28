"""모든 테스트가 함께 쓰는 준비 작업. 개발용 DB를 건드리지 않게 시험용 DB를 따로 쓴다."""

import os  # 환경 변수를 다루는 도구

import pytest  # 테스트 도구
from sqlalchemy import create_engine, text  # DB 연결과 SQL 문장
from sqlalchemy.engine import make_url  # DB 주소를 나눠 읽는 도구

# 시험용 DB 주소. 따로 적지 않으면 docker compose로 켠 DB를 쓴다
TEST_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+psycopg://scm:scm_local_pw@127.0.0.1:5451/scm_agent_test",
)
if not make_url(TEST_URL).database.endswith("_test"):  # 실수로 진짜 DB를 적었으면
    raise RuntimeError("시험용 DB 이름은 _test로 끝나야 해요")  # 자료를 지우기 전에 멈춘다
os.environ["DATABASE_URL"] = TEST_URL  # 앱도 시험용 DB를 보게 한다(앱을 부르기 전에 넣어야 한다)
os.environ["APP_ENV"] = "development"  # 테스트는 개발 환경으로 돌린다


@pytest.fixture(scope="session", autouse=True)
def database() -> None:
    """시험용 DB가 없으면 만들고, 표를 최신으로 맞춘다."""
    url = make_url(TEST_URL)  # 주소를 나눈다
    # DB를 만들려면 이미 있는 다른 DB에 먼저 붙어야 한다. DB 만들기는 되돌리기 묶음 안에서 할 수 없다
    admin = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:  # 관리용으로 연결한다
        found = conn.scalar(
            text("SELECT 1 FROM pg_database WHERE datname = :name"), {"name": url.database}
        )  # 시험용 DB가 이미 있는지 본다
        if not found:  # 없으면
            conn.execute(text(f'CREATE DATABASE "{url.database}"'))  # 새로 만든다
    admin.dispose()  # 관리용 연결을 닫는다

    from alembic import command  # 표를 바꾸는 명령 (주소를 정한 뒤에 불러와야 한다)
    from alembic.config import Config  # Alembic 설정

    command.upgrade(Config("alembic.ini"), "head")  # 밀린 표 변경을 모두 적용한다


@pytest.fixture
def client():
    """서버에 가짜 요청을 보내는 도구."""
    from fastapi.testclient import TestClient  # 서버를 띄우지 않고 요청하는 도구

    from app.main import app  # 시험할 서버

    with TestClient(app) as test_client:  # 테스트가 끝나면 닫는다
        yield test_client  # 테스트에 빌려준다
