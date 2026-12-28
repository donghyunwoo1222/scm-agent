"""표의 약속이 DB에서 지켜지는지 보는 테스트."""

from datetime import UTC, date, datetime  # 날짜와 시각

import pytest  # 테스트 도구
from sqlalchemy import CheckConstraint, inspect, text  # 값 조건, 표 살펴보기, SQL 문장
from sqlalchemy.exc import IntegrityError, ProgrammingError  # DB가 거절한 오류

from app import clock  # 지금 시각
from app.db import Base, engine  # 표 목록, DB 연결
from app.errors import AppError  # 업무 오류
from app.models import (  # 표
    OrderLineEvent,
    Product,
    ProductGroup,
    PurchaseOrder,
    PurchaseOrderLine,
    StockEvent,
    Suggestion,
    Supplier,
    Workspace,
)
from app.tenant import check_ref, get_owned, scoped  # 사업장 분리 함수

DAY = date(2026, 12, 29)  # 시험에 쓰는 날짜


def add(db, row):
    """한 줄을 저장하고 돌려준다."""
    db.add(row)
    db.flush()
    return row


def fill(db, me) -> dict:
    """한 사업장에 거래처, 상품, 제안, 발주서, 이력을 하나씩 만든다."""
    own = {"workspace_id": me.workspace_id}
    supplier = add(db, Supplier(**own, name="하늘상사", lead_days=5))
    group = add(db, ProductGroup(**own, name="텀블러"))
    product = add(db, Product(**own, group_id=group.id, option_name="검정", unit_price=3000))
    suggestion = add(
        db,
        Suggestion(
            **own,
            product_id=product.id,
            basis="due",
            inputs={"daily": "20/3"},
            result={"qty": 170},
            suggested_qty=170,
            computed_on=DAY,
        ),
    )
    order = add(db, PurchaseOrder(**own, supplier_id=supplier.id))
    line = add(
        db,
        PurchaseOrderLine(
            **own,
            order_id=order.id,
            product_id=product.id,
            suggestion_id=suggestion.id,
            qty=170,
            status="approved",
        ),
    )
    count = add(
        db,
        StockEvent(
            **own,
            product_id=product.id,
            kind="count",
            quantity=47,
            shelf_qty=50,
            unshipped_qty=3,
            happened_on=DAY,
            created_by=me.user_id,
        ),
    )
    changed = add(
        db,
        OrderLineEvent(
            **own, line_id=line.id, version=1, action="approve", before={}, created_by=me.user_id
        ),
    )
    db.commit()
    rows = (supplier, group, product, suggestion, order, line, count, changed)
    return {type(row): row.id for row in rows}


@pytest.fixture
def shops(db, login):
    """사업장 A와 B. 둘 다 자료가 하나씩 있다."""
    a, b = login(1)[0], login(2)[0]
    return a, fill(db, a), b, fill(db, b)


def refused(db, row, name: str) -> None:
    """저장을 DB가 거절하는지, 거절한 이유가 name인지 본다."""
    with pytest.raises(IntegrityError) as caught:
        add(db, row)
    assert name in str(caught.value.orig)
    db.rollback()


def test_other_workspace_is_not_found(db, shops):
    """A로 찾으면 B의 모든 자료가 "없음"이다."""
    a, mine, _, theirs = shops
    for model, row_id in theirs.items():
        assert get_owned(a.workspace_id, db, model, mine[model]).id == mine[model]  # 내 것은 보인다
        assert [row.id for row in db.scalars(scoped(a.workspace_id, model))] == [mine[model]]
        for bad in (row_id, 10**6, 0, -1, 2**63, 10**30):  # 남의 것, 없는 번호, 너무 큰 수
            with pytest.raises(AppError) as caught:
                get_owned(a.workspace_id, db, model, bad)
            assert (caught.value.status, caught.value.code) == (404, "NOT_FOUND")
    with pytest.raises(AppError) as caught:
        check_ref(a.workspace_id, db, Supplier, theirs[Supplier], "supplier_id")
    assert caught.value.details == [{"field": "supplier_id", "reason": "not_found"}]


