"""판매 속도 질문을 만들고 답을 남긴다."""

from dataclasses import replace  # 저장 없이 계산 조건만 바꾼다
from datetime import date, timedelta  # 날짜와 날수
from math import ceil  # 올림

from fastapi import APIRouter  # 주소 묶음
from pydantic import BaseModel, StrictBool  # 답의 칸과 네/아니요 값
from sqlalchemy import or_  # 여러 조건 중 하나
from sqlalchemy.orm import Session  # DB 작업 단위

from app.auth.session import Me  # 로그인한 사람
from app.calc.speed import Speed, detect_speed  # 판매량을 비교한다
from app.clock import seoul_today  # 한국 날짜로 오늘
from app.db import DB  # 요청마다 빌리는 DB 작업 단위
from app.errors import AppError  # 화면에 전달할 업무 오류
from app.idempotency import RunOnce  # 같은 답을 한 번만 저장한다
from app.models import Product, SpeedProposal  # 상품과 질문 표
from app.shop.facts import DUE, Facts, read_shop  # 상품과 발주 계산에 쓰는 값
from app.shop.fields import Id  # 저장할 수 있는 번호
from app.shop.suggestions import refresh_suggestions  # 새 속도로 열린 발주 제안을 맞춘다
from app.shop.views import daily_text, item_key  # 판매량 표시와 상품 이름
from app.tenant import get_owned, scoped  # 로그인한 사업장의 기록만 읽는다

router = APIRouter(prefix="/api")  # 모든 주소가 /api로 시작한다
QUIET_DAYS = 14  # 거절한 방향을 다시 묻기까지 쉬는 날수 [임시]


class Answer(BaseModel):
    """오늘 화면에서 누른 답."""

    proposal_id: Id  # 화면에 보였던 질문
    yes: StrictBool  # 네 또는 아니요


def candidate(facts: Facts) -> Speed | None:
    """지금 파는 상품에 새 속도를 물을 수 있는지 본다."""
    if facts.product.status == "stopped":
        return None  # 판매를 그만둔 상품은 묻지 않는다
    if facts.set_pending:
        return None  # 낱개인지 세트인지 모르면 속도도 모른다
    found = detect_speed(facts.stock_sales, facts.stockouts, facts.today)  # 재고와 같은 단위의 실제 판매만 본다
    if found and facts.speed and facts.speed_places and found.direction == facts.speed.direction:
        return None  # 아직 쓰고 있는 방향을 다시 묻지 않는다
    return found


def preview(facts: Facts) -> dict:
    """하루 판매량, 발주점, 오늘 주문할 수량을 펼친다."""
    point, plan = facts.reorder_point, facts.usual  # 실제 제안과 같은 계산을 쓴다
    return {
        "daily_text": None if facts.daily is None else daily_text(facts.daily, facts.unit_label),  # 하루 판매량
        "reorder_point": None if point is None else ceil(point),  # 발주를 권할 재고. 상품 화면처럼 올린다
        "order_qty": None if plan is None else plan.result.order_qty if plan.basis in DUE else 0,
    }


def compared(facts: Facts, row: SpeedProposal) -> dict:
    """같은 현재 자료에서 속도만 바꾸어 두 결과를 만든다."""
    return {
        "original": preview(replace(facts, speed=None)),  # 원래 30일 계산
        "adjusted": preview(replace(facts, speed=row)),  # 새 속도로 한 계산
    }


def valid(facts: Facts, row: SpeedProposal, found: Speed | None) -> bool:
    """이 질문이 지금 자료로도 같은 방향이고 계산할 날짜가 남았는지 본다."""
    return bool(
        found and found.direction == row.direction and replace(facts, speed=row).speed_places
    )


