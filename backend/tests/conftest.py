"""모든 테스트가 함께 쓰는 준비 작업. 개발용 DB를 건드리지 않게 시험용 DB를 따로 쓴다."""

import os  # 환경 변수를 다루는 도구
from collections.abc import Callable, Iterator  # 함수 타입, 하나씩 내주는 타입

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
ORIGIN = os.environ["APP_ORIGIN"] = "http://localhost:3010"  # 저장 요청에 붙일 화면 주소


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
def clean() -> None:
    """앞 시험이 남긴 자료를 모두 비운다. DB를 쓰는 시험만 부르므로 계산 시험은 느려지지 않는다."""
    from app.db import Base, engine  # 표 목록과 DB 연결
    from app.models import User  # noqa: F401  표를 모두 불러온다

    names = ", ".join(Base.metadata.tables)  # 모든 표 이름
    with engine.begin() as conn:  # 끝나면 저장한다
        # 이력을 지키는 장치를 이번 묶음에서만 쉬게 한다. 시험용 DB라서 해도 된다
        conn.execute(text("SET LOCAL session_replication_role = replica"))
        conn.execute(text(f"TRUNCATE {names} RESTART IDENTITY"))  # 번호도 1부터 다시 시작한다


@pytest.fixture
def db(clean) -> Iterator:
    """시험에서 DB에 바로 넣고 볼 때 쓰는 작업 단위."""
    from app.db import SessionLocal  # DB 작업 단위를 만드는 틀

    with SessionLocal() as session:  # 저장하지 않은 일은 닫힐 때 버려진다
        yield session  # 테스트에 빌려준다


@pytest.fixture
def client(clean) -> Iterator:
    """서버에 가짜 요청을 보내는 도구. 우리 화면에서 보낸 것처럼 Origin을 붙인다."""
    from fastapi.testclient import TestClient  # 서버를 띄우지 않고 요청하는 도구

    from app.main import app  # 시험할 서버

    with TestClient(app, headers={"Origin": ORIGIN}) as test_client:  # 테스트가 끝나면 닫는다
        yield test_client  # 테스트에 빌려준다


@pytest.fixture
def terms(monkeypatch) -> None:
    """두 글을 공개한 것처럼 만든 글과 값을 넣는다."""
    from datetime import date  # 시행일

    from app import legal_text  # 글을 두는 곳
    from app.config import settings  # 환경 변수

    monkeypatch.setattr(legal_text, "PRIVACY", "{SERVICE_NAME} {PRIVACY_OFFICER} {PRIVACY_CONTACT}")
    monkeypatch.setattr(
        legal_text, "TERMS", "{EFFECTIVE_DATE} {OPERATOR_NAME} {SUPPORT_CONTACT} {AWS_ENTITY} {AWS_CONTACT}"
    )
    for name in (
        "service_name", "operator", "support_contact", "privacy_officer",
        "privacy_contact", "aws_entity", "aws_contact",
    ):
        monkeypatch.setattr(settings, f"legal_{name}", name)  # 이름을 그대로 값으로 쓴다
    monkeypatch.setattr(settings, "legal_effective_on", date(2027, 1, 31))


@pytest.fixture
def login(db) -> Callable:
    """`login(1)`처럼 부르면 그 회원번호로 로그인하고 (사용자·사업장 번호, 쿠키 값)을 준다."""
    from sqlalchemy import select  # 찾는 문장

    from app.auth.session import LoginUser, log_in, token_hash  # 로그인 함수
    from app.models import LoginSession  # 로그인 표

    def run(kakao_id: int) -> tuple[LoginUser, str]:
        token = log_in(db, kakao_id)  # 진짜 로그인 함수를 그대로 쓴다
        saved = db.scalars(
            select(LoginSession).where(LoginSession.token_hash == token_hash(token))
        ).one()  # 방금 만든 로그인 줄
        return LoginUser(saved.user_id, saved.workspace_id), token

    return run
