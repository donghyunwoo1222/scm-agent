"""저장된 이력을 읽어 app/calc의 계산에 넣는다. 재고와 오는 중은 여기에서만 구한다.

상품이 몇 개든 표마다 한 번씩만 읽는다. 상품마다 따로 물으면 200개일 때 천 번 넘게 묻게 된다.
"""

from collections import defaultdict  # 없는 칸을 처음 값으로 채우는 이름표
from collections.abc import Iterable, Iterator  # 차례로 꺼낼 수 있는 것
from dataclasses import dataclass, field, replace  # 값을 묶는 도구, 한 칸만 바꾸기
from datetime import date, timedelta  # 날짜와 날수
from fractions import Fraction  # 소수 오차가 없는 분수
from functools import cached_property  # 한 번만 계산하는 칸
from math import floor  # 나누어떨어지지 않는 세트는 내린다
from typing import NamedTuple  # 이름 붙은 묶음
from uuid import UUID  # 겹치지 않는 무작위 번호

from sqlalchemy import (  # 찾는 문장, 조건 묶기, DB 함수, 표의 칸 살펴보기
    Select,
    Subquery,
    and_,
    func,
    inspect,
    select,
)
from sqlalchemy.dialects.postgresql import distinct_on  # 묶음마다 첫 줄 하나만
from sqlalchemy.orm import Session, aliased  # DB 작업 단위, 표의 다른 이름

from app.calc.closures import ClosureWindow, closed_days, closure_window  # 쉬기 전 주문 계산
from app.calc.delivery import ONE_DAY, DeliveryRule  # 하루, 거래처 물건이 오는 규칙
from app.calc.hold import hold_ends_on  # 보류를 끝내는 날
from app.calc.sales import DailySales, by_place, stockout_days, total_daily  # 하루 판매량
from app.calc.speed import adjusted_places  # 받아들인 날부터 계산한 하루 판매량
from app.calc.stock import ChannelSales, StockEstimate, expected_stock  # 예상 재고
from app.calc.suggest import (  # 제안 계산
    DailySource,
    SuggestInput,
    Suggestion,
    reorder_point,
    suggest,
)
from app.errors import AppError  # 업무 오류
from app.message import clean_name  # 정리한 이름
from app.models import (  # 표
    CountDaySale,
    LearnedAnswer,
    MallItem,
    Product,
    ProductGroup,
    ProductHold,
    ProductSetRule,  # 세트 답변 이력
    PurchaseOrder,
    PurchaseOrderLine,
    SalesFile,
    SalesFileUndo,
    SalesLine,
    SpeedProposal,  # 판매 속도를 묻고 답한 기록
    StockEvent,
    Supplier,
    SupplierClosure,  # 거래처의 쉬는 날
    Workspace,
)
from app.models import Suggestion as SavedSuggestion  # 저장된 제안(계산 결과와 이름이 같다)
from app.shop.set_rules import (  # 세트 답과 이름에서 세트 찾기
    SetHistory,
    factor_on,
    read_rules,
    rule_on,
    set_hint,
)
from app.tenant import scoped  # 우리 사업장 것만 찾는 시작점

SAFETY_DAYS, SPAN_DAYS = 3, 14  # 사용자가 답하지 않았을 때의 여유 일수와 며칠치
CALENDAR_AFTER_DAYS = 10  # 이보다 길게 답하면 주말까지 넣은 날수로 본다
RECOUNT_AFTER_DAYS = 14  # 센 지 이보다 오래되면 다시 묻는다 [임시]
SALES_DAYS = 180  # 판매 기록은 오늘부터 이만큼만 읽는다
DUE = ("due", "weekend_ahead")  # 오늘 제안하는 이유 두 가지


def first(*values):
    """비어 있지 않은 첫 값. 예) 거래처 값 → 사업장 값 → 처음 값."""
    return next((value for value in values if value is not None), None)


def counts_weekends(lead_days: int) -> bool:
    """답한 날수에 주말이 들어 있는지. 예) "30일"은 달력으로 30일, "5일"은 주말을 뺀 5일."""
    return lead_days > CALENDAR_AFTER_DAYS


def delivery_rule(
    workspace: Workspace, supplier: Supplier | None, *, replaces: int | None = None,
) -> DeliveryRule | None:
    """거래처 값, 사업장 값, 처음 값 순서로 고른 도착 규칙. 걸리는 날을 모르면 None."""
    lead = first(supplier and supplier.lead_days, workspace.lead_days)  # 며칠 만에 오는지
    if lead is None:  # 걸리는 날은 앱이 대신 정하지 않는다
        return None
    count = supplier and supplier.count_weekends  # 주말도 넣어 세는지
    if count is None and (supplier is None or supplier.lead_days is None):
        count = workspace.count_weekends  # 날수를 사업장에서 가져왔으면 세는 방법도 함께 가져온다
    weekend = first(supplier and supplier.delivers_weekend, workspace.delivers_weekend, False)
    return DeliveryRule(lead, first(count, counts_weekends(lead)), weekend, supplier_closed_days(supplier, replaces=replaces))  # 도착 규칙


