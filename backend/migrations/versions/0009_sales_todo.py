"""판매 파일을 넣은 뒤 물어본 답을 남긴다: 반품, 교환, 센 날의 판매.

이 변경 번호: 0009
앞 변경 번호: 0008

재고 이력에 종류 두 개(return, exchange)와 새로 보낸 수를 더하고, 센 날의 판매를 적는 표를 만든다.
칸의 뜻은 app/models/stock.py와 app/models/sales.py에 적었다.
"""

import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None

KIND = "ck_stock_events_kind"  # 종류의 조건
MINUS = "ck_stock_events_not_negative"  # 수량의 조건
PARTS = "quantity >= 0 AND shelf_qty >= 0 AND unshipped_qty >= 0 AND rejected_qty >= 0"


def replace_check(name: str, condition: str) -> None:
    """재고 이력의 조건 하나를 새것으로 바꾼다."""
    op.drop_constraint(name, "stock_events", type_="check")
    op.create_check_constraint(name, "stock_events", condition)


def upgrade() -> None:
    op.add_column("stock_events", sa.Column("sent_qty", sa.BigInteger(), nullable=True))
    replace_check(KIND, "kind IN ('count', 'receipt', 'return', 'exchange', 'void')")
    replace_check(MINUS, f"{PARTS} AND sent_qty >= 0")
    op.create_check_constraint(
        "ck_stock_events_sent", "stock_events", "(kind = 'exchange') = (sent_qty IS NOT NULL)"
    )
    op.create_table(
        "count_day_sales",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("workspace_id", sa.BigInteger(), nullable=False),
        sa.Column("count_event_id", sa.BigInteger(), nullable=False),
        sa.Column("channel", sa.Text(), nullable=False),
        sa.Column("sold_qty", sa.BigInteger(), nullable=False),
        sa.Column("qty", sa.BigInteger(), nullable=True),
        sa.Column("batch_id", sa.Uuid(), nullable=False),
        sa.Column("created_by", sa.BigInteger(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "channel IN ('smartstore', 'coupang')", name="ck_count_day_sales_channel"
        ),
        sa.CheckConstraint("qty BETWEEN 0 AND sold_qty", name="ck_count_day_sales_qty"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"]),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"]),
        sa.ForeignKeyConstraint(
            ["workspace_id", "count_event_id"], ["stock_events.workspace_id", "stock_events.id"]
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("workspace_id", "id"),
    )
    op.create_index(
        "ix_count_day_sales_count", "count_day_sales", ["workspace_id", "count_event_id"]
    )
    for name, when, each in (  # 0001의 이력 표와 같은 장치를 단다
        ("keep_history", "UPDATE OR DELETE", "ROW"),
        ("keep_history_all", "TRUNCATE", "STATEMENT"),
    ):
        op.execute(
            f"CREATE TRIGGER {name} BEFORE {when} ON count_day_sales "
            f"FOR EACH {each} EXECUTE FUNCTION keep_history()"
        )


def downgrade() -> None:
    # 반품이나 교환을 이미 적었으면 종류의 조건을 되돌릴 수 없어 멈춘다. 이력을 지우지는 않는다
    op.drop_table("count_day_sales")
    op.drop_constraint("ck_stock_events_sent", "stock_events", type_="check")
    replace_check(MINUS, PARTS)
    replace_check(KIND, "kind IN ('count', 'receipt', 'void')")
    op.drop_column("stock_events", "sent_qty")
