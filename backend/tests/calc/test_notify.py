"""알림을 언제, 어떤 말로 보낼지. 01 문서 7-8절 N96~N103을 규칙만으로 본다."""

from datetime import date, datetime, timedelta  # 날짜와 시각

import pytest  # 테스트 도구

from app.calc.notify import Goods, file_due, is_away, notice, whose_turn  # 시험할 함수
from app.clock import SEOUL  # 한국 시간

TODAY = date(2026, 12, 29)  # 화요일
SATURDAY = date(2027, 1, 2)
URGENT = Goods(urgent=True, wanted=True)  # 재고 10
WANTED = Goods(wanted=True)  # 재고 50이나 11
WAITING = Goods(waiting=True)  # 승인만 함
LATE = Goods(late=True)  # 예정일이 새로 지남


def turn(hour: int, minute: int = 0, chosen: int = 9, daily_on=None, urgent_on=None):
    """그 시각에 할 차례인 것."""
    now = datetime(2026, 12, 29, hour, minute, tzinfo=SEOUL)
    return whose_turn(now, chosen, daily_on, urgent_on)


@pytest.mark.parametrize(
    ("goods", "text"),
    [
        ([WANTED] * 4, "주문할 때가 된 상품이 4개 있어요"),  # N96
        (  # N97
            [URGENT] + [WANTED] * 3,
            "내일까지 다 떨어질 것 같은 상품이 1개 있어요. 확인할 것이 더 있어요",
        ),
        ([URGENT], "내일까지 다 떨어질 것 같은 상품이 1개 있어요"),
        ([WAITING], "아직 주문을 안 보낸 상품이 1개 있어요"),  # N99
        ([LATE], "도착했는지 확인할 상품이 1개 있어요"),  # N100
        ([WANTED, WAITING], "주문할 때가 된 상품이 1개 있어요. 확인할 것이 더 있어요"),
        ([WAITING, LATE], "아직 주문을 안 보낸 상품이 1개 있어요. 확인할 것이 더 있어요"),
        ([Goods()], None),  # 볼 것이 없다
        ([], None),
    ],
)
def test_daily_text(goods, text):
    """가장 급한 묶음만 세고, 남은 것은 있다고만 한다."""
    assert notice("daily", TODAY, goods) == text


def test_afternoon_only_urgent():
    """N97, N98: 3시에는 새로 급해진 것만 알린다."""
    assert notice("urgent", TODAY, [WANTED, WAITING, LATE]) is None
    text = "내일까지 다 떨어질 것 같은 상품이 1개 있어요"
    assert notice("urgent", TODAY, [URGENT, WANTED]) == text


def test_weekend_skips_suppliers_that_rest():
    """N101: 토요일에는 주말에도 오는 거래처의 상품만 센다. 월요일에는 모두 센다."""
    goods = [WANTED, *[WANTED._replace(delivers_weekend=False)] * 2]
    assert notice("daily", SATURDAY, goods) == "주문할 때가 된 상품이 1개 있어요"
    monday = SATURDAY + timedelta(days=2)
    assert notice("daily", monday, goods) == "주문할 때가 된 상품이 3개 있어요"
    resting = [URGENT._replace(delivers_weekend=False)]
    assert notice("daily", SATURDAY, resting) is None
    assert notice("urgent", SATURDAY, resting) is None  # 급한 알림도 같은 기준으로 쉰다


def test_turn():
    """N102: 고른 시간이 지났고 오늘 안 했으면 한 번. 21시부터는 그날을 건너뛴다."""
    assert turn(8, 59) is None
    assert turn(9) == "daily"
    assert turn(11, 30) == "daily"  # 늦게 켜져도 한다
    assert turn(11, 35, daily_on=TODAY) is None  # 오늘 이미 했다
    assert turn(20, 59) == "daily"
    assert turn(21, 10) is None
    assert turn(9, daily_on=TODAY - timedelta(days=1)) == "daily"  # 어제 한 것은 상관없다


def test_urgent_turn():
    """3시 뒤에 한 번. 묶음이 밀려 있으면 묶음이 먼저다."""
    assert turn(14, 59, daily_on=TODAY) is None
    assert turn(15, daily_on=TODAY) == "urgent"
    assert turn(15, 5, daily_on=TODAY, urgent_on=TODAY) is None
    assert turn(15) == "daily"  # 둘 다 밀렸다
    assert turn(15, chosen=20) == "urgent"  # 저녁에 받기로 했으면 급한 것이 먼저 온다
    assert turn(21, daily_on=TODAY) is None


def test_away():
    """N103: 14일째 멈춘다. 그날이 주말이면 월요일까지 기다린다."""
    assert is_away(TODAY, date(2026, 12, 15))
    assert not is_away(TODAY, date(2026, 12, 16))
    assert not is_away(SATURDAY, date(2026, 12, 19))  # 14일이 지났지만 토요일이다
    assert is_away(SATURDAY + timedelta(days=2), date(2026, 12, 19))


def test_old_sales_file():
    """판매 자료가 7일을 넘으면 새 파일을 올려 달라고 한다. 더 급한 것이 있으면 그것이 먼저다."""
    text = "판매 자료가 오래됐어요. 새 파일을 올려 주세요"
    assert notice("daily", TODAY, [], 8) == text
    assert notice("daily", TODAY, [WANTED], 8).endswith("1개 있어요. 확인할 것이 더 있어요")
    assert notice("daily", TODAY, [], 7) is None
    assert notice("daily", TODAY, [], None) is None  # 파일을 올린 적이 없다
    assert notice("urgent", TODAY, [], 8) is None


def test_file_is_told_weekly():
    """날마다 조르지 않고 일주일에 한 번만 알린다. 주말이면 월요일로 미룬다."""
    told = [n for n in range(1, 30) if file_due(TODAY, n)]  # 화요일
    assert told == [8, 15, 22, 29]
    assert not file_due(SATURDAY, 8)
    monday = SATURDAY + timedelta(days=2)
    assert [n for n in range(1, 16) if file_due(monday, n)] == [8, 9, 10, 15]