def supplier_closed_days(supplier: Supplier | None, *, replaces: int | None = None) -> frozenset[date]:
    """현재 쉬는 날을 한 날짜씩 모은다."""
    closures = supplier.current_closures if supplier else ()  # 바뀌기 전 기록은 제외한다
    return frozenset(  # 겹치는 날은 한 번만 쉰다
        day for row in closures if not row.deleted and row.id != replaces
        for day in closed_days(row.start_on, row.end_on)
    )


def closure_windows(
    supplier: Supplier | None, rule: DeliveryRule | None, today: date,
) -> Iterator[tuple[SupplierClosure, ClosureWindow]]:
    """아직 미리 주문할 수 있는 쉬는 날과 마지막 주문일."""
    if supplier is None or rule is None:  # 거래처나 걸리는 날을 모른다
        return  # 알려 줄 날짜가 없다
    for row in supplier.current_closures:  # 거래처에서 쉬는 날마다 본다
        if not row.deleted and today < row.start_on:  # 아직 쉬기 전이다
            window = closure_window(row.start_on, rule)  # 마지막 주문일을 찾는다
            if window and today <= window.last_order_on:  # 지금 주문하면 쉬기 전에 온다
                yield row, window  # 화면과 제안이 함께 쓴다


class Plan(NamedTuple):
    """계산 한 번: 왜 보여 주는지, 넣은 값, 결과."""

    basis: str | None  # due, weekend_ahead, soon, moved. 보여 줄 때가 아니면 None
    given: SuggestInput  # 계산에 쓴 값
    result: Suggestion  # 계산 결과


class Received(NamedTuple):
    """주문 줄 하나에서 지금까지 온 수량."""

    total: int = 0  # 불량을 포함해 온 수량
    rejected: int = 0  # 그 가운데 불량
    last_on: date | None = None  # 마지막으로 온 날. 모르는 날은 넣지 않는다


@dataclass
class Counted:
    """센 기록 하나와, 다음에 셀 때까지 생긴 일."""

    event: StockEvent
    arrived: dict[date, int] = field(default_factory=dict)  # 날마다 들어온 수량. 교환은 보낸 것을 뺀다
    sold_after: int = 0  # 센 날, 센 뒤에 더 팔린 수
    # 센 뒤에 더 팔렸는지 물어볼 쇼핑몰과 그날의 판매
    asks: dict[str, int] = field(default_factory=dict)


