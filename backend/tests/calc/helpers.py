"""정답 예시의 공통 조건. 01 문서 7-8절과 같다."""

from datetime import date  # 날짜
from fractions import Fraction  # 소수 오차가 없는 분수

from app.calc.delivery import DeliveryRule  # 거래처가 오는 규칙
from app.calc.suggest import SuggestInput, Suggestion, suggest  # 시험할 계산

TODAY = date(2026, 12, 28)  # 고정한 오늘 (월요일)


def calc(**changes) -> Suggestion:
    """공통 조건에서 다른 것만 적어 계산한다."""
    base = {
        "today": TODAY,
        "stock": 50,  # 재고 50개
        "daily": Fraction(10),  # 하루 10개
        "rule": DeliveryRule(lead_days=5),  # 주말에도 5일 걸리고 쉬는 날이 없다
        "span_days": 14,  # 2주치
        "safety_days": 3,  # 여유 3일
        "unit_price": 3000,  # 단가 3,000원
    }
    return suggest(SuggestInput(**{**base, **changes}))  # 바꾼 값으로 덮어쓰고 계산한다
