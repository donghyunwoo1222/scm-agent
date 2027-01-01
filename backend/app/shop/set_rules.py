"""상품 이름에서 세트를 찾아 답변을 읽고 남긴다."""

import re  # 이름에서 수량 표시 찾기
from datetime import date  # 적용할 판매일
from typing import Literal  # 골라 쓸 두 단위

from pydantic import BaseModel  # 답변 칸 묶기
from sqlalchemy.orm import Session  # DB 작업 단위

from app.errors import AppError  # 답하지 않은 줄을 알린다
from app.models import ProductSetRule  # 답을 저장하는 표
from app.shop.fields import OrderQty, invalid  # 수량 범위와 잘못 적은 칸

SetUnit = Literal["piece", "set"]  # 낱개 또는 세트
SET_QUESTION = "재고를 낱개로 세나요, 세트로 세나요?"  # 센 줄에서 보여 줄 질문
COUNT_IN_NAME = re.compile(  # 개수 표시나 1+1을 찾는다
    r"(?<!\d)([1-9]\d*)\s*(?:개|입|매|켤레|P(?![A-Z]))|(?<!\d)1\s*\+\s*1(?!\d)", re.IGNORECASE,
)


def set_hint(name: str, option: str | None) -> tuple[bool, int | None]:
    """원래 상품 이름과 옵션에서 세트인지, 몇 개인지 알아본다."""
    name = f"{name} {option or ''}"  # 상품 또는 옵션에 표시가 있을 수 있다
    if match := COUNT_IN_NAME.search(name):  # 수량 표시 또는 1+1
        hint = int(match[1]) if match[1] else 2  # 1+1은 두 개다
        return True, hint if hint <= 1_000_000 else None  # 입력 범위를 넘는 표시는 다시 묻는다
    return "세트" in name, None  # 세트라고만 적혀 있으면 수량은 모른다


class SetAnswer(BaseModel):
    """재고를 센 단위와 한 세트에 든 개수."""

    unit: SetUnit  # 재고를 센 단위
    per_sale: OrderQty | None = None  # 낱개이고 이름에서 모를 때 채운다

    def factor(self, hint: int | None) -> int:
        """판매 1건이 재고를 얼마나 줄이는지 돌려준다."""
        if self.unit == "set":  # 세트로 세면 한 건에 한 세트다
            return 1
        factor = self.per_sale or hint  # 직접 답한 수가 먼저다
        if factor is None:
            raise invalid("per_sale", "한 세트에 몇 개가 들었는지 적어 주세요")
        return factor


def need_answer(rows: list[dict]) -> None:
    """재고를 적을 때 아직 답하지 않은 세트 줄을 알린다."""
    if rows:
        raise AppError(409, "SET_UNIT_REQUIRED", SET_QUESTION, rows)


def add_rule(
    db: Session, workspace_id: int, product_id: int, unit: str, factor: int,
    *, on: date | None = None, count_id: int | None = None,
    incoming: dict[str, int] | None = None,
) -> None:
    """기존 답을 남겨 두고 새 답을 한 줄 더 적는다."""
    db.add(ProductSetRule(
        workspace_id=workspace_id, product_id=product_id, unit=unit, per_sale=factor,
        effective_on=on, count_event_id=count_id, incoming=incoming,
    ))