@dataclass
class Facts:
    """상품 하나에 대해 저장된 것 모두와 거기서 계산한 것."""

    today: date  # 한국 날짜로 오늘
    workspace: Workspace  # 사업장의 기본값
    product: Product  # 상품(옵션)
    group: ProductGroup  # 상품 이름
    supplier: Supplier | None  # 늘 사는 거래처
    counts: list[Counted] = field(default_factory=list)  # 센 기록. 옛것부터
    moved_on: date | None = None  # 쇼핑몰 이름을 옮겨 마지막으로 센 재고를 못 쓰게 된 날
    # 파는 곳마다 판매 기록이 있는 날의 판매. 파일이 없는 곳은 빈 이름표다.
    # 판매 파일과 이어지지 않은 상품은 통째로 비어 있고, 답한 값으로만 계산한다
    sold: dict[str, dict[date, int]] = field(default_factory=dict)
    coming: list[tuple[PurchaseOrderLine, int]] = field(default_factory=list)  # 오는 중과 남은 수량
    approved: PurchaseOrderLine | None = None  # 승인했지만 아직 주문하지 않은 줄
    hold: ProductHold | None = None  # 끝나지 않은 보류
    suggestion: SavedSuggestion | None = None  # 열린 제안
    last_order: tuple[date, int] | None = None  # 지난번 주문한 날과 수량
    learned: LearnedAnswer | None = None  # 이 상품이나 거래처에 가장 최근에 답한 "네"
    daily_source: DailySource = "assumed"  # 답한 값의 출처
    sets: SetHistory = field(default_factory=SetHistory)  # 세트 답과 단위를 바꾼 기록
    answer_scale: Fraction = Fraction(1)  # 옛 단위의 내역을 셀 때 답한 판매량에 곱할 값

    @cached_property
    def set_candidate(self) -> tuple[bool, int | None]:
        """이름에서 찾은 세트 표시와 개수."""
        return set_hint(self.group.name, self.product.option_name)  # 원래 이름으로 찾는다

    @property
    def set_pending(self) -> bool:
        """세트로 보여도 아직 재고 단위를 답하지 않았는지 알려 준다."""
        return self.set_candidate[0] and not self.sets.now  # 답이 나올 때까지 기다린다

    def set_rule_on(self, on: date) -> ProductSetRule | None:
        """그날의 판매에 쓸 답을 고른다."""
        return rule_on(self.sets.now, on)  # 지금 단위의 답에서 찾는다

    @property
    def stock_unit(self) -> str | None:
        """지금 쓰는 단위. 일반 상품은 따로 남기지 않는다."""
        rule = self.set_rule_on(self.today)  # 오늘 쓰는 세트 답변
        return rule.unit if rule else None  # 주문 줄에도 쓸 값

    @property
    def unit_label(self) -> str:
        """재고에 쓰는 수량 단위 글자."""
        return "세트" if self.stock_unit == "set" else "개"  # 낱개와 일반 상품
    speed: SpeedProposal | None = None  # 최근에 받아들인 판매 속도

    @property
    def name(self) -> str:
        """목록에 보여 줄 이름. 짧은 이름이 먼저다."""
        return self.group.short_name or clean_name(self.group.name)

    @property
    def recount(self) -> bool:
        """쇼핑몰 이름을 옮겨 마지막으로 센 재고를 못 쓰는지."""
        return self.moved_on is not None

    def needs_newer(self, on: date) -> bool:
        """on에 센 재고를 받으면 안 되는지. 그 뒤에 이미 셌거나 이름을 옮겼다."""
        if self.counts and self.counts[-1].event.happened_on > on:
            return True
        # 지난날이면 옮긴 날과 같아도 옮기기 전에 셌을 수 있다. 오늘 셌다고 하면 그대로 받는다
        return self.moved_on is not None and on <= self.moved_on and on < self.today

    @property
    def count(self) -> StockEvent | None:
        """마지막으로 센 기록. 못 쓰게 되었으면 앞의 기록으로 돌아가지 않고 안 센 것으로 본다."""
        return self.counts[-1].event if self.counts and not self.recount else None

    @property
    def answer(self) -> Fraction | None:
        """사용자가 답한 하루 판매량. 파는 곳을 모두 더한 값이고, 답이 없으면 None."""
        qty, days = self.product.sales_answer_qty, self.product.sales_answer_days
        return None if qty is None else Fraction(qty, days) * self.answer_scale  # 예) 일주일 70개면 하루 10개

    @cached_property
    def stock_sales(self) -> dict[str, dict[date, int]]:
        """판매 파일의 건수를 재고를 세는 단위로 바꾼다. 재고, 평균, 판매 속도가 함께 쓴다."""
        if not self.sets.now:  # 일반 상품은 판매 건수를 그대로 쓴다
            return self.sold
        return {
            name: {on: qty * factor_on(self.sets.now, on) for on, qty in days.items()}  # 판매일의 답을 곱한다
            for name, days in self.sold.items()
        }

    @cached_property
    def stockouts(self) -> frozenset[date]:
        """확인한 품절일을 모아 원래 계산과 판매 속도 계산에 같이 쓴다."""
        out: set[date] = set()  # 품절한 날. 센 기록마다 다음에 센 날까지 찾아 합친다
        counts = [row for row in self.counts if row.event.id >= self.sets.since]  # 같은 단위끼리 견준다
        ends = [row.event.happened_on for row in counts[1:]] + [self.today]  # 다음에 센 날
        for row, until in zip(counts, ends, strict=False):  # 센 재고가 버틴 기간
            days, count = list(self.stock_sales.values()), row.event  # 재고와 같은 단위로 비교한다
            out |= stockout_days(
                count.quantity, count.happened_on, until, days, row.arrived, row.sold_after
            )
        return frozenset(out)  # 계산마다 같은 날을 뺀다

    @cached_property
    def speed_places(self) -> dict[str, DailySales]:
        """받아들인 속도를 아직 쓸 수 있으면 판매처별 평균을 돌려준다."""
        if self.speed is None:
            return {}  # 수락한 기록이 없다
        return adjusted_places(self.stock_sales, self.stockouts, self.today, self.speed.since)  # 재고 단위로 본다

    @cached_property
    def places(self) -> dict[str, DailySales]:
        """파는 곳마다의 하루 판매량. 판매 파일과 이어지지 않았으면 비어 있다."""
        if self.set_pending:  # 재고 단위를 모르면 판매량도 알 수 없다
            return {}
        return self.speed_places or by_place(self.stock_sales, self.answer, self.stockouts)  # 재고 단위로 낸다

    @property
    def daily(self) -> Fraction | None:
        """하루 판매량. 판매 파일이 없으면 답한 값이고, 모르면 None."""
        if self.set_pending:  # 단위에 답하기 전은 계산하지 않는다
            return None
        return total_daily(self.places.values()) if self.sold else self.answer

    @property
    def uses_answer(self) -> bool:
        """하루 판매량에 답한 값이 들어 있는지."""
        return not self.sold or any(place.basis == "answered" for place in self.places.values())

    @property
    def source(self) -> DailySource:
        """하루 판매량의 출처."""
        return self.daily_source if self.uses_answer else "measured"

    @property
    def data_as_of(self) -> date:
        """자료 기준일. 판매 파일이 있으면 가장 묵은 곳의 마지막 날이고, 센 날보다 앞서지 않는다."""
        counted_on = self.count.happened_on
        lasts = [place.last_on or counted_on for place in self.places.values()]
        return max(counted_on, min(lasts, default=counted_on))

    @property
    def rule(self) -> DeliveryRule | None:
        """늘 사는 거래처의 도착 규칙."""
        return delivery_rule(self.workspace, self.supplier)

    @property
    def sales(self) -> list[ChannelSales]:
        """재고에서 뺄 판매. 하루 판매량을 모르면 실제 판매만 뺀다."""
        if self.sold:
            return [
                ChannelSales(place.per_day or Fraction(0), self.stock_sales[name])  # 파일에 찍힌 재고 감소량
                for name, place in self.places.items()
            ]
        return [] if self.daily is None else [ChannelSales(self.daily)]

    @cached_property
    def stock(self) -> StockEstimate | None:
        """예상 재고. 한 번도 안 셌으면 0개가 아니라 None."""
        if self.count is None or self.set_pending:  # 재고 단위에 답하기 전에는 모른다
            return None
        last, count = self.counts[-1], self.count
        return expected_stock(
            count.quantity,
            count.happened_on,
            self.today,
            self.sales,
            last.arrived,
            last.sold_after,
        )

    @property
    def incoming_qty(self) -> int:
        """주문했고 아직 안 온 수량."""
        return sum(left for _, left in self.coming)

    @property
    def questions(self) -> list[tuple[PurchaseOrderLine, int]]:
        """ "아직 안 왔나요?"를 물을 줄과 남은 수량."""
        return [(line, left) for line, left in self.coming if needs_answer(line, self.today)]

    def price_at(self, supplier: Supplier) -> int | None:
        """그 거래처에서 살 때 아는 단가. 늘 사는 곳이 아니면 모른다."""
        return self.product.unit_price if self.supplier in (None, supplier) else None

    def plan(self, supplier: Supplier | None = None, moved: bool = False) -> Plan | None:
        """언제 몇 개를 주문할지 계산한다. supplier를 넣으면 그 거래처의 조건으로 센다."""
        terms = supplier or self.supplier  # 날수와 며칠치를 가져올 거래처
        rule = delivery_rule(self.workspace, terms)
        if None in (rule, self.stock, self.daily) or self.product.status == "stopped":
            return None  # 안 셌거나, 걸리는 날을 모르거나, 안 파는 상품은 계산하지 않는다
        given = SuggestInput(
            today=self.today,
            stock=self.stock.quantity,
            daily=self.daily,
            daily_source=self.source,
            rule=rule,
            span_days=first(terms and terms.span_days, self.workspace.span_days, SPAN_DAYS),
            safety_days=first(self.workspace.safety_days, SAFETY_DAYS),
            # 적어 둔 가격은 늘 사는 거래처의 것이라 다른 곳에서는 모르는 것이다
            unit_price=None if moved else self.product.unit_price,
            box_size=self.product.box_size,
            incoming=tuple((line.due_on, left) for line, left in self.coming),
            data_as_of=self.data_as_of,
        )
        result = suggest(given)
        if result.order_qty and any(  # 미리 사야 할 때에는 평소보다 먼저 제안한다
            window.alerting(self.today) and window.needs_advance(self.today, result.stockout_on)
            for _, window in closure_windows(terms, rule, self.today)
        ):
            result = replace(result, due=True, basis="due", next_due_on=self.today)  # 승인에도 같은 기준
        return Plan("moved" if moved else result.basis, given, result)

    @cached_property
    def usual(self) -> Plan | None:
        """늘 사는 거래처로 계산한 결과."""
        return self.plan()

    @cached_property
    def past(self) -> "Facts | None":
        """배운 값을 쓰기 전이라면 어땠을지. 배운 것이 없거나 그 뒤에 값이 또 바뀌었으면 None."""
        if self.learned is None:
            return None
        name = "supplier" if self.learned.supplier_id else "product"  # 바뀐 쪽
        old = getattr(self, name)
        if not still_used(self.learned, old):
            return None
        columns = {c.key: getattr(old, c.key) for c in inspect(type(old)).column_attrs}
        # 저장하지 않는 사본에 전 값을 넣는다. 재고 어림까지 전 값으로 다시 센다
        former = type(old)(**(columns | self.learned.before))  # 저장하지 않는 사본
        if isinstance(old, Supplier):  # 걸리는 날만 바뀌고 휴일은 남는다
            former.closures = old.closures  # 같은 쉬는 날로 센다
        return replace(self, **{name: former})  # 사본으로 다시 센다

    @property
    def reorder_point(self) -> Fraction | None:
        """이 수량까지 줄면 주문할 때. 재고를 안 셌어도 구할 수 있다."""
        if self.rule is None or self.daily is None:
            return None
        safety = first(self.workspace.safety_days, SAFETY_DAYS)  # 여유 일수
        return reorder_point(self.today, self.daily, self.rule, safety)

    @property
    def hold_until(self) -> date | None:
        """보류가 끝나는 날. 미룬 것은 지금 재고로 매번 다시 구한다."""
        if self.hold.reason == "supplier_out":  # 물건이 다시 들어오는 날이 정해져 있다
            return self.hold.until_on
        if self.usual is None:  # 계산할 수 없으면 급해지는 날도 모른다
            return None
        last_order_on = self.usual.result.last_order_on  # 주문할 마지막 날
        return hold_ends_on(self.hold.held_on, last_order_on, self.rule.delivers_weekend)

    @property
    def on_hold(self) -> bool:
        """지금 보류 중인지. 끝나는 날이 되었으면 보류가 아니다."""
        if self.hold is None:
            return False
        until = self.hold_until
        return until is None or self.today < until

    @property
    def can_suggest(self) -> bool:
        """제안해도 되는지. 승인해 뒀거나, 미뤘거나, 물어볼 것이 남은 상품은 제안하지 않는다."""
        blocked = self.approved or self.on_hold or self.questions
        return self.usual is not None and not blocked

    @property
    def wanted(self) -> bool:
        """오늘 제안할 상품인지."""
        return self.can_suggest and self.usual.basis in DUE

    def advances_for(self, window: ClosureWindow) -> bool:
        """미리 주문할 수 있고, 쉬는 날 때문에 지금 제안할 상품인지."""
        return bool(  # 저장 결과와 오늘 알림에 같은 상품을 보여 준다
            self.can_suggest and self.usual.result.order_qty
            and window.needs_advance(self.today, self.usual.result.stockout_on)
        )

    @cached_property
    def closure_alerts(self) -> tuple[SupplierClosure, ...]:
        """오늘 앞당겨 주문하라고 알리는 쉬는 날."""
        return tuple(  # 오늘 화면과 알림에서 같은 날짜를 쓴다
            row for row, window in closure_windows(self.supplier, self.rule, self.today)
            if window.alerting(self.today) and self.advances_for(window)
        )


