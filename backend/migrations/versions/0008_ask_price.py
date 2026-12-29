"""발주서가 가격부터 묻는 글로 시작했는지 적는 칸.

이 변경 번호: 0008
앞 변경 번호: 0007

칸만 더한다. 전에 만든 발주서는 모두 주문 글이었으므로 "아니요"가 된다.
"""

import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "purchase_orders",
        sa.Column("asks_price", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )


def downgrade() -> None:
    op.drop_column("purchase_orders", "asks_price")
