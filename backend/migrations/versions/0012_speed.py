"""판매 속도를 물어 본 기록을 더한다. 앞 변경 번호는 0010이다."""

import sqlalchemy as sa  # 표와 칸을 정의한다
from alembic import op  # DB 변경을 적용한다
from sqlalchemy.dialects.postgresql import JSONB  # 계산을 묶어 저장한다

revision = "0012"  # 이 변경 번호
down_revision = "0010"  # 앞 변경 번호
branch_labels = None  # 가지 이름은 없다
depends_on = None  # 따로 먼저 적용할 변경은 없다


def upgrade() -> None:
    """판매 속도 질문 표를 만든다."""
    op.create_table(
        "speed_proposals",  # 질문과 답을 보관할 표
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), primary_key=True),  # 질문 번호
        sa.Column("workspace_id", sa.BigInteger(), sa.ForeignKey("workspaces.id"), nullable=False),  # 사업장
        sa.Column("product_id", sa.BigInteger(), nullable=False),  # 물어 본 상품
        sa.Column("direction", sa.Text(), nullable=False),  # 빨라짐 또는 느려짐
        sa.Column("since", sa.Date(), nullable=False),  # 최근 판매 기간의 시작
        sa.Column("last_on", sa.Date(), nullable=False),  # 판매 자료 기준일
        sa.Column("compared", JSONB(), nullable=False),  # 처음 보여 준 두 계산
        sa.Column("answer", sa.Text()),  # 네 또는 아니요
        sa.Column("answered_on", sa.Date()),  # 답한 날
        sa.Column("told_on", sa.Date()),  # 알림을 보낸 날
        sa.Column("closed_on", sa.Date()),  # 더는 묻지 않게 된 날
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),  # 만든 시각
        sa.ForeignKeyConstraint(["workspace_id", "product_id"], ["products.workspace_id", "products.id"]),
        sa.CheckConstraint("direction IN ('up', 'down')", name="ck_speed_direction"),
        sa.CheckConstraint("answer IN ('yes', 'no')", name="ck_speed_answer"),
    )
    op.create_index("ix_speed_workspace_product", "speed_proposals", ["workspace_id", "product_id"])


def downgrade() -> None:
    """추가한 표를 되돌린다."""
    op.drop_table("speed_proposals")  # 이 변경에서 만든 표다
