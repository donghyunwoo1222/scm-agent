"""설정과 탈퇴 대기 날짜."""

import sqlalchemy as sa  # 날짜 칸
from alembic import op  # 표 변경

revision = "0014"  # 맡은 변경 번호
down_revision = "0010"  # 기준 변경 번호
branch_labels = None  # 갈래 없음
depends_on = None  # 다른 변경 없음


def upgrade() -> None:  # 탈퇴 날짜를 더한다
    op.add_column("workspaces", sa.Column("withdrawn_on", sa.Date(), nullable=True))  # 기존은 유지


def downgrade() -> None:  # 날짜 칸만 되돌린다
    op.drop_column("workspaces", "withdrawn_on")  # 업무 자료는 그대로 둔다
