"""표들이 함께 쓰는 부분."""

from datetime import datetime  # 날짜와 시각

from sqlalchemy import (  # 표를 적는 도구
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    Identity,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column  # 표의 칸


class HasId:
    """번호와 만든 시각을 가진 표."""

    # sort_order는 표에서 보이는 칸 순서다. 번호를 맨 앞, 만든 시각을 맨 뒤에 둔다
    id: Mapped[int] = mapped_column(
        Identity(always=True), primary_key=True, sort_order=-2
    )  # DB가 매기는 번호
    created_at: Mapped[datetime] = mapped_column(
        server_default=func.now(), sort_order=1
    )  # 만든 시각


class Owned(HasId):
    """사업장의 업무 자료. 이 부모를 쓰는 표에는 늘 사업장 번호가 있다."""

    workspace_id: Mapped[int] = mapped_column(
        ForeignKey("workspaces.id"), sort_order=-1
    )  # 어느 사업장 것인지


def own_key() -> UniqueConstraint:
    """다른 표가 (사업장, 번호) 묶음으로 가리킬 수 있게 한다."""
    return UniqueConstraint("workspace_id", "id")


def same_workspace(column: str, table: str) -> ForeignKeyConstraint:
    """같은 사업장의 줄만 가리키게 하는 외래 키(다른 표의 줄을 가리키는 칸).

    번호만 걸면 A 사업장의 주문이 B 사업장의 상품을 가리킬 수 있다. 사업장 번호까지 묶으면
    DB가 거절한다.
    """
    return ForeignKeyConstraint(["workspace_id", column], [f"{table}.workspace_id", f"{table}.id"])


def one_of(name: str, column: str, *values: str) -> CheckConstraint:
    """정해 둔 글자만 들어가게 한다."""
    allowed = ", ".join(f"'{value}'" for value in values)  # 'open', 'approved' 처럼 이어 적는다
    return CheckConstraint(f"{column} IN ({allowed})", name=name)


def delivery_checks(table: str) -> list[CheckConstraint]:
    """사업장과 거래처가 함께 쓰는 날수 범위. 계산이 365일까지만 보므로 그 안으로 막는다."""
    return [
        CheckConstraint("lead_days BETWEEN 1 AND 365", name=f"ck_{table}_lead_days"),
        CheckConstraint("span_days BETWEEN 1 AND 365", name=f"ck_{table}_span_days"),
    ]
