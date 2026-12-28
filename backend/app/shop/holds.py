"""보류: 나중에, 이번만 빼기, 거래처에 물건이 없어요. 01 문서 6-3절."""

from collections.abc import Iterable  # 차례로 꺼낼 수 있는 것
from datetime import date, timedelta  # 날짜와 날수
from typing import Literal, Self  # 정해 둔 값만 받게 하는 타입, 자기 자신 타입

from fastapi import APIRouter  # 주소 묶음
from pydantic import BaseModel, model_validator  # 요청 내용의 모양, 칸을 함께 확인하기
from sqlalchemy.orm import Session  # DB 작업 단위

from app import clock  # 지금 시각
from app.auth.session import Me  # 로그인한 사람
from app.clock import seoul_today  # 한국 날짜로 오늘
from app.db import DB  # 요청마다 빌리는 DB 작업 단위
from app.idempotency import RunOnce  # 한 번만 처리하기
from app.models import ProductHold  # 보류 표
from app.shop.facts import read_shop  # 상품에 대해 읽고 계산한 것
from app.shop.fields import Id, Rows, invalid  # 칸의 조건
from app.shop.suggestions import close_open  # 열린 제안에 답 적기
from app.tenant import scoped  # 우리 사업장 것만 찾는 시작점

router = APIRouter(prefix="/api")  # 모든 주소가 /api로 시작한다

ASK_AGAIN_DAYS = 7  # 물건이 언제 들어올지 모르면 이만큼 뒤에 다시 묻는다 [임시]


class HoldIn(BaseModel):
    """미룰 상품과 이유."""

    product_ids: Rows[Id]
    reason: Literal["later", "skip_once", "supplier_out"]
    until_on: date | None = None  # 물건이 다시 들어오는 날

    @model_validator(mode="after")
    def check_until(self) -> Self:
        """들어오는 날은 "거래처에 물건이 없어요"에만 적는다."""
        if self.until_on and self.reason != "supplier_out":
            raise ValueError("다시 들어오는 날은 거래처에 물건이 없을 때만 적어 주세요")
        return self


class HoldEnd(BaseModel):
    """다시 제안받을 상품."""

    product_ids: Rows[Id]


def start_holds(
    db: Session,
    workspace_id: int,
    product_ids: list[int],
    reason: str,
    today: date,
    until_on: date | None,
) -> None:
    """상품의 제안을 멈춘다. 앞의 보류가 있으면 끝내고 새로 적는다."""
    if until_on and until_on <= today:
        raise invalid("until_on", "다시 들어오는 날은 내일부터 적을 수 있어요")
    if reason == "supplier_out" and until_on is None:  # 날을 모르면
        until_on = today + timedelta(days=ASK_AGAIN_DAYS)
    end_holds(db, workspace_id, product_ids)
    close_open(db, workspace_id, product_ids, "held")  # 보고 있던 제안에는 보류라고 적는다
    db.add_all(
        ProductHold(
            workspace_id=workspace_id,
            product_id=product_id,
            reason=reason,
            held_on=today,
            until_on=until_on,
        )
        for product_id in product_ids
    )


def end_holds(
    db: Session,
    workspace_id: int,
    product_ids: Iterable[int],
    reasons: Iterable[str] = ("later", "skip_once", "supplier_out"),
) -> None:
    """끝나지 않은 보류를 끝낸다."""
    for hold in db.scalars(
        scoped(workspace_id, ProductHold).where(
            ProductHold.ended_at.is_(None),
            ProductHold.product_id.in_(product_ids),
            ProductHold.reason.in_(reasons),
        )
    ):
        hold.ended_at = clock.now()
    db.flush()  # 보류는 상품마다 하나뿐이라, 새로 넣기 전에 먼저 끝내야 한다


@router.post("/holds")
def hold(body: HoldIn, me: Me, db: DB, once: RunOnce) -> dict:
    """고른 상품을 미룬다."""

    def work() -> dict:
        today = seoul_today()
        read_shop(db, me.workspace_id, today, body.product_ids)  # 없는 상품이 있으면 404
        start_holds(db, me.workspace_id, body.product_ids, body.reason, today, body.until_on)
        return {"ok": True}

    return once(body, work)


@router.post("/holds/end")
def end(body: HoldEnd, me: Me, db: DB, once: RunOnce) -> dict:
    """미룬 것을 그만둔다. 다음에 오늘 화면을 열 때 다시 계산한다."""

    def work() -> dict:
        read_shop(db, me.workspace_id, seoul_today(), body.product_ids)  # 없는 상품이 있으면 404
        end_holds(db, me.workspace_id, body.product_ids)
        return {"ok": True}

    return once(body, work)