def refresh_speeds(
    db: Session, workspace_id: int, today: date, shop: dict[int, Facts]
) -> list[SpeedProposal]:
    """사업장이 잠긴 동안 질문을 맞춘다. 앞에 물어 본 기록은 남겨 둔다."""
    open_rows = {}  # 상품마다 아직 내놓은 질문
    quiet = set()  # 거절한 상품과 방향
    rows = scoped(workspace_id, SpeedProposal).where(
        SpeedProposal.product_id.in_(shop),  # 이 화면에서 읽은 상품만 본다
        or_(
            SpeedProposal.answer.is_(None) & SpeedProposal.closed_on.is_(None),  # 대기 중
            (SpeedProposal.answer == "no")  # 거절이 쉬는 기간 안에 있다
            & (SpeedProposal.answered_on > today - timedelta(days=QUIET_DAYS)),
        ),
    )
    for row in db.scalars(rows):  # 사업장 전체를 한 번에 읽는다
        if row.answer == "no":
            quiet.add((row.product_id, row.direction))  # 반대 방향에는 적용하지 않는다
        else:
            open_rows[row.product_id] = row  # 같은 질문을 다시 쓰기 위해 보관한다

    pending = []  # 오늘 내놓을 질문
    for product_id, facts in shop.items():
        found = candidate(facts)  # 지금 물을 만한 판매 변화
        if found and (product_id, found.direction) in quiet:
            found = None  # 거절한 날부터 14일이 지나야 묻는다
        row = open_rows.get(product_id)  # 앞에서 물은 질문을 먼저 본다
        if row and not valid(facts, row, found):
            row.closed_on = today  # 자료가 바뀐 질문을 거둔다
            row = None  # 바뀐 방향은 새 질문으로 만들 수 있다
        if row is None and found:
            row = SpeedProposal(  # 새 방향을 물을 때 증거와 계산을 남긴다
                workspace_id=workspace_id, product_id=product_id, direction=found.direction,
                since=found.since, last_on=found.last_on,
            )
            row.compared = {
                **compared(facts, row),  # 처음 권할 때의 원래 계산과 새 계산
                "usual": str(found.usual), "recent": str(found.recent),  # 정확한 기간별 평균
                "double": found.recent == found.usual * 2,  # 정확히 두 배인지
                "from_zero": found.usual == 0,  # 이전 평균이 0이면 배수로 말하지 않는다
            }
            db.add(row)  # 답과 알림을 이 줄에 더한다
        if row:
            pending.append(row)  # 같은 질문은 이전 알림 여부를 유지한다
    db.flush()  # 새 번호를 받아 화면에 보여 준다
    return pending


def speed_views(shop: dict[int, Facts], pending: list[SpeedProposal]) -> list[dict]:
    """답을 기다리는 질문과 아직 쓰고 있는 새 계산을 오늘에 보여 준다."""
    questions = {row.product_id: row for row in pending}  # 상품마다 현재 생긴 질문
    result = []  # 화면에 보여 줄 비교
    for product_id, facts in shop.items():
        if facts.product.status == "stopped":
            continue  # 판매를 멈춘 상품은 오늘 화면에서 뺀다
        row = questions.get(product_id) or (facts.speed if facts.speed_places else None)
        if row:
            result.append({
                **item_key(facts),  # 상품과 옵션 이름
                **compared(facts, row),  # 지금 자료로 계산한 비교
                "id": row.id, "direction": row.direction, "answer": row.answer,  # 질문과 답
                "since": row.since, "last_on": row.last_on,  # 제안에 쓴 자료 날짜
                "double": row.compared["double"], "from_zero": row.compared["from_zero"],
            })
    return result


@router.post("/products/{product_id}/speed")
def answer_speed(product_id: int, body: Answer, me: Me, db: DB, once: RunOnce) -> dict:
    """보였던 질문이 아직 유효할 때만 답을 저장한다."""

    def work() -> dict:
        today = seoul_today()  # 잠근 뒤 한국 날짜를 구한다
        product = get_owned(me.workspace_id, db, Product, product_id)  # 우리 상품인지 확인한다
        row = get_owned(me.workspace_id, db, SpeedProposal, body.proposal_id)  # 질문도 확인한다
        if row.product_id != product.id:
            raise AppError(404, "NOT_FOUND", "찾을 수 없어요")  # 다른 상품의 질문이다
        if row.answer is None and row.closed_on is None:  # 아직 열려 있는 질문만 다시 확인한다
            facts = read_shop(db, me.workspace_id, today, [product.id])[product.id]
            if valid(facts, row, candidate(facts)):
                row.answer = "yes" if body.yes else "no"  # 네나 아니요를 기록한다
                row.answered_on = today  # 제한은 대답한 날부터 센다
                if body.yes:
                    refresh_suggestions(db, me.workspace_id, today)  # 바로 새 속도로 계산한다
                return {"ok": True}  # 중복 요청에는 같은 답을 돌려준다
        raise AppError(409, "SPEED_CHANGED", "판매 자료가 달라졌어요. 화면을 다시 열어 주세요")

    return once(body, work)  # 잠그고 답과 요청 번호를 함께 저장한다
