"""도착 '끝내기' 한 번을 적는 표를 더한다.

이 변경 번호: 0003
앞 변경 번호: 0002

칸의 뜻은 app/models에 적었다.
"""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "receipts",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("workspace_id", sa.BigInteger(), nullable=False),
        sa.Column("order_id", sa.BigInteger(), nullable=False),
        sa.Column("batch_id", sa.Uuid(), nullable=False),
        sa.Column("message", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"]),
        sa.ForeignKeyConstraint(
            ["workspace_id", "order_id"], ["purchase_orders.workspace_id", "purchase_orders.id"]
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("workspace_id", "batch_id"),
    )
    # 발주서의 마지막 도착 찾기
    op.create_index("ix_receipts_order", "receipts", ["workspace_id", "order_id"])


def downgrade() -> None:
    op.drop_table("receipts")  # 색인도 표와 함께 사라진다
