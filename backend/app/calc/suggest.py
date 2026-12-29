"""언제 몇 개를 주문할지 계산한다. 01 문서 7절.

분수로 계산하고 마지막에 한 번만 올린다. 중간에 소수로 줄이면 110개가 111개가 된다.
'비는 날'은 아침에 팔 물건이 없는 날이다. 그날 다 팔고 저녁에 0개가 된 날은 비는 날이 아니다.
"""

from dataclasses import dataclass  # 값을 묶는 도구
from datetime import date, timedelta  # 날짜와 날수
from fractions import Fraction  # 소수 오차가 없는 분수
from math import ceil  # 올림
from typing import Literal, NamedTuple  # 정해 둔 값, 이름 붙은 묶음

from app.calc.delivery import ONE_DAY, DeliveryRule, arrival_date, wait_days  # 도착일 계산

SOON_DAYS = 5  # 주문할 때가 이만큼 가까우면 "곧 주문할 상품"이다 [임시]
LOOK_AHEAD_DAYS = 365  # 앞날을 찾는 한도. 이보다 멀면 날짜를 말하지 않는다
FRIDAY, SUNDAY = 4, 6  # 파이썬은 월요일이 0이다

# 하루 판매량의 출처: 직접 알려 준 값, 다시 센 재고로 어림한 값, 판매 기록
DailySource = Literal["assumed", "recounted", "measured"]
# 왜 보여 주는지: 지금 주문할 때 / 주말에 때가 되어 미리 / 곧 주문할 상품
Basis = Literal["due", "weekend_ahead", "soon"]
LineKind = Literal[  # 계산 보기 줄의 종류
    "until_arrival",  # 물건이 오는 동안 팔 것
    "after_arrival",  # 온 뒤에 팔 것
    "until_next",  # 늦게 오는 물건이 올 때까지 팔 것
    "safety",  # 늦게 올 때를 위한 여유분
    "stock",  # 지금 있는 재고
    "stock_on_arrival",  # 새 주문이 오는 날 남을 재고
    "incoming",  # 이미 주문해서 오는 것
    "box",  # 박스에 맞춰 더한 것
]


@dataclass(frozen=True)
class SuggestInput:
    """계산에 넣는 값."""

    today: date  # 한국 시간으로 오늘
    stock: Fraction | int  # 예상 재고
    daily: Fraction  # 하루 판매량
    rule: DeliveryRule  # 거래처 물건이 오는 규칙
    span_days: int = 14  # 한 번에 며칠치를 사는지
    safety_days: int = 3  # 늦게 올 때를 위한 여유 일수
    unit_price: int | None = None  # 단가. 모르면 None
    box_size: int | None = None  # 한 박스에 몇 개. 낱개로 사면 None
    incoming: tuple[tuple[date | None, int], ...] = ()  # 오는 물건 (예정일, 수량). 모르면 None
    daily_source: DailySource = "assumed"  # 하루 판매량의 출처
    data_as_of: date | None = None  # 자료 기준일

    def __post_init__(self) -> None:
        """말이 안 되는 값을 막는다."""
        # 재고와 판매량은 0 이상, 며칠치는 1일 이상
        if self.stock < 0 or self.daily < 0 or self.span_days < 1 or self.safety_days < 0:
            raise ValueError("재고, 판매량, 날수는 0보다 작을 수 없어요")
        if any(qty < 0 for _, qty in self.incoming):  # 오는 수량도 0 이상
            raise ValueError("오는 물건은 0개 이상이어야 해요")
        far = self.today + timedelta(days=LOOK_AHEAD_DAYS)  # 앞날을 보는 한도
        if any(on is not None and on > far for on, _ in self.incoming):  # 연도를 잘못 적은 날짜
            raise ValueError("도착 예정일은 1년 안이어야 해요")
        if self.unit_price is not None and self.unit_price < 0:  # 모르는 것은 괜찮다
            raise ValueError("단가는 0원보다 작을 수 없어요")
        if self.box_size is not None and self.box_size < 1:  # 0개짜리 박스는 없다
            raise ValueError("한 박스는 1개 이상이어야 해요")


