"""거래처의 쉬는 날과 수정 이력을 저장한다."""

import sqlalchemy as sa  # 표를 적는 도구
from alembic import op  # DB 표를 만드는 도구

revision = "0015"  # 이 변경 번호
down_revision = "0014"  # 계정 변경 뒤에 이어 붙인다
branch_labels = None  # 따로 붙이는 이름 없음
depends_on = None  # 다른 변경에 의존하지 않는다


def upgrade() -> None:
    """쉬는 날 표를 만든다."""
    op.create_table(
        "supplier_closures",  # 쉬는 날 이력
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), primary_key=True),  # 줄 번호
        sa.Column("workspace_id", sa.BigInteger(), sa.ForeignKey("workspaces.id"), nullable=False),
        sa.Column("supplier_id", sa.BigInteger(), nullable=False),  # 거래처 번호
        sa.Column("previous_id", sa.BigInteger(), unique=True),  # 고치기 전 줄 번호
        sa.Column("start_on", sa.Date(), nullable=False),  # 쉬는 첫날
        sa.Column("end_on", sa.Date(), nullable=False),  # 쉬는 끝날
        sa.Column("deleted", sa.Boolean(), nullable=False),  # 지운 상태
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("workspace_id", "id"),  # 사업장과 줄 번호로 찾는다
        sa.ForeignKeyConstraint(  # 같은 사업장의 거래처만 가리킨다
            ["workspace_id", "supplier_id"], ["suppliers.workspace_id", "suppliers.id"],
        ),
        sa.ForeignKeyConstraint(  # 같은 사업장의 이력만 가리킨다
            ["workspace_id", "previous_id"], ["supplier_closures.workspace_id", "supplier_closures.id"],
        ),
        sa.CheckConstraint("end_on >= start_on", name="ck_supplier_closures_range"),  # 앞뒤 검사
    )
    op.create_index(  # 거래처의 이력을 한꺼번에 찾는다
        "ix_supplier_closures_supplier", "supplier_closures", ["workspace_id", "supplier_id"],
    )
    op.execute(  # 계정 자료를 지울 때만 원본 기록을 지울 수 있다
        "CREATE TRIGGER keep_history BEFORE UPDATE OR DELETE ON supplier_closures "  # 원본 줄 보호
        "FOR EACH ROW EXECUTE FUNCTION keep_history()"  # 공통 이력 보호 규칙
    )
    op.execute(  # 표를 비우는 명령도 막는다
        "CREATE TRIGGER keep_history_all BEFORE TRUNCATE ON supplier_closures "  # 전체 이력 보호
        "FOR EACH STATEMENT EXECUTE FUNCTION keep_history()"  # 공통 이력 보호 규칙
    )


def downgrade() -> None:
    """이 변경에서 만든 표를 뺀다."""
    op.drop_table("supplier_closures")  # 쉬는 날 표 제거