def test_db_refuses_other_workspace_links(db, shops):
    """앱이 확인을 빠뜨려도 DB가 다른 사업장의 줄을 연결하지 못하게 한다."""
    a, mine, _, theirs = shops
    own = {"workspace_id": a.workspace_id}
    stock = {**own, "kind": "receipt", "quantity": 1, "happened_on": DAY, "created_by": a.user_id}
    line = {**own, "order_id": mine[PurchaseOrder], "product_id": mine[Product], "qty": 1}
    asked = {**own, "basis": "due", "inputs": {}, "result": {}, "suggested_qty": 1}
    rows = [  # 줄마다 남의 번호가 하나씩 들어 있다
        Product(**own, group_id=theirs[ProductGroup]),
        Product(**own, group_id=mine[ProductGroup], supplier_id=theirs[Supplier]),
        PurchaseOrder(**own, supplier_id=theirs[Supplier]),
        PurchaseOrderLine(**{**line, "order_id": theirs[PurchaseOrder]}, status="ordered"),
        PurchaseOrderLine(**{**line, "product_id": theirs[Product]}, status="ordered"),
        PurchaseOrderLine(**line, suggestion_id=theirs[Suggestion], status="ordered"),
        Suggestion(**asked, product_id=theirs[Product], computed_on=DAY),
        StockEvent(**stock, product_id=theirs[Product]),
        StockEvent(**stock, product_id=mine[Product], order_line_id=theirs[PurchaseOrderLine]),
        StockEvent(**stock, product_id=mine[Product], in_count_event_id=theirs[StockEvent]),
        StockEvent(
            **{**stock, "kind": "void", "quantity": 0},
            product_id=mine[Product],
            reverses_id=theirs[StockEvent],
        ),
        OrderLineEvent(
            **own,
            line_id=theirs[PurchaseOrderLine],
            version=9,
            action="x",
            before={},
            created_by=a.user_id,
        ),
    ]
    for row in rows:
        refused(db, row, "violates foreign key constraint")


def test_every_business_table_has_workspace():
    """앞으로 표를 더해도 사업장 번호와 묶음 외래 키를 빠뜨리지 않게 한다."""
    top = {"users", "workspaces"}  # 사업장보다 위에 있는 표
    for table in Base.metadata.tables.values():
        if table.name in top:
            continue
        assert not table.c.workspace_id.nullable, table.name
        for link in table.foreign_key_constraints:  # 업무 표를 가리키면 사업장도 함께 묶는다
            if link.referred_table.name not in top:
                assert "workspace_id" in link.column_keys, (table.name, link.column_keys)


@pytest.mark.parametrize("model", [StockEvent, OrderLineEvent])
def test_history_cannot_change(db, shops, model):
    """이력은 고칠 수 없고, 지우기는 정해 둔 사업장만 된다."""
    a, mine, _, theirs = shops
    table = model.__tablename__
    for sql in (
        f"UPDATE {table} SET created_by = created_by",
        f"DELETE FROM {table}",
        f"TRUNCATE {table} CASCADE",
    ):
        with pytest.raises(ProgrammingError, match="이력은 고치거나 지울 수 없어요"):
            db.execute(text(sql))
        db.rollback()
    db.execute(text(f"SET LOCAL app.purge_workspace = '{a.workspace_id}'"))  # A의 탈퇴 처리
    db.execute(text(f"DELETE FROM {table} WHERE id = {mine[model]}"))  # A 것은 지워진다
    with pytest.raises(ProgrammingError, match="이력은 고치거나 지울 수 없어요"):
        db.execute(text(f"DELETE FROM {table} WHERE id = {theirs[model]}"))  # B 것은 막힌다
    db.rollback()
    db.execute(text(f"SET LOCAL app.purge_workspace = '{a.workspace_id}'"))
    with pytest.raises(ProgrammingError):  # 탈퇴 처리 중에도 고치기는 막는다
        db.execute(text(f"UPDATE {table} SET created_by = created_by"))
    db.rollback()
    with pytest.raises(ProgrammingError):  # 트랜잭션이 끝나면 허락도 끝난다
        db.execute(text(f"DELETE FROM {table}"))


def test_one_open_per_product(db, shops):
    """열린 제안, 주문 전 줄, 제안에서 나온 줄은 하나씩만 저장된다."""
    a, mine, _, _ = shops
    own = {"workspace_id": a.workspace_id, "product_id": mine[Product]}
    refused(
        db,
        Suggestion(**own, basis="due", inputs={}, result={}, suggested_qty=1, computed_on=DAY),
        "uq_suggestions_open_product",
    )
    line = {**own, "order_id": mine[PurchaseOrder], "qty": 1}
    refused(
        db,
        PurchaseOrderLine(**line, status="approved"),
        "uq_purchase_order_lines_approved_product",
    )
    refused(
        db,
        PurchaseOrderLine(**line, status="ordered", suggestion_id=mine[Suggestion]),
        "uq_purchase_order_lines_suggestion",
    )
    db.get_one(PurchaseOrderLine, mine[PurchaseOrderLine]).status = "cancelled"  # 승인을 취소하면
    db.flush()
    add(
        db, PurchaseOrderLine(**line, status="approved", suggestion_id=mine[Suggestion])
    )  # 다시 된다


