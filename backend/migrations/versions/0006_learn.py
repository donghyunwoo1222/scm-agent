"""주문하는 모습을 보고 물은 것의 답을 남기는 표.

이 변경 번호: 0006
앞 변경 번호: 0005

칸의 뜻은 app/models/learn.py에 적었다.
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "learned_answers",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("workspace_id", sa.BigInteger(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("supplier_id", sa.BigInteger(), nullable=True),
        sa.Column("product_id", sa.BigInteger(), nullable=True),
        sa.Column("evidence", sa.Text(), nullable=False),
        sa.Column("evidence_before", sa.Text(), nullable=True),
        sa.Column("before", postgresql.JSONB(), nullable=False),
        sa.Column("after", postgresql.JSONB(), nullable=False),
        sa.Column("answer", sa.Text(), nullable=False),
        sa.Column("created_by", sa.BigInteger(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "kind IN ('late', 'early', 'weekend', 'span', 'sales')", name="ck_learned_answers_kind"
        ),
        sa.CheckConstraint(
            "answer IN ('yes', 'no', 'undone', 'kept', 'cancelled')",
            name="ck_learned_answers_answer",
        ),
        sa.CheckConstraint(
            "(kind = 'sales') = (product_id IS NOT NULL)"
            " AND (kind = 'sales') = (supplier_id IS NULL)",
            name="ck_learned_answers_target",
        ),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"]),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"]),
        sa.ForeignKeyConstraint(
            ["workspace_id", "supplier_id"], ["suppliers.workspace_id", "suppliers.id"]
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id", "product_id"], ["products.workspace_id", "products.id"]
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("workspace_id", "id"),
        sa.UniqueConstraint("workspace_id", "kind", "evidence"),
    )


def downgrade() -> None:
    op.drop_table("learned_answers")
