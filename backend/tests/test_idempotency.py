"""같은 요청이 두 번 와도 한 번만 처리하는지 보는 테스트.

저장하는 주소는 6번 이슈에서 생기므로, 같은 부품으로 작은 시험용 주소를 만들어 확인한다.
"""

import time  # 잠깐 멈추는 도구
from concurrent.futures import ThreadPoolExecutor  # 동시에 실행하는 도구
from threading import Barrier  # 함께 출발시키는 도구

import pytest  # 테스트 도구
from fastapi import FastAPI  # 시험용 서버
from fastapi.testclient import TestClient  # 가짜 요청 도구
from pydantic import BaseModel  # 요청 내용의 모양
from sqlalchemy import func, select  # 개수 세기, 찾기

from app.auth.session import SESSION_COOKIE, Me  # 로그인
from app.clock import seoul_today  # 한국 날짜
from app.db import DB  # DB 작업 단위
from app.errors import AppError, register_error_handlers  # 오류 응답
from app.idempotency import RunOnce  # 시험할 부품
from app.models import RequestKey, Supplier  # 표

api = FastAPI()  # 시험에만 쓰는 작은 서버
register_error_handlers(api)


class SupplierIn(BaseModel):
    """거래처를 만들 때 받는 내용."""

    name: str


@api.post("/suppliers", status_code=201)
@api.post("/other", status_code=201)
def create(body: SupplierIn, me: Me, db: DB, once: RunOnce) -> dict:
    """6번 이슈의 저장 주소와 같은 모양."""

    def work() -> dict:
        supplier = Supplier(workspace_id=me.workspace_id, name=body.name)
        db.add(supplier)
        db.flush()  # 번호를 받는다
        time.sleep(0.2)  # 두 요청이 꼭 겹치게 한다
        if body.name == "실패":
            raise AppError(409, "CHANGED", "수량이 바뀌었어요")
        return {"id": supplier.id, "on": seoul_today()}  # 날짜도 그대로 돌려줄 수 있어야 한다

    return once(body, work)


@pytest.fixture
def post(login):
    """로그인한 사람으로 시험용 서버에 저장을 부탁한다."""
    _, token = login(1)

    def run(name: str, key: str | None, token: str = token, path: str = "/suppliers"):
        headers = {"Idempotency-Key": key} if key else {}
        with TestClient(api, cookies={SESSION_COOKIE: token}) as client:
            return client.post(path, json={"name": name}, headers=headers)

    return run


def count(db, model) -> int:
    """표에 줄이 몇 개인지 센다."""
    db.rollback()  # 새로 읽는다
    return db.scalar(select(func.count()).select_from(model))


def test_same_request_twice(post, db):
    """두 번 보내면 처음 답이 그대로 오고 기록은 하나다."""
    first, second = post("하늘상사", "key-0001"), post("하늘상사", "key-0001")
    assert (first.status_code, second.status_code) == (201, 201)
    assert first.json() == second.json()
    assert count(db, Supplier) == count(db, RequestKey) == 1
    post("하늘상사", "key-0002")  # 새 번호면 새 일이다
    assert count(db, Supplier) == 2


def test_same_request_at_once(post, db):
    """두 기기에서 동시에 보내도 기록은 하나고 답도 같다."""
    gate = Barrier(2)  # 둘이 모이면 함께 출발한다

    def send(_):
        gate.wait()
        return post("하늘상사", "key-0001")

    with ThreadPoolExecutor(2) as pool:
        first, second = pool.map(send, range(2))
    assert (first.status_code, second.status_code) == (201, 201)
    assert first.json() == second.json()
    assert count(db, Supplier) == 1


def test_same_key_other_content(post, db):
    """같은 번호에 다른 내용이나 다른 주소면 거절한다."""
    post("하늘상사", "key-0001")
    for response in (post("바다상사", "key-0001"), post("하늘상사", "key-0001", path="/other")):
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "IDEMPOTENCY_KEY_REUSED"
    assert count(db, Supplier) == 1


def test_key_belongs_to_workspace(post, login, db):
    """다른 사업장이 우연히 같은 번호를 써도 남의 답을 받지 않는다."""
    _, other = login(2)
    first, second = post("하늘상사", "key-0001"), post("하늘상사", "key-0001", token=other)
    assert first.json()["id"] != second.json()["id"]
    assert count(db, Supplier) == 2


def test_failed_work_is_not_saved(post, db):
    """실패하면 아무것도 남지 않아 같은 번호로 다시 할 수 있다."""
    for _ in range(2):
        assert post("실패", "key-0001").status_code == 409
    assert count(db, Supplier) == count(db, RequestKey) == 0
    assert post("하늘상사", "key-0001").status_code == 201


def test_key_and_login_required(post):
    """요청 번호가 없으면 422, 로그인하지 않았으면 401."""
    assert post("하늘상사", None).status_code == 422
    assert post("하늘상사", "key-0001", token="made-up").status_code == 401
