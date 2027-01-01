"""상품 이름에서 세트를 찾아 답변을 읽고 남긴다."""

import re  # 이름에서 수량 표시 찾기
from collections import defaultdict  # 없는 칸을 처음 값으로 채우는 이름표
from collections.abc import Iterable  # 차례로 꺼낼 수 있는 것
from dataclasses import dataclass, field  # 칸만 적으면 되는 묶음
from datetime import date, datetime  # 적용할 판매일과 기록한 시각
from fractions import Fraction  # 소수 오차가 없는 분수
from typing import Literal  # 골라 쓸 두 단위

from pydantic import BaseModel  # 답변 칸 묶기
from sqlalchemy.orm import Session  # DB 작업 단위

from app.errors import AppError  # 답하지 않은 줄을 알린다
from app.models import ProductSetRule  # 답을 저장하는 표
from app.shop.fields import OrderQty, invalid  # 수량 범위와 잘못 적은 칸
from app.tenant import scoped  # 우리 사업장 것만 찾는 시작점

SetUnit = Literal["piece", "set"]  # 낱개 또는 세트
type Rules = dict[date, ProductSetRule]  # 적용할 첫날 → 답. 지난 판매 모두에 쓰면 date.min이다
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


def rule_on(rules: Rules, on: date) -> ProductSetRule | None:
    """그날의 판매에 쓸 답을 고른다."""
    start = max((start for start in rules if start <= on), default=date.min)  # 그날까지 가장 최근에 바뀐 날
    return rules.get(start)  # 답한 적이 없으면 None이다


def factor_on(rules: Rules, on: date) -> int:
    """그날에 판매 1건이 재고에서 빠지는 수량. 일반 상품은 하나다."""
    rule = rule_on(rules, on)  # 그날의 답
    return rule.per_sale if rule else 1  # 답이 없으면 1건에 하나다


@dataclass
class SetHistory:
    """상품 하나의 세트 답. 세는 단위를 바꾸면 그 앞의 답은 past로 옮긴다."""

    now: Rules = field(default_factory=dict)  # 지금 단위의 답
    past: list[tuple[ProductSetRule, Rules]] = field(default_factory=list)  # (단위를 바꾼 답, 그 전까지의 답). 옛것부터

    def add(self, rule: ProductSetRule) -> None:
        """답한 순서대로 하나씩 넣는다."""
        if rule.count_event_id is not None:  # 세는 단위를 바꿨다
            self.past.append((rule, dict(self.now)))  # 바꾸기 전의 기록은 그때의 답으로 읽는다
        if rule.effective_on is None:  # 지난 판매 전체를 고치면 앞의 적용일도 덮는다
            self.now.clear()
        self.now[rule.effective_on or date.min] = rule  # 같은 날이면 나중에 답한 값을 쓴다

    @property
    def since(self) -> int:
        """지금 단위로 처음 센 기록의 번호. 바꾼 적이 없으면 0."""
        return self.past[-1][0].count_event_id if self.past else 0

    def at(self, event_id: int) -> Rules:
        """그 기록을 적을 때 쓰던 답."""
        return next((old for rule, old in self.past if event_id < rule.count_event_id), self.now)

    def when(self, moment: datetime) -> Rules:
        """그 시각에 쓰던 답. 재고 기록이 없는 도착(모두 불량)도 읽을 수 있게 시각으로 찾는다."""
        return next((old for rule, old in self.past if moment < rule.created_at), self.now)

    def today_unit(self, event_id: int, qty: int) -> Fraction:
        """옛 단위로 적은 수량을 지금 단위로 바꾼다. 예) 3세트 → 6개."""
        size = Fraction(qty)  # 나누어떨어지지 않을 수 있다
        for rule, old in self.past:
            if event_id < rule.count_event_id:  # 이 변경보다 먼저 적었다
                size *= Fraction(rule.per_sale, factor_on(old, date.max))  # 새 단위의 1건 ÷ 옛 단위의 1건
        return size


def read_rules(db: Session, workspace_id: int, product_ids: Iterable[int] | None = None) -> dict[int, SetHistory]:
    """상품마다 세트 답을 답한 순서대로 읽는다. 답한 적이 없는 상품은 빈 묶음이다."""
    found = defaultdict(SetHistory)  # 상품 → 답
    query = scoped(workspace_id, ProductSetRule).order_by(ProductSetRule.id)  # 답한 순서
    if product_ids is not None:  # 고른 상품만 읽는다
        query = query.where(ProductSetRule.product_id.in_(list(product_ids)))
    for rule in db.scalars(query):
        found[rule.product_id].add(rule)
    return found


def unit_moved(db: Session, workspace_id: int, rows: Iterable[tuple[int, datetime]]) -> bool:
    """(상품, 적은 시각) 가운데 그 뒤에 세는 단위를 바꾼 것이 있는지."""
    rows = list(rows)  # 두 번 읽는다
    rules = read_rules(db, workspace_id, {product_id for product_id, _ in rows})  # 단위를 바꾼 기록
    return any(change.created_at > at for product_id, at in rows for change, _ in rules[product_id].past)


def check_same_unit(
    db: Session, workspace_id: int, rows: Iterable[tuple[int, datetime]], what: str
) -> None:
    """그 뒤에 세는 단위를 바꿨으면 막는다. 옛 단위의 숫자를 새 재고에 섞지 않는다."""
    if unit_moved(db, workspace_id, rows):
        raise AppError(409, "SET_UNIT_MOVED", f"그 뒤에 재고를 세는 단위를 바꿔서 {what} 수 없어요. 지금 재고를 다시 세어 주세요")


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
