"""기존 SCM AX 엔진의 산술 테스트에서 옮긴 것. 원본: backend/tests/test_recommend_calc.py"""

from tests.calc.helpers import calc  # 공통 조건


def test_s1_s2_same_as_before():
    """S1, S2: 여유분이 20개(2일치)일 때 재고 50이면 160개, 150이면 제안 없음."""
    assert (calc(safety_days=2).reorder_point, calc(safety_days=2).suggested_qty) == (70, 160)
    assert not calc(safety_days=2, stock=150).due


def test_s15_new_rule_for_empty_days():
    """S15: 재고 0이면 예전에는 230개(3박스). 비는 5일은 팔리지 않는다고 보므로 180개(2박스)다."""
    r = calc(safety_days=4, stock=0, box_size=100)
    assert (r.suggested_qty, r.order_qty) == (180, 200)


def test_s16_exact_box():
    """S16: 정확히 2박스면 더 올리지 않는다."""
    r = calc(safety_days=6, stock=0, box_size=100)
    assert (r.suggested_qty, r.order_qty) == (200, 200)