def test_bad_values_are_refused(db, shops):
    """모르는 상태, 0보다 작은 수량, 반만 적은 값은 저장되지 않는다."""
    a, mine, _, _ = shops
    own = {"workspace_id": a.workspace_id}
    event = {
        **own,
        "product_id": mine[Product],
        "happened_on": DAY,
        "created_by": a.user_id,
        "quantity": 0,
    }
    refused(db, Workspace(safety_days=2), "ck_workspaces_safety_days")
    refused(db, Supplier(**own, name="x", lead_days=0), "ck_suppliers_lead_days")
    product = {**own, "group_id": mine[ProductGroup]}
    refused(db, Product(**product, sales_answer_qty=70), "ck_products_sales_answer_pair")
    refused(db, Product(**product, unit_price=-1), "ck_products_unit_price")
    refused(db, Product(**product, status="x"), "ck_products_status")
    refused(db, StockEvent(**event, kind="sale"), "ck_stock_events_kind")
    refused(db, StockEvent(**event, kind="count"), "ck_stock_events_count_parts")
    refused(db, StockEvent(**event, kind="void"), "ck_stock_events_void")
    refused(db, StockEvent(**{**event, "quantity": -1}, kind="receipt"), "not_negative")
    void = {**event, "kind": "void", "reverses_id": mine[StockEvent]}
    add(db, StockEvent(**void))  # 한 번은 되돌릴 수 있다
    refused(db, StockEvent(**void), "stock_events_reverses_id_key")  # 두 번은 안 된다


def test_product_without_supplier_or_price(db, shops):
    """거래처와 단가를 몰라도 상품을 저장할 수 있고, 모르는 값은 0이 아니라 빈 값이다."""
    a, mine, _, _ = shops
    product = add(db, Product(workspace_id=a.workspace_id, group_id=mine[ProductGroup]))
    db.commit()
    assert (product.supplier_id, product.unit_price, product.status) == (None, None, "active")


def test_seoul_today(monkeypatch):
    """서버 시각이 1월 1일이어도 한국이 1월 2일 0시 10분이면 오늘은 1월 2일이다."""
    monkeypatch.setattr(clock, "now", lambda: datetime(2027, 1, 1, 15, 10, tzinfo=UTC))
    assert clock.seoul_today() == date(2027, 1, 2)
    monkeypatch.setattr(clock, "now", lambda: datetime(2027, 1, 1, 14, 59, tzinfo=UTC))
    assert clock.seoul_today() == date(2027, 1, 1)


def test_migration_down_and_up(clean):
    """표 변경을 끝까지 되돌렸다가 다시 올려도 되고, 코드의 표와 DB가 같다."""
    from alembic import command  # 표를 바꾸는 명령
    from alembic.config import Config  # Alembic 설정

    config = Config("alembic.ini")
    command.downgrade(config, "base")  # 모두 지운다
    try:
        assert inspect(engine).get_table_names() == ["alembic_version"]
        with engine.connect() as conn:  # 이력을 지키던 함수도 사라졌다
            assert conn.scalar(text("SELECT to_regproc('keep_history')")) is None
    finally:
        command.upgrade(config, "head")  # 다음 시험을 위해 꼭 다시 올린다
    command.check(config)  # 칸이나 외래 키가 다르면 여기서 실패한다
    # 위 명령은 CHECK(값 조건)를 비교하지 않아 이름을 따로 비교한다
    for table in Base.metadata.sorted_tables:
        in_code = {str(c.name) for c in table.constraints if isinstance(c, CheckConstraint)}
        in_db = {c["name"] for c in inspect(engine).get_check_constraints(table.name)}
        assert in_code == in_db, table.name


def test_db_error_does_not_log_values(login, caplog):
    """미리 막지 못한 DB 오류에서 거래처 이름이 기록이나 답에 남지 않는다."""
    from fastapi import FastAPI  # 오류를 일부러 내는 작은 서버
    from fastapi.testclient import TestClient  # 서버를 띄우지 않고 요청하는 도구

    from app.db import DB  # 요청마다 빌리는 DB 작업 단위
    from app.errors import register_error_handlers  # 시험할 오류 처리기

    workspace_id = login(1)[0].workspace_id  # 거래처를 넣을 사업장
    app = FastAPI()  # 진짜 서버에는 시험용 주소를 넣지 않는다
    register_error_handlers(app)  # 진짜 서버와 같은 처리기를 단다

    @app.get("/boom")
    def boom(db: DB) -> None:
        db.add(Supplier(workspace_id=workspace_id, name="비밀거래처", lead_days=0))  # 0일은 DB가 막는다
        db.flush()  # 여기서 오류가 난다

    response = TestClient(app).get("/boom")  # 오류를 낸다
    assert response.status_code == 500  # 서버 잘못으로 답한다
    assert response.json()["error"]["code"] == "DB_ERROR"  # 정해진 모양으로 답한다
    assert "ck_suppliers_lead_days" in caplog.text  # 어떤 조건을 어겼는지는 남는다
    assert "비밀거래처" not in caplog.text + response.text  # 저장하려던 값은 남지 않는다
