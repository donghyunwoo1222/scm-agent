"""계산한 제안을 저장한다. 열린 제안은 상품마다 하나다."""

from collections.abc import Iterable  # 차례로 꺼낼 수 있는 것
from datetime import date  # 날짜
from fractions import Fraction  # 소수 오차가 없는 분수

from fastapi.encoders import jsonable_encoder  # 날짜 같은 값을 JSON에 넣을 수 있게 바꾼다
from sqlalchemy.orm import Session  # DB 작업 단위

from app import clock  # 지금 시각
from app.models import Suggestion  # 제안 표
from app.shop.facts import DUE, Facts, Plan, read_shop  # 상품에 대해 읽고 계산한 것
from app.shop.views import places_view  # 파는 곳마다의 판매량
from app.tenant import scoped  # 우리 사업장 것만 찾는 시작점


def refresh_suggestions(db: Session, workspace_id: int, today: date) -> dict[int, Facts]:
    """모든 상품을 다시 계산해 열린 제안을 맞춘다. 읽은 것을 돌려줘 화면이 다시 읽지 않게 한다.

    부르는 쪽이 lock_workspace로 먼저 잠그고, 끝나면 commit한다.
    """
    shop = read_shop(db, workspace_id, today)
    for facts in shop.values():
        if facts.hold and not facts.on_hold:  # 끝나는 날이 된 보류는
            facts.hold.ended_at = clock.now()  # 끝났다고 적는다
    wanted = [facts for facts in shop.values() if facts.wanted]  # 오늘 제안할 상품
    replace_open(db, (facts for facts in shop.values() if not facts.wanted))  # 이제 필요 없는 것
    replace_open(db, wanted, keep=today)  # 어제까지의 것
    for facts in wanted:
        save_suggestion(db, facts, facts.usual)
    db.flush()  # 여기서 DB에 보낸다. 확정은 부른 쪽이 한다
    return shop


def replace_open(db: Session, many: Iterable[Facts], keep: date | None = None) -> None:
    """열린 제안을 '새 계산으로 바뀜'으로 닫는다. keep은 그대로 둘 계산 날짜다."""
    for facts in many:
        if facts.suggestion and facts.suggestion.computed_on != keep:
            facts.suggestion.status = "replaced"
            facts.suggestion = None  # 새로 넣어야 한다는 표시
    db.flush()  # 열린 제안은 하나뿐이라, 새로 넣기 전에 먼저 닫아야 한다


def save_suggestion(
    db: Session, facts: Facts, plan: Plan, final_qty: int | None = None
) -> Suggestion:
    """계산에 쓴 값과 결과를 남긴다. 오늘 열린 제안이 있으면 그 줄을 고친다.

    final_qty(사용자가 정한 수량)를 주면 승인한 것이다.
    """
    row = facts.suggestion
    if row is None:  # 오늘 처음이면 새 줄을 만든다
        row = Suggestion(workspace_id=facts.product.workspace_id, product_id=facts.product.id)
        db.add(row)
    as_text = {Fraction: str}  # 분수는 "20/3"처럼 글자로 남겨 값이 변하지 않게 한다
    row.status = "open" if final_qty is None else "approved"
    row.basis = plan.basis
    # 어느 거래처의 조건으로 계산했는지는 rule(걸리는 날, 주말)로 남는다
    row.inputs = jsonable_encoder(plan.given, custom_encoder=as_text)
    if facts.sold:  # "왜 170개였지?"에 답하려면 파는 곳마다의 값이 있어야 한다
        row.inputs["places"] = jsonable_encoder(places_view(facts))
    row.result = jsonable_encoder(plan.result, custom_encoder=as_text)
    row.suggested_qty = plan.result.order_qty  # 박스까지 맞춰 화면에 보여 준 수량
    row.final_qty = final_qty
    row.data_as_of = plan.given.data_as_of
    row.computed_on = facts.today
    row.responded_at = None if final_qty is None else clock.now()
    return row


def close_open(db: Session, workspace_id: int, product_ids: Iterable[int], status: str) -> None:
    """열린 제안을 닫는다. held 미룸, ended 그만 팔기, replaced 승인해 둔 것이 되살아남."""
    for row in db.scalars(
        scoped(workspace_id, Suggestion).where(
            Suggestion.status == "open", Suggestion.product_id.in_(product_ids)
        )
    ):
        row.status = status
        row.responded_at = None if status == "replaced" else clock.now()  # 바뀐 것은 답이 아니다
    db.flush()


def reopen(db: Session, row: Suggestion) -> None:
    """승인을 취소한 제안을 다시 대기로 돌린다."""
    # 때가 되기 전에 넣은 상품과 다른 곳으로 옮긴 상품은 열어 두지 않는다. 다시 계산에 맡긴다
    row.status = "open" if row.basis in DUE else "replaced"
    row.final_qty = row.responded_at = None  # 아직 답하지 않은 것으로 돌아간다
    db.flush()