def still_used(row: LearnedAnswer, target: Supplier | Product) -> bool:
    """배운 값을 지금도 그대로 쓰는지. 같은 도착을 보고 또 바꿨으면 아니다."""
    return all(getattr(target, name) == value for name, value in row.after.items())


def needs_answer(line: PurchaseOrderLine, today: date) -> bool:
    """예정일이 지났거나, 모른다고 답한 다음 날부터 다시 묻는다."""
    if line.due_state == "unknown":  # "언제 올지 몰라요"
        return line.due_answered_on is None or line.due_answered_on < today
    return line.due_on is None or line.due_on < today


def live_events(workspace_id: int, *kinds: str) -> Select[tuple[StockEvent]]:
    """되돌리지 않은 이 종류의 기록."""
    void = aliased(StockEvent)  # 같은 표를 한 번 더 본다
    undone = select(void.reverses_id).where(
        void.workspace_id == workspace_id, void.kind == "void"
    )  # 되돌린 줄의 번호
    return scoped(workspace_id, StockEvent).where(
        StockEvent.kind.in_(kinds), StockEvent.id.not_in(undone)
    )


def live_receipts(workspace_id: int) -> Select[tuple[StockEvent]]:
    """되돌리지 않은 도착 기록."""
    return live_events(workspace_id, "receipt")


