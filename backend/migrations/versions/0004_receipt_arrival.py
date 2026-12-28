"""도착을 되돌리면 적었던 것을 그대로 다시 열 수 있게, 끝낼 때 적은 내용을 남긴다.

이 변경 번호: 0004
앞 변경 번호: 0003

칸의 뜻은 app/models에 적었다.
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 이 칸이 생기기 전의 도착에는 남은 내용이 없어서 비워 둔다
    op.add_column("receipts", sa.Column("arrival", postgresql.JSONB(), nullable=True))


def downgrade() -> None:
    op.drop_column("receipts", "arrival")
