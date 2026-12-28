"""첫 저장 구조: 표 13개와 이력을 지키는 장치.

이 변경 번호: 0001
앞 변경 번호: 없음

모든 업무 표에 사업장 번호가 있고, 다른 표를 가리킬 때는 (사업장, 번호)를 묶어서 가리킨다.
그래서 다른 사업장의 상품이나 거래처는 DB에서도 연결할 수 없다. 칸의 뜻은 app/models에 적었다.
"""

import sqlalchemy as sa  # 표의 칸
from alembic import op  # 표를 바꾸는 명령
from sqlalchemy.dialects import postgresql  # PostgreSQL에만 있는 칸

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

HISTORY_TABLES = ("stock_events", "order_line_events")  # 더하기만 하는 표


def row_id() -> sa.Column:
    """DB가 차례로 매기는 번호 칸."""
    return sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False)


def created_at() -> sa.Column:
    """줄을 만든 시각 칸."""
    return sa.Column(
        "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
    )


def upgrade() -> None:
    # 사용자. 카카오 회원번호는 한 번만 들어간다
    op.create_table(
        "users",
        row_id(),
        sa.Column("kakao_id", sa.BigInteger(), nullable=False),
        created_at(),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("kakao_id"),
    )
    # 사업장(가게). 비어 있는 값은 앱이 처음 값을 쓴다는 뜻이다
    op.create_table(
        "workspaces",
        row_id(),
        sa.Column("name", sa.Text(), nullable=True),
        sa.Column("safety_days", sa.BigInteger(), nullable=True),
        sa.Column("span_days", sa.BigInteger(), nullable=True),
        sa.Column("lead_days", sa.BigInteger(), nullable=True),
        sa.Column("count_weekends", sa.Boolean(), nullable=True),
        sa.Column("delivers_weekend", sa.Boolean(), nullable=True),
        created_at(),
        sa.CheckConstraint("lead_days BETWEEN 1 AND 365", name="ck_workspaces_lead_days"),
        sa.CheckConstraint("safety_days IN (1, 3, 7)", name="ck_workspaces_safety_days"),
        sa.CheckConstraint("span_days BETWEEN 1 AND 365", name="ck_workspaces_span_days"),
        sa.PrimaryKeyConstraint("id"),
    )
    # 누가 어느 사업장에 속하는지. 사용자 한 명은 한 곳에만 속한다
    op.create_table(
        "memberships",
        sa.Column("workspace_id", sa.BigInteger(), nullable=False),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"]),
        sa.PrimaryKeyConstraint("workspace_id", "user_id"),
        sa.UniqueConstraint("user_id"),
    )
    # 상품 이름. 옵션이 여러 개여도 한 줄이다
    op.create_table(
        "product_groups",
        row_id(),
        sa.Column("workspace_id", sa.BigInteger(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("short_name", sa.Text(), nullable=True),
        created_at(),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("workspace_id", "id"),
    )
    # 이미 처리한 요청 번호와 그 답
    op.create_table(
        "request_keys",
        sa.Column("workspace_id", sa.BigInteger(), nullable=False),
        sa.Column("key", sa.Text(), nullable=False),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("method", sa.Text(), nullable=False),
        sa.Column("path", sa.Text(), nullable=False),
        sa.Column("body_hash", sa.Text(), nullable=False),
        sa.Column("response", postgresql.JSONB(), nullable=False),
        created_at(),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"]),
        sa.PrimaryKeyConstraint("workspace_id", "key"),
    )
    # 거래처와 도착 날짜 규칙
    op.create_table(
        "suppliers",
        row_id(),
        sa.Column("workspace_id", sa.BigInteger(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("lead_days", sa.BigInteger(), nullable=True),
        sa.Column("count_weekends", sa.Boolean(), nullable=True),
        sa.Column("delivers_weekend", sa.Boolean(), nullable=True),
        sa.Column("span_days", sa.BigInteger(), nullable=True),
        sa.Column("min_order_amount", sa.BigInteger(), nullable=True),
        created_at(),
        sa.CheckConstraint("lead_days BETWEEN 1 AND 365", name="ck_suppliers_lead_days"),
        sa.CheckConstraint("min_order_amount >= 0", name="ck_suppliers_min_order_amount"),
        sa.CheckConstraint("span_days BETWEEN 1 AND 365", name="ck_suppliers_span_days"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("workspace_id", "id"),
    )
    # 로그인. 쿠키 값이 아니라 해시만 둔다. 소속이 사라지면 함께 사라진다
    op.create_table(
        "login_sessions",
        row_id(),
        sa.Column("workspace_id", sa.BigInteger(), nullable=False),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("token_hash", sa.Text(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        created_at(),
        sa.ForeignKeyConstraint(
            ["workspace_id", "user_id"],
            ["memberships.workspace_id", "memberships.user_id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("token_hash"),
    )
    # 재고를 세는 단위(옵션마다 한 줄). 거래처는 비어 있어도 된다
    op.create_table(
        "products",
        row_id(),
        sa.Column("workspace_id", sa.BigInteger(), nullable=False),
        sa.Column("group_id", sa.BigInteger(), nullable=False),
        sa.Column("option_name", sa.Text(), nullable=True),
        sa.Column("supplier_id", sa.BigInteger(), nullable=True),
        sa.Column("sales_answer_qty", sa.BigInteger(), nullable=True),
        sa.Column("sales_answer_days", sa.BigInteger(), nullable=True),
        sa.Column("unit_price", sa.BigInteger(), nullable=True),
        sa.Column("box_size", sa.BigInteger(), nullable=True),
        sa.Column("status", sa.Text(), server_default="active", nullable=False),
        created_at(),
        sa.CheckConstraint("status IN ('active', 'stopped')", name="ck_products_status"),
        sa.CheckConstraint(
            "(sales_answer_qty IS NULL) = (sales_answer_days IS NULL)",
            name="ck_products_sales_answer_pair",
        ),
        sa.CheckConstraint("box_size > 0", name="ck_products_box_size"),
        sa.CheckConstraint("sales_answer_days IN (1, 7, 30)", name="ck_products_sales_answer_days"),
        sa.CheckConstraint("sales_answer_qty >= 0", name="ck_products_sales_answer_qty"),
        sa.CheckConstraint("unit_price >= 0", name="ck_products_unit_price"),
        sa.ForeignKeyConstraint(
            ["workspace_id", "group_id"], ["product_groups.workspace_id", "product_groups.id"]
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id", "supplier_id"], ["suppliers.workspace_id", "suppliers.id"]
        ),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("workspace_id", "id"),
    )
    # 발주서 한 장. 상태는 아래 상품 줄에 있다
    op.create_table(
        "purchase_orders",
        row_id(),
        sa.Column("workspace_id", sa.BigInteger(), nullable=False),
        sa.Column("supplier_id", sa.BigInteger(), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ordered_on", sa.Date(), nullable=True),
        sa.Column("rule", postgresql.JSONB(), nullable=True),
        created_at(),
        sa.ForeignKeyConstraint(
            ["workspace_id", "supplier_id"], ["suppliers.workspace_id", "suppliers.id"]
        ),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("workspace_id", "id"),
    )
    # 제안과 그때 계산에 쓴 값
    op.create_table(
        "suggestions",
        row_id(),
        sa.Column("workspace_id", sa.BigInteger(), nullable=False),
        sa.Column("product_id", sa.BigInteger(), nullable=False),
        sa.Column("status", sa.Text(), server_default="open", nullable=False),
        sa.Column("basis", sa.Text(), nullable=False),
        sa.Column("inputs", postgresql.JSONB(), nullable=False),
        sa.Column("result", postgresql.JSONB(), nullable=False),
        sa.Column("suggested_qty", sa.BigInteger(), nullable=False),
        sa.Column("final_qty", sa.BigInteger(), nullable=True),
        sa.Column("data_as_of", sa.Date(), nullable=True),
        sa.Column("computed_on", sa.Date(), nullable=False),
        sa.Column("responded_at", sa.DateTime(timezone=True), nullable=True),
        created_at(),
        sa.CheckConstraint(
            "basis IN ('due', 'weekend_ahead', 'soon', 'moved')", name="ck_suggestions_basis"
        ),
        sa.CheckConstraint(
            "status IN ('open', 'approved', 'held', 'ended', 'replaced')",
            name="ck_suggestions_status",
        ),
        sa.CheckConstraint(
            "suggested_qty >= 0 AND final_qty >= 0", name="ck_suggestions_not_negative"
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id", "product_id"], ["products.workspace_id", "products.id"]
        ),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("workspace_id", "id"),
    )
    # 열린 제안은 상품마다 하나
    op.create_index(
        "uq_suggestions_open_product",
        "suggestions",
        ["workspace_id", "product_id"],
        unique=True,
        postgresql_where=sa.text("status = 'open'"),
    )
    # 발주서의 상품 줄
    op.create_table(
        "purchase_order_lines",
        row_id(),
        sa.Column("workspace_id", sa.BigInteger(), nullable=False),
        sa.Column("order_id", sa.BigInteger(), nullable=False),
        sa.Column("product_id", sa.BigInteger(), nullable=False),
        sa.Column("suggestion_id", sa.BigInteger(), nullable=True),
        sa.Column("qty", sa.BigInteger(), nullable=False),
        sa.Column("unit_price", sa.BigInteger(), nullable=True),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("due_on", sa.Date(), nullable=True),
        sa.Column("due_state", sa.Text(), nullable=True),
        sa.Column("due_answered_on", sa.Date(), nullable=True),
        sa.Column("version", sa.BigInteger(), server_default="1", nullable=False),
        created_at(),
        sa.CheckConstraint(
            "due_state IN ('estimated', 'confirmed', 'unknown')",
            name="ck_purchase_order_lines_due_state",
        ),
        sa.CheckConstraint(
            "status IN ('approved', 'ordered', 'received', 'closed', 'cancelled')",
            name="ck_purchase_order_lines_status",
        ),
        sa.CheckConstraint("qty > 0", name="ck_purchase_order_lines_qty"),
        sa.CheckConstraint("unit_price >= 0", name="ck_purchase_order_lines_unit_price"),
        sa.ForeignKeyConstraint(
            ["workspace_id", "order_id"], ["purchase_orders.workspace_id", "purchase_orders.id"]
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id", "product_id"], ["products.workspace_id", "products.id"]
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id", "suggestion_id"], ["suggestions.workspace_id", "suggestions.id"]
        ),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("workspace_id", "id"),
    )
    # 발주서의 줄 찾기
    op.create_index(
        "ix_purchase_order_lines_order",
        "purchase_order_lines",
        ["workspace_id", "order_id"],
    )
    # 상품의 오는 중 찾기
    op.create_index(
        "ix_purchase_order_lines_product",
        "purchase_order_lines",
        ["workspace_id", "product_id"],
    )
    # 아직 주문하지 않은 줄은 상품마다 하나
    op.create_index(
        "uq_purchase_order_lines_approved_product",
        "purchase_order_lines",
        ["workspace_id", "product_id"],
        unique=True,
        postgresql_where=sa.text("status = 'approved'"),
    )
    # 제안 하나로는 주문 줄 하나(취소한 줄은 세지 않는다)
    op.create_index(
        "uq_purchase_order_lines_suggestion",
        "purchase_order_lines",
        ["workspace_id", "suggestion_id"],
        unique=True,
        postgresql_where=sa.text("status <> 'cancelled'"),
    )
    # 상품 줄이 바뀐 이력(더하기만)
    op.create_table(
        "order_line_events",
        row_id(),
        sa.Column("workspace_id", sa.BigInteger(), nullable=False),
        sa.Column("line_id", sa.BigInteger(), nullable=False),
        sa.Column("version", sa.BigInteger(), nullable=False),
        sa.Column("action", sa.Text(), nullable=False),
        sa.Column("before", postgresql.JSONB(), nullable=False),
        sa.Column("reverses_version", sa.BigInteger(), nullable=True),
        sa.Column("created_by", sa.BigInteger(), nullable=False),
        created_at(),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"]),
        sa.ForeignKeyConstraint(
            ["workspace_id", "line_id"],
            ["purchase_order_lines.workspace_id", "purchase_order_lines.id"],
        ),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("line_id", "version"),
    )
    # 재고 이력(더하기만)
    op.create_table(
        "stock_events",
        row_id(),
        sa.Column("workspace_id", sa.BigInteger(), nullable=False),
        sa.Column("product_id", sa.BigInteger(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("quantity", sa.BigInteger(), nullable=False),
        sa.Column("shelf_qty", sa.BigInteger(), nullable=True),
        sa.Column("unshipped_qty", sa.BigInteger(), nullable=True),
        sa.Column("rejected_qty", sa.BigInteger(), nullable=True),
        sa.Column("order_line_id", sa.BigInteger(), nullable=True),
        sa.Column("in_count_event_id", sa.BigInteger(), nullable=True),
        sa.Column("happened_on", sa.Date(), nullable=False),
        sa.Column("date_known", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("happened_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("batch_id", sa.Uuid(), nullable=True),
        sa.Column("reverses_id", sa.BigInteger(), nullable=True),
        sa.Column("created_by", sa.BigInteger(), nullable=False),
        created_at(),
        sa.CheckConstraint(
            "(kind = 'void') = (reverses_id IS NOT NULL) AND (kind <> 'void' OR quantity = 0)",
            name="ck_stock_events_void",
        ),
        sa.CheckConstraint(
            "kind <> 'count' OR (shelf_qty IS NOT NULL AND unshipped_qty IS NOT NULL)",
            name="ck_stock_events_count_parts",
        ),
        sa.CheckConstraint("kind IN ('count', 'receipt', 'void')", name="ck_stock_events_kind"),
        sa.CheckConstraint(
            "quantity >= 0 AND shelf_qty >= 0 AND unshipped_qty >= 0 AND rejected_qty >= 0",
            name="ck_stock_events_not_negative",
        ),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"]),
        sa.ForeignKeyConstraint(
            ["workspace_id", "in_count_event_id"], ["stock_events.workspace_id", "stock_events.id"]
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id", "order_line_id"],
            ["purchase_order_lines.workspace_id", "purchase_order_lines.id"],
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id", "product_id"], ["products.workspace_id", "products.id"]
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id", "reverses_id"], ["stock_events.workspace_id", "stock_events.id"]
        ),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("reverses_id"),
        sa.UniqueConstraint("workspace_id", "id"),
    )
    # 주문별 도착 찾기
    op.create_index(
        "ix_stock_events_order_line",
        "stock_events",
        ["workspace_id", "order_line_id"],
    )
    # 상품별 이력 찾기
    op.create_index(
        "ix_stock_events_product",
        "stock_events",
        ["workspace_id", "product_id", "id"],
    )
    # 이력을 지키는 장치. 고치는 것은 늘 막고, 지우는 것은 탈퇴로 정해 둔 사업장만 허락한다.
    # 탈퇴 처리는 같은 트랜잭션에서 SET LOCAL app.purge_workspace = '사업장 번호'를 먼저 한다
    op.execute("""
        CREATE FUNCTION keep_history() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'DELETE'
               AND OLD.workspace_id::text = current_setting('app.purge_workspace', true) THEN
                RETURN OLD;
            END IF;
            RAISE EXCEPTION '이력은 고치거나 지울 수 없어요';
        END $$
    """)
    for table in HISTORY_TABLES:  # 두 이력 표에 같은 장치를 단다
        op.execute(
            f"CREATE TRIGGER keep_history BEFORE UPDATE OR DELETE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION keep_history()"
        )
        # TRUNCATE(표를 통째로 비우기)는 줄마다 보지 않으므로 따로 막는다
        op.execute(
            f"CREATE TRIGGER keep_history_all BEFORE TRUNCATE ON {table} "
            "FOR EACH STATEMENT EXECUTE FUNCTION keep_history()"
        )


def downgrade() -> None:
    # 가리키는 표부터 거꾸로 지운다. 색인과 장치는 표와 함께 사라진다
    op.drop_table("stock_events")
    op.drop_table("order_line_events")
    op.drop_table("purchase_order_lines")
    op.drop_table("suggestions")
    op.drop_table("purchase_orders")
    op.drop_table("products")
    op.drop_table("login_sessions")
    op.drop_table("suppliers")
    op.drop_table("request_keys")
    op.drop_table("product_groups")
    op.drop_table("memberships")
    op.drop_table("workspaces")
    op.drop_table("users")
    op.execute("DROP FUNCTION keep_history()")  # 장치가 부르던 함수도 지운다