def received_by_line(
    db: Session,
    workspace_id: int,
    line_ids: Iterable[int],
    batch_ids: Iterable[UUID] | None = None,
    rules: dict[int, SetHistory] | None = None,
) -> dict[int, Received]:
    """주문 줄마다 온 수량. 하나도 안 온 줄은 0개로 나온다. batch_ids를 주면 그 도착만 센다.

    rules를 주면 세는 단위를 바꾸기 전에 온 것도 지금 단위로 바꿔 더한다. 예) 3세트 + 10개 = 16개
    """
    found: dict[int, Received] = defaultdict(Received)  # 없는 줄은 0개
    query = live_receipts(workspace_id).where(StockEvent.order_line_id.in_(line_ids))
    if batch_ids is not None:
        query = query.where(StockEvent.batch_id.in_(batch_ids))
    for event in db.scalars(query):  # 도착 기록을 하나씩 더한다
        before, bad, good = found[event.order_line_id], event.rejected_qty or 0, event.quantity
        if rules is not None:  # 낱개를 세트로 바꿔 나누어떨어지지 않으면 다 온 세트만 센다
            total = floor(rules[event.product_id].today_unit(event.id, good + bad))
            bad = floor(rules[event.product_id].today_unit(event.id, bad))
            good = total - bad
        # 날짜를 모르는 도착은 적은 날이 들어 있을 뿐이라 온 날로 보지 않는다
        days = [before.last_on, event.happened_on if event.date_known else None]
        found[event.order_line_id] = Received(
            before.total + good + bad,  # 불량도 거래처가 보낸 것이다
            before.rejected + bad,
            max(filter(None, days), default=None),  # 아는 날 가운데 가장 늦은 날
        )
    return found


def remaining_by_line(
    db: Session, workspace_id: int, lines: Iterable[PurchaseOrderLine],
    got: dict[int, Received] | None = None,
) -> dict[int, int]:
    """남은 수량을 재고의 현재 단위로 읽는다."""
    lines = list(lines)  # 주문 줄을 두 번 읽는다
    if not lines:  # 조회할 주문 줄이 없다
        return {}
    if got is None:  # 부르는 쪽이 온 수량을 읽었으면 다시 읽지 않는다
        got = received_by_line(db, workspace_id, [line.id for line in lines])
    remaining = {line.id: line.qty - got[line.id].total for line in lines}  # 원래 단위인 줄
    anchors: dict[int, int] = {}  # 다시 확인한 시점의 재고 기록 번호
    changes = scoped(workspace_id, ProductSetRule).where(  # 단위를 바꾸며 확인한 줄
        ProductSetRule.product_id.in_({line.product_id for line in lines}),
        ProductSetRule.count_event_id.is_not(None),
    ).order_by(ProductSetRule.id)
    for change in db.scalars(changes):  # 뒤에 다시 확인한 값이 먼저 확인한 값을 덮는다
        for key, quantity in change.incoming.items():  # 주문 줄마다 새 단위로 확인한 수량
            line_id = int(key)  # 저장할 때 글자로 바뀐 번호
            if line_id in remaining:  # 지금 읽는 주문 줄만 쓴다
                anchors[line_id] = change.count_event_id  # 바꾼 뒤에 받은 것만 뺀다
                remaining[line_id] = quantity  # 새 단위로 확인한 기준 수량
    if anchors:  # 바뀐 단위로 받은 기록을 뺀다
        for event in db.scalars(live_receipts(workspace_id).where(StockEvent.order_line_id.in_(anchors))):
            if event.id > anchors[event.order_line_id]:  # 새 단위로 기록한 도착이다
                remaining[event.order_line_id] -= event.quantity + (event.rejected_qty or 0)
    return remaining  # 음수면 남은 수량보다 많이 받았다