class Line(NamedTuple):
    """계산 보기의 한 줄. 화면이 문장으로 바꿔 보여 준다."""

    kind: LineKind  # 무엇인지
    days: int | None  # 며칠치인지. 날수가 없는 줄은 None
    qty: int  # 더하거나(양수) 빼는(음수) 수량


class Shortage(NamedTuple):
    """도착 전 품절. "170개가 22일 뒤에 와서 그 전에 14일쯤 비어요"."""

    arrives_on: date  # 기다리는 물건이 오는 날
    qty: int  # 그날 오는 수량
    empty_days: int  # 새로 주문하지 않으면 그날까지 비는 날수


@dataclass(frozen=True)
class Suggestion:
    """계산 결과."""

    due: bool  # 지금 주문할 때인지
    basis: Basis | None  # 왜 보여 주는지. 보여 줄 때가 아니면 None
    suggested_qty: int  # 제안 수량. 주문할 때가 아니어도 구해 둔다
    order_qty: int  # 박스에 맞춘 실제 주문 수량
    amount: int | None  # 예상 금액. 단가를 모르면 None
    reorder_point: Fraction  # 이 수량까지 줄면 주문할 때
    arrival_on: date  # 오늘 주문하면 오는 날
    wait_today: int  # 오늘 주문하면 기다리는 날수
    wait_tomorrow: int  # 내일 주문하면 기다리는 날수
    stock_on_arrival: Fraction  # 새 주문이 오는 날 남아 있을 재고
    empty_days_if_ordered: int  # 오늘 주문해도 비는 날수. 1일 이상이면 급하다
    shortage: Shortage | None  # 오는 물건을 기다리다 비는 경우
    unconfirmed_qty: int  # 예정일을 모르거나 지나서 계산에서 뺀 수량
    stockout_on: date | None  # 예상 품절일. 그날 팔 것까지는 있다
    last_order_on: date | None  # 주문할 마지막 날. 오늘보다 앞이면 이미 늦었다
    next_due_on: date | None  # 다음 주문 예상일. 지금 주문할 때면 오늘
    lines: tuple[Line, ...]  # 계산 보기
    daily_source: DailySource  # 하루 판매량의 출처
    data_as_of: date | None  # 자료 기준일


class _Need(NamedTuple):
    """어느 하루를 기준으로 계산한 중간 결과. 날짜는 모두 '오늘부터 며칠 뒤'로 적는다."""

    amount: Fraction  # 올리기 전 필요한 수량
    compare: Fraction  # 주문하는 선과 비교할 재고
    left: Fraction  # 새 주문이 오는 날 남을 재고
    later: int  # 그 뒤 버틸 기간 안에 오는 수량
    gap_day: int | None  # 비는 날을 채우는 제안이면 기다리는 물건이 오는 날
    gap_before: int  # 그 물건보다 먼저 오는 수량


def reorder_point(today: date, daily: Fraction, rule: DeliveryRule, safety_days: int) -> Fraction:
    """주문해야 하는 선. 재고를 아직 모를 때도 구할 수 있다."""
    # 오늘 안 하면 내일 주문하게 되므로 둘 중 오래 걸리는 쪽으로 본다
    longest = max(wait_days(day, rule) for day in (today, today + ONE_DAY))
    return daily * (longest + safety_days)  # 예) 하루 10개 × (5일 + 여유 3일) = 80개


