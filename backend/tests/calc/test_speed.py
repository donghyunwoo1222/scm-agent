"""7-6절의 판매 속도와 경계값을 먼저 고정한다."""

from datetime import date, timedelta  # 고정 날짜와 날수
from fractions import Fraction  # 정확한 평균

import pytest  # 여러 정답을 같은 시험에 넣는다

from app.calc.speed import detect_speed  # 시험할 속도 규칙

TODAY = date(2026, 12, 28)  # 오늘을 인자로 준다


def days(quantities):  # 어제까지 확보한 판매 자료를 만든다
    return {TODAY - timedelta(days=len(quantities) - n): q for n, q in enumerate(quantities)}


@pytest.mark.parametrize("recent,direction", [(20, "up"), (4, "down")])
def test_n35_n36(recent, direction):  # 기획서의 23일과 7일을 그대로 쓴다
    found = detect_speed({"one": days([10] * 23 + [recent] * 7)}, frozenset(), TODAY)
    assert (found.direction, found.usual, found.recent) == (direction, 10, recent)
    assert found.since == TODAY - timedelta(days=7)  # 마지막 7일의 첫날이다


@pytest.mark.parametrize("usual,recent,expected", [(1, 2, False), (1, 3, True), (6, 3, True), (10, 19, False), (0, 3, True), (3, 0, True), (0, 0, False)])
def test_thresholds(usual, recent, expected):  # 2배와 큰 쪽 3개의 경계를 고정한다
    sold = days([usual] * 7 + [recent] * 7)  # 지난 14일의 두 구간이다
    sold[TODAY - timedelta(days=31)] = 1  # 전부터 판 상품이라 그 뒤 0개인 날도 센다
    found = detect_speed({"one": sold}, frozenset(), TODAY)
    assert bool(found) is expected


def test_days_before_first_sale_do_not_make_speed_question():  # 7-1절대로 첫 판매 전은 뺀다
    sold = days([0] * 23 + [3] * 7)  # 새 상품이라 최근 7일에 처음 팔렸다
    assert detect_speed({"one": sold}, frozenset(), TODAY) is None


def test_missing_stockouts_and_old_data():  # 확보한 날과 품절일과 묵은 자료를 구분한다
    sold = days([10] * 23 + [20] * 7)  # 정상 자료다
    assert detect_speed({"one": sold, "two": {}}, frozenset(), TODAY) is None
    assert detect_speed({"one": days([10] * 6 + [20] * 7)}, frozenset(), TODAY) is None
    assert detect_speed({"one": sold}, frozenset(list(sold)[-7:]), TODAY) is None
    assert detect_speed({"one": sold}, frozenset(), TODAY + timedelta(days=6))
    assert detect_speed({"one": sold}, frozenset(), TODAY + timedelta(days=7)) is None


def test_common_days_and_exact_average():  # 모든 곳에 자료가 있는 날만 더한다
    one = days([3] * 23 + [7] * 7)  # 첫 곳의 판매다
    two = days([1] * 23 + [2] * 7)  # 둘째 곳의 판매다
    del two[min(two)]  # 빠진 날은 0으로 채우지 않는다
    found = detect_speed({"one": one, "two": two}, frozenset(), TODAY)
    assert (found.usual, found.recent) == (Fraction(4), Fraction(9))