def incoming_lines(
    db: Session, workspace_id: int, product_ids: Iterable[int]
) -> list[tuple[PurchaseOrderLine, int]]:
    """'오는 중'인 줄과 남은 수량. 승인만 한 줄은 넣지 않는다."""
    lines = db.scalars(
        scoped(workspace_id, PurchaseOrderLine)
        .where(PurchaseOrderLine.status == "ordered", PurchaseOrderLine.product_id.in_(product_ids))
        .order_by(PurchaseOrderLine.id)
    ).all()
    remaining = remaining_by_line(db, workspace_id, lines)  # 새 단위로 확인한 수량을 쓴다
    # 주문한 만큼 다 왔거나 더 왔으면 오는 중이 아니다
    return [(line, left) for line in lines if (left := remaining[line.id]) > 0]  # 오는 중만 돌려준다


def live_files(workspace_id: int) -> Select[tuple[SalesFile]]:
    """되돌리지 않은 판매 파일."""
    undone = select(SalesFileUndo.file_id).where(SalesFileUndo.workspace_id == workspace_id)
    return scoped(workspace_id, SalesFile).where(SalesFile.id.not_in(undone))


def days_between(start: date, end: date) -> Iterator[date]:
    """start부터 end까지의 날."""
    return (start + n * ONE_DAY for n in range((end - start).days + 1))


def covered_days(files: Iterable[SalesFile]) -> set[date]:
    """파일들이 다룬 날. 겹친 날은 한 번이고, 자료 없음으로 둔 날은 뺀다."""
    return {
        day
        for row in files
        for day in days_between(row.from_on, row.to_on)
        if day.isoformat() not in row.missing
    }


def file_places(db: Session, workspace_id: int, today: date) -> list[dict]:
    """쇼핑몰마다 자료가 있는 마지막 날과, 그날부터 며칠 지났는지."""
    live = defaultdict(list)  # 쇼핑몰마다 되돌리지 않은 파일
    for row in db.scalars(live_files(workspace_id)):
        live[row.channel].append(row)
    lasts = {name: max(covered_days(rows), default=None) for name, rows in live.items()}
    return [
        {"channel": name, "last_on": last, "days_old": (today - last).days}
        for name, last in lasts.items()
        if last
    ]


def oldest_place(db: Session, workspace_id: int, today: date) -> dict | None:
    """자료가 가장 묵은 쇼핑몰. 넣은 파일이 없으면 None."""
    places = file_places(db, workspace_id, today)
    return max(places, key=lambda place: place["days_old"], default=None)


def order_rows(workspace_id: int, *conditions) -> Subquery:
    """주문마다 가장 나중 파일의 줄(nth가 1인 줄). 수량은 모든 파일 가운데 가장 작은 값이다."""
    same = {"partition_by": SalesLine.order_key}  # 같은 주문끼리
    return (
        select(
            SalesLine.item_id,
            SalesLine.sold_on,
            SalesLine.sold_at,
            func.min(SalesLine.sold_qty).over(**same).label("qty"),
            func.max(SalesLine.returned_qty).over(**same).label("returned"),
            func.max(SalesLine.exchanged_qty).over(**same).label("exchanged"),
            func.row_number().over(**same, order_by=SalesLine.file_id.desc()).label("nth"),
        )
        .where(SalesLine.workspace_id == workspace_id, *conditions)
        .subquery()
    )