def suggest(i: SuggestInput) -> Suggestion:
    """언제 몇 개를 주문할지 계산한다."""
    incoming, unconfirmed = _split_incoming(i)  # 날짜를 아는 물건과 모르는 수량
    levels = _levels(i, incoming)  # 새로 주문하지 않을 때 날마다 남는 재고
    wait = wait_days(i.today, i.rule)  # 오늘 주문하면 기다리는 날수
    point = reorder_point(i.today, i.daily, i.rule, i.safety_days)  # 주문해야 하는 선
    now = _need(i, 0, levels[0], incoming)  # 오늘 필요한 수량
    qty = max(ceil(now.amount), 0)  # 올림은 여기서 한 번만 한다
    due = qty > 0 and now.compare <= point  # 살 것이 있고 선까지 줄었을 때
    next_due_on = i.today if due else _next_due(i, levels, incoming)  # 다음 주문 예상일
    box = i.box_size or 1  # 낱개로 사면 1개짜리 박스로 본다
    order_qty = ceil(Fraction(qty, box)) * box  # 박스에 맞춰 늘 올린다
    stockout_on = _stockout(i, levels)  # 예상 품절일
    return Suggestion(
        due=due,
        basis=_basis(i, due, qty, now.compare, point, next_due_on),
        suggested_qty=qty,
        order_qty=order_qty,
        amount=None if i.unit_price is None else order_qty * i.unit_price,  # 모르면 금액도 모름
        reorder_point=point,
        arrival_on=i.today + timedelta(days=wait),  # 오늘 주문하면 오는 날
        wait_today=wait,
        wait_tomorrow=wait_days(i.today + ONE_DAY, i.rule),
        stock_on_arrival=now.left,
        empty_days_if_ordered=_empty_days(i, levels, wait),  # 새 물건이 올 때까지 비는 날
        shortage=_shortage(i, levels, incoming, now.gap_day),
        unconfirmed_qty=unconfirmed,
        stockout_on=stockout_on,
        last_order_on=None if stockout_on is None else _last_order(stockout_on, i.rule),
        next_due_on=next_due_on,
        lines=_lines(i, now, wait, incoming, qty, order_qty),
        daily_source=i.daily_source,
        data_as_of=i.data_as_of,
    )


def _split_incoming(i: SuggestInput) -> tuple[dict[int, int], int]:
    """오는 물건을 '며칠 뒤에 몇 개'로 바꾸고, 언제 올지 모르는 수량을 따로 센다."""
    incoming: dict[int, int] = {}  # 며칠 뒤에 몇 개가 오는지
    unconfirmed = 0  # 언제 올지 몰라 뺀 수량
    for on, qty in i.incoming:  # 오는 물건을 하나씩 본다
        if on is None or on < i.today:  # 예정일을 모르거나 지났으면
            unconfirmed += qty  # 없다고 보고 수량만 알린다
        else:
            day = (on - i.today).days  # 며칠 뒤인지
            incoming[day] = incoming.get(day, 0) + qty  # 같은 날 오는 것은 합친다
    return incoming, unconfirmed


def _levels(i: SuggestInput, incoming: dict[int, int]) -> list[Fraction]:
    """새로 주문하지 않을 때 날마다 저녁에 남는 재고. 맨 앞은 오늘 저녁이다.

    다 떨어지고 더 올 물건도 없으면 거기서 멈춘다. 그 뒤는 모두 0개다.
    """
    levels = [Fraction(i.stock) + incoming.get(0, 0)]  # 오늘 올 물건은 내일부터 팔 수 있다
    last = max(incoming, default=0)  # 마지막 물건이 오는 날
    if i.daily:  # 안 팔리는 상품은 줄지 않으니 셀 것이 없다
        for day in range(1, LOOK_AHEAD_DAYS + 1):  # 내일부터 1년 뒤까지 하루씩
            if levels[-1] == 0 and day > last:  # 다 떨어졌고 더 올 것도 없으면
                break  # 멈춘다
            levels.append(_next_level(i, levels[-1]) + incoming.get(day, 0))  # 팔고 받는다
    return levels


def _next_level(i: SuggestInput, level: Fraction) -> Fraction:
    """하루 팔고 남는 재고. 있는 만큼만 팔린다."""
    return max(level - i.daily, Fraction(0))


