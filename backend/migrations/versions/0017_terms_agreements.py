"""이용약관에 동의한 기록을 적는 표."""

import sqlalchemy as sa  # 표의 칸과 조건
from alembic import op  # 표 만들기와 되돌리기

revision = "0017"  # 이 변경 번호
down_revision = "0016"  # 앞 변경 번호
branch_labels = None  # 한 갈래로만 고친다
depends_on = None  # 따로 기다릴 변경은 없다


def upgrade() -> None:
    """사람마다 약관의 판마다 한 줄씩 적는다."""
    op.create_table(
        "terms_agreements",  # 동의 기록
        sa.Column("workspace_id", sa.BigInteger(), primary_key=True),  # 사업장
        sa.Column("user_id", sa.BigInteger(), primary_key=True),  # 동의한 사람
        sa.Column("version", sa.BigInteger(), primary_key=True),  # 약관의 판
        sa.Column("agreed_at", sa.DateTime(timezone=True), nullable=False),  # 동의한 시각
        sa.ForeignKeyConstraint(  # 계정을 지우면 기록도 함께 지운다
            ["workspace_id", "user_id"],
            ["memberships.workspace_id", "memberships.user_id"],
            ondelete="CASCADE",
        ),
    )


def downgrade() -> None:
    """동의 기록 표를 없앤다."""
    op.drop_table("terms_agreements")