def read_sales(db: Session, workspace: Workspace, today: date, shop: dict[int, Facts]) -> None:
    """판매 파일과 이어진 상품마다 파는 곳별 판매를 채운다."""
    files = defaultdict(list)  # 쇼핑몰마다 되돌리지 않은 파일
    for row in db.scalars(live_files(workspace.id)):
        files[row.channel].append(row)
    if not files:
        return
    # shortcut: 180일보다 앞은 자료 없음으로 본다. 반년 넘게 안 센 상품이 생기면 늘린다
    since = today - timedelta(days=SALES_DAYS)
    days = {name: {d for d in covered_days(rows) if d >= since} for name, rows in files.items()}
    linked = scoped(workspace.id, MallItem).where(MallItem.product_id.in_(list(shop)))
    for item in db.scalars(linked):  # 이어진 곳은 다룬 날을 0개로 채워 두고 판매를 더한다
        shop[item.product_id].sold.setdefault(item.channel, dict.fromkeys(days[item.channel], 0))
    lines = order_rows(
        workspace.id,
        SalesLine.file_id.in_([row.id for rows in files.values() for row in rows]),
        SalesLine.sold_on >= since,
    )
    for product_id, channel, sold_on, qty in db.execute(
        select(MallItem.product_id, MallItem.channel, lines.c.sold_on, func.sum(lines.c.qty))
        .join(MallItem, MallItem.id == lines.c.item_id)
        .where(lines.c.nth == 1, MallItem.product_id.in_(list(shop)))
        .group_by(MallItem.product_id, MallItem.channel, lines.c.sold_on)
    ):
        sold = shop[product_id].sold[channel]
        if sold_on in sold:  # 못 읽은 줄이 있던 날은 모두 읽은 것이 아니라 쓰지 않는다
            sold[sold_on] = int(qty)  # 파일에서 읽은 원래 판매 건수
    read_count_days(db, workspace.id, lines, shop)
    # 판다고 답했지만 파일이 하나도 없는 곳. 파일이 있는데 안 이어진 곳은 거기에서 안 파는 것이다
    empty = [name for name in workspace.sells_on or [] if name not in files]
    for facts in shop.values():
        if facts.sold:
            facts.sold |= {name: {} for name in empty}


def read_count_days(
    db: Session, workspace_id: int, lines: Subquery, shop: dict[int, Facts]
) -> None:
    """센 날의 판매 가운데 센 뒤에 팔린 것을 채운다. 주문 시각이 있으면 견주고, 없으면 답을 쓴다."""
    rows = {row.event.id: (facts, row) for facts in shop.values() for row in facts.counts}
    answers = {}  # (센 기록, 쇼핑몰)마다 가장 나중 답
    given = scoped(workspace_id, CountDaySale).where(CountDaySale.count_event_id.in_(list(rows)))
    for answer in db.scalars(given.order_by(CountDaySale.id)):
        answers[answer.count_event_id, answer.channel] = answer
    late = func.sum(lines.c.qty).filter(lines.c.sold_at > StockEvent.happened_at)
    for count_id, channel, sold, timed, after in db.execute(
        select(
            StockEvent.id,
            MallItem.channel,
            func.sum(lines.c.qty),
            func.count(lines.c.sold_at),
            func.coalesce(late, 0),
        )
        .join(MallItem, MallItem.id == lines.c.item_id)
        .join(
            StockEvent,
            and_(
                StockEvent.workspace_id == workspace_id,
                StockEvent.product_id == MallItem.product_id,
                StockEvent.happened_on == lines.c.sold_on,
            ),
        )
        .where(lines.c.nth == 1, StockEvent.id.in_(list(rows)))
        .group_by(StockEvent.id, MallItem.channel)
    ):
        facts, row = rows[count_id]
        if facts.set_pending:  # 아직 단위가 정해지지 않은 줄은 묻지 않는다
            continue
        if row.event.happened_on not in facts.sold[channel] or not sold:
            continue  # 못 읽은 줄이 있던 날은 쓰지 않는다
        factor = factor_on(facts.sets.at(count_id), row.event.happened_on)  # 셀 때의 단위로 한 건에 빠지는 수량
        if timed and row.event.happened_at:  # 언제 셌는지 모르면 아래에서 묻는다. 시각이 없는 줄이 섞였으면 0시 정각의 주문이라 세기 전이다
            row.sold_after += int(after) * factor  # 시각이 있는 파일 판매도 곱한다
            continue
        answer = answers.get((count_id, channel))
        known = answer is not None and answer.qty is not None  # 되돌린 답은 없던 것이다
        if known:
            row.sold_after += min(answer.qty, int(sold) * factor)  # 직접 답한 낱개나 세트 수는 그대로 쓴다
        if not known or sold * factor > answer.sold_qty:  # 기억한 판매보다 많으면 다시 묻는다
            row.asks[channel] = int(sold) * factor  # 화면에서 쓰는 단위로 묻는다