def _need(i: SuggestInput, start: int, stock: Fraction, incoming: dict[int, int]) -> _Need:
    """start일 뒤에 stock개가 있을 때 필요한 수량을 구한다."""
    arrive = start + wait_days(i.today + timedelta(days=start), i.rule)  # 새 주문이 오는 날
    until = arrive + i.span_days + i.safety_days  # 버틸 기간의 마지막 날
    # 버틸 기간 안에 오는 물건만 날짜순으로
    coming = sorted((day, qty) for day, qty in incoming.items() if start < day <= until)

    left = stock  # 하루씩 팔고 남는 재고
    in_time = stock  # 비는 날이 생기기 전에 오는 것까지 더한 재고
    left_on_arrival = stock  # 새 주문이 오는 날 남을 재고
    empty = False  # 비는 날이 생겼는지
    for day in range(start + 1, until + 1):  # 다음 날부터 하루씩
        empty = empty or left == 0  # 아침에 물건이 없으면 비는 날이다
        arrived = incoming.get(day, 0)  # 그날 오는 물건
        in_time += 0 if empty else arrived  # 비기 전에 온 것만 더한다
        left = _next_level(i, left) + arrived  # 팔고 받는다
        if day == arrive:  # 새 주문이 오는 날이면
            left_on_arrival = left  # 그날 남은 재고를 적어 둔다

    later = [(day, qty) for day, qty in coming if day > arrive]  # 새 주문보다 늦게 오는 것
    late_qty = sum(qty for _, qty in later)  # 그 수량
    amount = i.daily * (i.span_days + i.safety_days) - left_on_arrival - late_qty  # 기본 수량
    gap, gap_day, gap_before = Fraction(0), None, 0  # 비는 날 수량
    before = 0  # 앞에서 본 물건의 수량
    for day, qty in later:  # 늦게 오는 물건마다
        missing = i.daily * (day - arrive) - left_on_arrival - before  # 그날까지 모자란 수량
        if missing > gap:  # 가장 많이 모자란 것을 고른다
            gap, gap_day, gap_before = missing, day, before
        before += qty  # 다음 물건을 볼 때는 이것도 있다
    # 비는 날이 있으면 늦게 오는 물건을 믿지 않고, 제때 있는 재고로 주문할 때인지 본다
    compare = in_time if gap else stock + sum(qty for _, qty in coming)
    if gap <= amount:  # 기본 수량이 더 많으면 비는 날도 함께 채워진다
        gap_day = None
    return _Need(max(amount, gap), compare, left_on_arrival, late_qty, gap_day, gap_before)


def _next_due(i: SuggestInput, levels: list[Fraction], incoming: dict[int, int]) -> date | None:
    """새로 주문하지 않고 팔기만 하면 언제 주문할 때가 되는지 찾는다."""
    for day in range(1, min(LOOK_AHEAD_DAYS, len(levels) - 1) + 1):  # 내일부터 하루씩
        today = i.today + timedelta(days=day)  # 그날
        point = reorder_point(today, i.daily, i.rule, i.safety_days)  # 그날 기준의 선
        if levels[day] <= point:  # 재고만으로도 넘으면 더 볼 것이 없다
            need = _need(i, day, levels[day], incoming)  # 그날 필요한 수량
            if need.amount > 0 and need.compare <= point:  # 주문할 때가 되었으면
                return today
    return None  # 1년 안에는 없다


def _basis(
    i: SuggestInput, due: bool, qty: int, stock: Fraction, point: Fraction, next_due_on: date | None
) -> Basis | None:
    """왜 보여 주는지 정한다. 오늘 화면, 승인 직전 계산, 곧 주문할 상품이 함께 쓴다."""
    if due or qty == 0:  # 지금 주문할 때거나 살 것이 없으면
        return "due" if due else None
    weekday = i.today.weekday()  # 오늘 요일
    if not i.rule.delivers_weekend and FRIDAY <= weekday < SUNDAY:  # 금·토요일이면
        sunday = i.today + timedelta(days=SUNDAY - weekday)  # 이번 일요일
        if next_due_on is not None and next_due_on <= sunday:  # 주말에 때가 되면
            return "weekend_ahead"  # 미리 제안한다. 주말에는 알림이 쉬기 때문이다
    return "soon" if stock <= point + i.daily * SOON_DAYS else None


def _empty_days(i: SuggestInput, levels: list[Fraction], until: int) -> int:
    """내일부터 until일 뒤까지, 아침에 팔 물건이 없는 날수."""
    if not i.daily:  # 안 팔리는 상품은 비는 날을 따지지 않는다
        return 0
    # 어제 저녁에 0개면 오늘 아침에 없다. 목록이 끝난 뒤는 모두 0개다
    return sum(left == 0 for left in levels[:until]) + max(until - len(levels), 0)


