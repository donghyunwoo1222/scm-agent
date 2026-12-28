"""알림을 언제, 어떤 말로 보낼지 정한다. 01 문서 6-4절. 날짜와 시각은 모두 한국 시간이다."""

from collections.abc import Iterable  # 차례로 꺼낼 수 있는 것
from datetime import date, datetime  # 날짜와 시각
from typing import Literal, NamedTuple  # 정해 둔 값, 이름 붙은 묶음

from app.calc.delivery import SATURDAY  # 토요일 번호

DEFAULT_HOUR = 9  # 시간을 고르지 않았으면 오전 9시
FIRST_HOUR, LAST_HOUR = 7, 20  # 고를 수 있는 시간 [임시]
URGENT_HOUR = 15  # 급한 상품을 한 번 더 보는 시간
NIGHT_HOUR = 21  # 이때부터는 보내지 않는다 [임시]
AWAY_DAYS = 14  # 이만큼 안 열면 마지막 알림을 보내고 멈춘다

Turn = Literal["daily", "urgent"]  # 매일 묶음, 급한 알림

# 잠금 화면에 보이므로 상품명, 금액, 거래처명을 넣지 않는다
STOP_TEXT = "2주 동안 안 여셔서 알림을 멈출게요. 앱을 열면 다시 알려 드려요"
TEXTS = {  # 급한 순서. 이름은 아래 Goods의 칸과 같다
    "urgent": "내일까지 다 떨어질 것 같은 상품이 {}개 있어요",
    "wanted": "주문할 때가 된 상품이 {}개 있어요",
    "waiting": "아직 주문을 안 보낸 상품이 {}개 있어요",
    "late": "도착했는지 확인할 상품이 {}개 있어요",
}
MORE_TEXT = ". 확인할 것이 더 있어요"


class Goods(NamedTuple):
    """상품 하나에서 알림에 쓰는 것. 미룬 상품과 안 파는 상품은 넣지 않는다."""

    urgent: bool = False  # 내일까지 떨어지고, 할 일이 있고, 아직 안 알렸다
    wanted: bool = False  # 주문할 때가 됐다
    waiting: bool = False  # 승인했지만 아직 주문 전이다
    late: bool = False  # 도착 예정일이 새로 지났다
    delivers_weekend: bool = True  # 주말에도 오는 거래처의 상품인지


def whose_turn(
    now: datetime, hour: int, daily_on: date | None, urgent_on: date | None
) -> Turn | None:
    """지금 할 차례인 것. 놓친 것은 21시 전까지 다음 실행에서 하고, 그 뒤에는 건너뛴다."""
    if now.hour >= NIGHT_HOUR:  # 밤에는 보내지 않는다
        return None
    if now.hour >= hour and daily_on != now.date():  # 오늘 묶음을 아직 안 했다
        return "daily"  # 급한 것과 겹치면 묶음이 먼저다. 급한 것은 다음 실행에서 본다
    return "urgent" if now.hour >= URGENT_HOUR and urgent_on != now.date() else None


def is_away(today: date, seen_on: date) -> bool:
    """2주 동안 안 열어서 멈출 때인지. 주말에는 쉬므로 월요일에 멈춘다."""
    return today.weekday() < SATURDAY and (today - seen_on).days >= AWAY_DAYS


def may_tell(today: date, goods: Goods) -> bool:
    """오늘 알려도 되는 상품인지. 토·일에는 주말에도 오는 거래처의 상품만 알린다."""
    return goods.delivers_weekend or today.weekday() < SATURDAY


def notice(turn: Turn, today: date, goods: Iterable[Goods]) -> str | None:
    """보낼 말 하나. 여러 가지면 가장 급한 것만 세고 나머지는 있다고만 한다. 없으면 None."""
    goods = [g for g in goods if may_tell(today, g)]
    for kind, text in TEXTS.items():
        count = sum(getattr(g, kind) for g in goods)
        if turn == "urgent":  # 3시에는 새로 급해진 것만 알린다
            return text.format(count) if count else None
        if count:
            rest = [g for g in goods if not getattr(g, kind)]  # 세지 않은 상품
            more = any(g.wanted or g.waiting or g.late for g in rest)
            return text.format(count) + (MORE_TEXT if more else "")
    return None
