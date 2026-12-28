"""보류한 상품, 도착을 세던 수량, 이력의 묶음 번호를 더한다.

이 변경 번호: 0002
앞 변경 번호: 0001

칸의 뜻은 app/models에 적었다.
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def own_columns() -> list[sa.Column]:
    """업무 표에 늘 있는 칸: 번호와 사업장."""
    return [
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("workspace_id", sa.BigInteger(), nullable=False),
    ]


def created_at() -> sa.Column:
    """줄을 만든 시각 칸."""
    return sa.Column(
        "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
    )


def upgrade() -> None:
    # 도착 '끝내기' 한 번에 함께 바뀐 줄들의 묶음
    op.add_column("order_line_events", sa.Column("batch_id", sa.Uuid(), nullable=True))
    # 제안을 잠시 멈춘 상품
    op.create_table(
        "product_holds",
        *own_columns(),
        sa.Column("product_id", sa.BigInteger(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("held_on", sa.Date(), nullable=False),
        sa.Column("until_on", sa.Date(), nullable=True),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        created_at(),
        sa.CheckConstraint(
            "reason IN ('later', 'skip_once', 'supplier_out')", name="ck_product_holds_reason"
        ),
        sa.CheckConstraint(
            "(reason = 'supplier_out') = (until_on IS NOT NULL)", name="ck_product_holds_until"
        ),
        sa.CheckConstraint("until_on > held_on", name="ck_product_holds_until_after"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"]),
        sa.ForeignKeyConstraint(
            ["workspace_id", "product_id"], ["products.workspace_id", "products.id"]
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    # 끝나지 않은 보류는 상품마다 하나
    op.create_index(
        "uq_product_holds_active_product",
        "product_holds",
        ["workspace_id", "product_id"],
        unique=True,
        postgresql_where=sa.text("ended_at IS NULL"),
    )
    # 도착한 물건을 세던 수량. 발주서마다 하나
    op.create_table(
        "receipt_drafts",
        *own_columns(),
        sa.Column("order_id", sa.BigInteger(), nullable=False),
        sa.Column("content", postgresql.JSONB(), nullable=False),
        created_at(),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"]),
        sa.ForeignKeyConstraint(
            ["workspace_id", "order_id"], ["purchase_orders.workspace_id", "purchase_orders.id"]
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("workspace_id", "order_id"),
    )


def downgrade() -> None:
    # 만든 순서의 거꾸로 지운다
    op.drop_table("receipt_drafts")
    op.drop_table("product_holds")
    op.drop_column("order_line_events", "batch_id")