def _shortage(
    i: SuggestInput, levels: list[Fraction], incoming: dict[int, int], gap_day: int | None
) -> Shortage | None:
    """오는 물건을 기다리다 비는지 본다. 주문할 때가 아니어도 알려 준다."""
    # 수량을 정한 물건이 없거나, 하루치가 조금 모자랄 뿐 비는 날은 없으면
    if gap_day is None or not _empty_days(i, levels, gap_day):
        # 비는 날이 있는 첫 물건을 찾는다
        gap_day = next((day for day in sorted(incoming) if _empty_days(i, levels, day)), None)
    if gap_day is None:  # 비는 날이 없으면
        return None  # 알릴 것도 없다
    empty = _empty_days(i, levels, gap_day)  # 그날까지 비는 날수
    return Shortage(i.today + timedelta(days=gap_day), incoming[gap_day], empty)


def _stockout(i: SuggestInput, levels: list[Fraction]) -> date | None:
    """재고가 0이 되는 날. 1년 안에 없으면 None."""
    if not i.daily:  # 안 팔리는 상품은 떨어지지 않는다
        return None
    days = (day for day, left in enumerate(levels[: LOOK_AHEAD_DAYS + 1]) if left == 0)
    day = next(days, None)  # 처음 0개가 되는 날
    return None if day is None else i.today + timedelta(days=day)


def _last_order(stockout_on: date, rule: DeliveryRule) -> date | None:
    """예상 품절일까지 물건이 오는 마지막 주문일을 찾는다."""
    day = stockout_on - timedelta(days=rule.lead_days)  # 아무리 빨라도 이날에는 주문해야 한다
    for _ in range(LOOK_AHEAD_DAYS):  # 하루씩 앞으로 가 본다
        if arrival_date(day, rule) <= stockout_on:  # 제때 오면
            return day  # 이날이 마지막 날이다
        day -= ONE_DAY  # 쉬는 날이 있으면 더 일찍 주문해야 한다
    return None  # 쉬는 날이 너무 길면 말하지 않는다


def _lines(
    i: SuggestInput, now: _Need, wait: int, incoming: dict[int, int], qty: int, order_qty: int
) -> tuple[Line, ...]:
    """왜 이 수량인지 보여 주는 줄. 모두 더하면 주문 수량이 된다. 01 문서 7-3절의 표."""
    if qty == 0:  # 주문할 것이 없으면
        return ()  # 보여 줄 이유도 없다
    left = Line("stock_on_arrival", None, -round(now.left))  # 새 주문이 오는 날 남을 재고
    if now.gap_day is not None:  # 비는 날을 채우는 제안이면
        days = now.gap_day - wait  # 기다리는 물건이 올 때까지의 날수
        minus = [left, Line("incoming", None, -now.gap_before)]  # 있는 것과 그 전에 오는 것
        plus = [Line("until_next", days, qty - sum(line.qty for line in minus))]  # 그동안 팔 것
    else:
        plus = [Line("after_arrival", i.span_days, round(i.daily * i.span_days))]  # 온 뒤 팔 것
        minus = [Line("incoming", None, -now.later)]  # 이미 주문해서 오는 것
        if any(day <= wait for day in incoming):  # 새 주문이 오기 전에 다른 물건이 오면
            minus.insert(0, left)  # 그날 남을 재고로 보여 준다
        elif i.stock >= i.daily * wait:  # 물건이 올 때까지 재고가 버티면
            plus.insert(0, Line("until_arrival", wait, round(i.daily * wait)))  # 오는 동안 팔 것
            minus.insert(0, Line("stock", None, -round(i.stock)))  # 지금 있는 재고
        # 줄마다 정수로 보여 주느라 어긋난 1~2개는 여유분에서 맞춘다
        safety = qty - sum(line.qty for line in plus + minus)
        if safety < 0:  # 아주 천천히 팔리면 1개까지 모자랄 수 있다
            plus[-1] = plus[-1]._replace(qty=plus[-1].qty + safety)  # 온 뒤 팔 것에서 뺀다
            safety = 0  # 여유분이 0보다 작을 수는 없다
        plus.append(Line("safety", i.safety_days, safety))
    lines = [*plus, *(line for line in minus if line.qty)]  # 빼는 것이 0개면 보여 주지 않는다
    if order_qty > qty:  # 박스에 맞춰 늘었으면
        lines.append(Line("box", None, order_qty - qty))  # 늘어난 만큼 적는다
    return tuple(lines)