def read_shop(
    db: Session, workspace_id: int, today: date, product_ids: Iterable[int] | None = None
) -> dict[int, Facts]:
    """상품마다 저장된 것을 모두 모은다(이름순). 번호를 주면 그 상품만, 없는 번호가 있으면 404."""
    asked = None if product_ids is None else set(product_ids)  # 골라 읽을 상품
    workspace = db.get_one(Workspace, workspace_id)  # 사업장의 기본값
    groups = {row.id: row for row in db.scalars(scoped(workspace_id, ProductGroup))}  # 상품 이름
    suppliers = {row.id: row for row in db.scalars(scoped(workspace_id, Supplier))}  # 거래처
    query = scoped(workspace_id, Product)  # 우리 사업장의 상품
    products = db.scalars(query if asked is None else query.where(Product.id.in_(asked))).all()
    if asked is not None and len(products) < len(asked):  # 없는 번호나 다른 사업장의 번호가 있다
        details = [{"field": "product_id", "reason": "not_found"}]
        raise AppError(404, "NOT_FOUND", "찾을 수 없어요", details)
    products = sorted(products, key=lambda p: (groups[p.group_id].name, p.option_name or "", p.id))
    shop = {
        p.id: Facts(today, workspace, p, groups[p.group_id], suppliers.get(p.supplier_id))
        for p in products
    }

    def mine(model):
        """이 상품들에 딸린 줄을 찾는 시작점."""
        return scoped(workspace_id, model).where(model.product_id.in_(list(shop)))

    for product_id, sets in read_rules(db, workspace_id, shop).items():  # 세트 상품의 답
        shop[product_id].sets = sets

    placed = {}  # 센 기록의 번호 → (센 날, 번호). 센 순서를 견준다
    for row in db.scalars(  # 센 기록 모두. 품절한 날은 센 기록마다 찾는다
        mine(StockEvent)
        .where(StockEvent.kind == "count")
        .order_by(StockEvent.happened_on, StockEvent.id)
    ):
        placed[row.id] = row.happened_on, row.id
        counts = shop[row.product_id].counts
        if counts and counts[-1].event.happened_on == row.happened_on:
            counts.pop()  # 하루에 여러 번 셌으면 마지막 것만 쓴다
        counts.append(Counted(row))
    voids = mine(StockEvent).where(StockEvent.kind == "void")
    undone = {row.reverses_id: row.happened_on for row in db.scalars(voids)}  # 되돌린 기록 → 되돌린 날
    for facts in shop.values():
        if facts.counts:
            facts.moved_on = undone.get(facts.counts[-1].event.id)
    counted_from = min(
        (f.counts[0].event.happened_on for f in shop.values() if f.counts), default=today
    )
    for row in db.scalars(  # 도착, 반품, 교환. 가장 오래전에 센 날부터만 읽는다
        live_events(workspace_id, "receipt", "return", "exchange").where(
            StockEvent.product_id.in_(list(shop)), StockEvent.happened_on >= counted_from
        )
    ):
        inside = placed.get(row.in_count_event_id)  # 이 물건이 이미 들어 있던 센 기록
        for counted in reversed(shop[row.product_id].counts):
            count, arrived = counted.event, counted.arrived
            if inside and inside <= placed[count.id]:  # 그때부터 센 재고에는 모두 들어 있다. 앞의 것에 더한다
                continue
            if (row.happened_on, row.id) > (count.happened_on, count.id):  # 이때 센 뒤에 온 것이다
                arrived[row.happened_on] = arrived.get(row.happened_on, 0) + row.change
                break
    read_sales(db, workspace, today, shop)
    accepted = mine(SpeedProposal).where(SpeedProposal.answer == "yes")  # 우리 상품에 한 답만 본다
    for row in db.scalars(  # 상품마다 마지막으로 받아들인 속도를 쓴다
        accepted.ext(distinct_on(SpeedProposal.product_id)).order_by(
            SpeedProposal.product_id, SpeedProposal.answered_on.desc(), SpeedProposal.id.desc()
        )
    ):
        shop[row.product_id].speed = row  # 판매량을 계산하기 전에 넣는다
    for line, left in incoming_lines(db, workspace_id, list(shop)):  # 오는 중
        shop[line.product_id].coming.append((line, left))
    for line in db.scalars(mine(PurchaseOrderLine).where(PurchaseOrderLine.status == "approved")):
        shop[line.product_id].approved = line  # 상품마다 하나뿐이다
    for hold in db.scalars(mine(ProductHold).where(ProductHold.ended_at.is_(None))):
        shop[hold.product_id].hold = hold
    for row in db.scalars(mine(SavedSuggestion).where(SavedSuggestion.status == "open")):
        shop[row.product_id].suggestion = row
    for product_id, ordered_on, qty in db.execute(  # 상품마다 지난번 주문 하나
        select(PurchaseOrderLine.product_id, PurchaseOrder.ordered_on, PurchaseOrderLine.qty)
        .join(PurchaseOrder, PurchaseOrder.id == PurchaseOrderLine.order_id)
        .where(
            PurchaseOrderLine.workspace_id == workspace_id,
            PurchaseOrderLine.product_id.in_(list(shop)),
            PurchaseOrderLine.status.in_(("ordered", "received", "closed")),
        )
        .ext(distinct_on(PurchaseOrderLine.product_id))
        .order_by(
            PurchaseOrderLine.product_id,
            PurchaseOrder.ordered_on.desc(),
            PurchaseOrderLine.id.desc(),
        )
    ):
        shop[product_id].last_order = (ordered_on, qty)
    learned = {}  # 거래처나 상품마다 가장 최근의 "네"
    yes = scoped(workspace_id, LearnedAnswer).where(LearnedAnswer.answer == "yes")
    for row in db.scalars(yes.order_by(LearnedAnswer.id)):  # 뒤에 나온 것이 앞의 것을 덮는다
        learned[row.supplier_id, row.product_id] = row
    for facts in shop.values():
        rows = (
            learned.get((facts.product.supplier_id, None)),
            learned.get((None, facts.product.id)),
        )
        if rows[1]:  # 상품마다 배우는 것은 판매량뿐이다. 직접 고치면 "네"가 아니게 된다
            facts.daily_source = "recounted"
            if not facts.uses_answer:  # 판매 기록으로 계산했으면 배운 값은 쓰지 않았다
                rows = rows[:1]
        facts.learned = max(filter(None, rows), key=lambda row: row.id, default=None)
    return shop
