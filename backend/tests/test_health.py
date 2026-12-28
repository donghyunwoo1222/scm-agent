"""서버와 DB가 살아 있는지 보는 주소의 테스트."""

from sqlalchemy import create_engine  # DB 연결을 만드는 함수
from sqlalchemy.orm import Session  # DB 작업 단위

from app.db import get_db  # 요청마다 DB를 빌려주는 함수
from app.main import app  # 시험할 서버


def test_health_ok(client):
    """서버와 DB가 모두 살아 있으면 200."""
    response = client.get("/health")  # 주소를 불러 본다
    assert response.status_code == 200  # 성공이어야 한다
    assert response.json() == {"status": "ok"}  # 답도 정해 둔 모양이어야 한다


def test_health_db_down(client):
    """DB가 꺼져 있으면 503이고, 주소나 비밀번호를 밖에 보여 주지 않는다."""
    # 아무것도 없는 1번 포트를 DB라고 속인다
    broken = create_engine(
        "postgresql+psycopg://scm:secret_pw@127.0.0.1:1/none", connect_args={"connect_timeout": 1}
    )
    app.dependency_overrides[get_db] = lambda: Session(broken)  # 망가진 연결로 바꿔 끼운다
    try:
        response = client.get("/health")  # 주소를 불러 본다
    finally:
        app.dependency_overrides.clear()  # 다른 테스트에 영향이 없게 되돌린다
    assert response.status_code == 503  # 고장이라고 알려야 한다
    assert "secret_pw" not in response.text  # 비밀번호가 새면 안 된다
