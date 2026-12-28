"""주문하는 모습을 보고 물은 것의 답. 01 문서 8-1절."""

from sqlalchemy import CheckConstraint, ForeignKey, UniqueConstraint  # 조건, 외래 키, 겹침 막기
from sqlalchemy.orm import Mapped, mapped_column  # 표의 칸

from app.db import Base  # 모든 표의 부모
from app.models.base import Owned, one_of, own_key, same_workspace


class LearnedAnswer(Owned, Base):
    """ "앞으로 8일로 계산할까요?"의 답 하나. 물을지는 매번 다시 계산하므로 질문은 저장하지 않는다."""

    __tablename__ = "learned_answers"
    __table_args__ = (
        own_key(),
        same_workspace("supplier_id", "suppliers"),
        same_workspace("product_id", "products"),
        one_of("ck_learned_answers_kind", "kind", "late", "early", "weekend", "span", "sales"),
        one_of("ck_learned_answers_answer", "answer", "yes", "no", "undone", "kept", "cancelled"),
        # 하루 판매량만 상품마다 배우고, 나머지는 거래처마다 배운다
        CheckConstraint(
            "(kind = 'sales') = (product_id IS NOT NULL)"
            " AND (kind = 'sales') = (supplier_id IS NULL)",
            name="ck_learned_answers_target",
        ),
        UniqueConstraint("workspace_id", "kind", "evidence"),  # 같은 일로는 한 번만 답한다
    )

    kind: Mapped[str]  # late 늦음, early 빨라짐, weekend 주말에도 옴, span 며칠치, sales 판매량
    supplier_id: Mapped[int | None]  # 어느 거래처의 값인지
    product_id: Mapped[int | None]  # 어느 상품의 값인지
    evidence: Mapped[str]  # 무엇을 보고 물었는지: "batch:도착 묶음", "order:12", "count:345"
    evidence_before: Mapped[str | None]  # "연속 두 번"을 보고 물었으면 앞의 것
    # "네"면 바꾼 칸의 원래 값이고, 사업장 값을 쓰던 칸은 null 그대로다. "아니요"면 그때 쓰던 값
    before: Mapped[dict]
    after: Mapped[dict]  # 물어본 새 값
    # yes 네, no 이번만이나 아니요, undone "네"를 되돌림, cancelled 주문을 취소해서 돌아감,
    # kept 그 칸을 직접 저장했거나 새 "네"가 바꿔서 더는 되돌리지 않음
    answer: Mapped[str]
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))  # 답한 사람
