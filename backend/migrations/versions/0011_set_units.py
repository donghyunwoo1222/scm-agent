"""상품의 세트 답변 이력을 적는 표."""

import sqlalchemy as sa  # 표의 칸과 조건
from alembic import op  # 표 만들기와 되돌리기

revision = "0011"  # 이 변경 번호
down_revision = "0010"  # 앞 변경 번호
branch_labels = None  # 한 갈래로만 고친다
depends_on = None  # 따로 기다릴 변경은 없다


def upgrade() -> None:
    """세트 답변 이력을 만들고 상품별로 읽을 수 있게 한다."""
    op.create_table(
        "product_set_rules",  # 저장할 답변 이력
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), primary_key=True),  # 답변 순서
        sa.Column("workspace_id", sa.BigInteger(), sa.ForeignKey("workspaces.id"), nullable=False),  # 사업장
        sa.Column("product_id", sa.BigInteger(), nullable=False),  # 어느 상품의 답인지
        sa.Column("unit", sa.Text(), nullable=False),  # 낱개 또는 세트
        sa.Column("per_sale", sa.BigInteger(), nullable=False),  # 한 건에 빠지는 수량
        sa.Column("effective_on", sa.Date()),  # 판매에 적용할 첫날
        sa.Column("count_event_id", sa.BigInteger()),  # 단위를 바꿀 때 센 기록
        sa.Column("incoming", sa.JSON()),  # 주문 줄별 남은 수량
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),  # 답한 시각
        sa.ForeignKeyConstraint(["workspace_id", "product_id"], ["products.workspace_id", "products.id"]),
        sa.ForeignKeyConstraint(["workspace_id", "count_event_id"], ["stock_events.workspace_id", "stock_events.id"]),
        sa.CheckConstraint("unit IN ('piece', 'set')", name="ck_product_set_rules_unit"),
        sa.CheckConstraint("per_sale > 0 AND (unit = 'piece' OR per_sale = 1)",
                           name="ck_product_set_rules_per_sale"),
    )
    op.create_index("ix_product_set_rules_product", "product_set_rules", ["workspace_id", "product_id", "id"])
    op.add_column("purchase_order_lines", sa.Column("stock_unit", sa.Text()))  # 주문한 단위


def downgrade() -> None:
    """이 변경에서 추가한 표를 되돌린다."""
    op.drop_table("product_set_rules")  # 표와 찾기 순서를 함께 없앤다
    op.drop_column("purchase_order_lines", "stock_unit")  # 주문 단위 칸을 되돌린다
