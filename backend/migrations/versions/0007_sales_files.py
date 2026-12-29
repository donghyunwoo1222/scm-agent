"""쇼핑몰 판매 파일에서 읽은 주문을 남기는 표 네 개와 사업장의 칸 두 개.

이 변경 번호: 0007
앞 변경 번호: 0006

칸의 뜻은 app/models/sales.py와 app/models/account.py에 적었다.
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

HISTORY_TABLES = ("sales_files", "sales_file_undos", "sales_lines")  # 고치거나 지울 수 없는 표


def owned() -> list[sa.Column]:
    """모든 표에 있는 번호와 사업장 번호."""
    return [
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("workspace_id", sa.BigInteger(), nullable=False),
    ]


def shared() -> list:
    """모든 표에 있는 만든 시각, 사업장 외래 키, 기본 키, 묶음 키."""
    return [
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("workspace_id", "id"),
    ]


def upgrade() -> None:
    op.add_column("workspaces", sa.Column("sales_key", sa.Text(), nullable=True))
    op.add_column("workspaces", sa.Column("sells_on", postgresql.JSONB(), nullable=True))
    op.create_table(
        "mall_items",
        *owned(),
        sa.Column("channel", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("option_name", sa.Text(), server_default="", nullable=False),
        sa.Column("product_id", sa.BigInteger(), nullable=True),
        sa.Column("same_as_id", sa.BigInteger(), nullable=True),
        *shared(),
        sa.CheckConstraint("channel IN ('smartstore', 'coupang')", name="ck_mall_items_channel"),
        sa.ForeignKeyConstraint(
            ["workspace_id", "product_id"], ["products.workspace_id", "products.id"]
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id", "same_as_id"], ["mall_items.workspace_id", "mall_items.id"]
        ),
        sa.UniqueConstraint("workspace_id", "channel", "name", "option_name"),
    )
    op.create_table(
        "sales_files",
        *owned(),
        sa.Column("channel", sa.Text(), nullable=False),
        sa.Column("from_on", sa.Date(), nullable=False),
        sa.Column("to_on", sa.Date(), nullable=False),
        sa.Column("missing", postgresql.JSONB(), server_default="[]", nullable=False),
        sa.Column("columns", postgresql.JSONB(), nullable=False),
        sa.Column("statuses", postgresql.JSONB(), server_default="{}", nullable=False),
        sa.Column("created_by", sa.BigInteger(), nullable=False),
        *shared(),
        sa.CheckConstraint("channel IN ('smartstore', 'coupang')", name="ck_sales_files_channel"),
        sa.CheckConstraint("from_on <= to_on", name="ck_sales_files_period"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"]),
    )
    op.create_table(
        "sales_file_undos",
        *owned(),
        sa.Column("file_id", sa.BigInteger(), nullable=False),
        sa.Column("created_by", sa.BigInteger(), nullable=False),
        *shared(),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"]),
        sa.ForeignKeyConstraint(
            ["workspace_id", "file_id"], ["sales_files.workspace_id", "sales_files.id"]
        ),
        sa.UniqueConstraint("workspace_id", "file_id"),
    )
    op.create_table(
        "sales_lines",
        *owned(),
        sa.Column("file_id", sa.BigInteger(), nullable=False),
        sa.Column("item_id", sa.BigInteger(), nullable=False),
        sa.Column("order_key", sa.Text(), nullable=False),
        sa.Column("sold_on", sa.Date(), nullable=False),
        sa.Column("sold_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("sold_qty", sa.BigInteger(), nullable=False),
        sa.Column("returned_qty", sa.BigInteger(), server_default="0", nullable=False),
        sa.Column("exchanged_qty", sa.BigInteger(), server_default="0", nullable=False),
        *shared(),
        sa.CheckConstraint(
            "sold_qty >= 0 AND returned_qty >= 0 AND exchanged_qty >= 0",
            name="ck_sales_lines_not_negative",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id", "file_id"], ["sales_files.workspace_id", "sales_files.id"]
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id", "item_id"], ["mall_items.workspace_id", "mall_items.id"]
        ),
        sa.UniqueConstraint("workspace_id", "file_id", "order_key"),
    )
    op.create_index("ix_sales_lines_sold", "sales_lines", ["workspace_id", "sold_on"])
    op.create_index("ix_sales_lines_item", "sales_lines", ["workspace_id", "item_id"])
    for table in HISTORY_TABLES:  # 0001의 이력 표와 같은 장치를 단다
        op.execute(
            f"CREATE TRIGGER keep_history BEFORE UPDATE OR DELETE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION keep_history()"
        )
        op.execute(
            f"CREATE TRIGGER keep_history_all BEFORE TRUNCATE ON {table} "
            "FOR EACH STATEMENT EXECUTE FUNCTION keep_history()"
        )


def downgrade() -> None:
    # 가리키는 표부터 거꾸로 지운다. 색인과 장치는 표와 함께 사라진다
    op.drop_table("sales_lines")
    op.drop_table("sales_file_undos")
    op.drop_table("sales_files")
    op.drop_table("mall_items")
    op.drop_column("workspaces", "sells_on")
    op.drop_column("workspaces", "sales_key")
