"""매일 알림에 쓰는 칸. 받을지와 시간, 그날 보냈는지, 기기의 구독, 이미 알린 것.

이 변경 번호: 0005
앞 변경 번호: 0004

칸만 더한다. 칸의 뜻은 app/models에 적었다.
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("login_sessions", sa.Column("push", postgresql.JSONB(), nullable=True))
    op.create_index(
        "uq_login_sessions_push_endpoint",
        "login_sessions",
        [sa.text("(push ->> 'endpoint')")],
        unique=True,
    )
    op.add_column("workspaces", sa.Column("notify_on", sa.Boolean(), nullable=True))
    op.add_column("workspaces", sa.Column("notify_hour", sa.BigInteger(), nullable=True))
    op.create_check_constraint(
        "ck_workspaces_notify_hour", "workspaces", "notify_hour BETWEEN 7 AND 20"
    )
    op.add_column("workspaces", sa.Column("daily_on", sa.Date(), nullable=True))
    op.add_column("workspaces", sa.Column("urgent_on", sa.Date(), nullable=True))
    op.add_column("workspaces", sa.Column("seen_on", sa.Date(), nullable=True))
    op.add_column(
        "products",
        sa.Column("urgent_told", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )
    op.add_column("purchase_order_lines", sa.Column("due_told_on", sa.Date(), nullable=True))


def downgrade() -> None:
    op.drop_column("purchase_order_lines", "due_told_on")
    op.drop_column("products", "urgent_told")
    op.drop_constraint("ck_workspaces_notify_hour", "workspaces")
    for column in ("seen_on", "urgent_on", "daily_on", "notify_hour", "notify_on"):
        op.drop_column("workspaces", column)
    op.drop_index("uq_login_sessions_push_endpoint", "login_sessions")
    op.drop_column("login_sessions", "push")
