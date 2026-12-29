"""언제 그만 팔았는지와, "다시 파나요?"에 "아니요"라고 답한 날을 적는 칸.

이 변경 번호: 0010
앞 변경 번호: 0009

이미 그만 판 상품은 언제 멈췄는지 모른다. 오늘(한국 날짜) 멈춘 것으로 보아 앞으로의 판매만 묻는다.
"""

import sqlalchemy as sa
from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("products", sa.Column("stopped_on", sa.Date(), nullable=True))
    op.add_column("products", sa.Column("resell_no_on", sa.Date(), nullable=True))
    op.execute(
        "UPDATE products SET stopped_on = (now() AT TIME ZONE 'Asia/Seoul')::date"
        " WHERE status = 'stopped'"
    )


def downgrade() -> None:
    op.drop_column("products", "resell_no_on")
    op.drop_column("products", "stopped_on")
