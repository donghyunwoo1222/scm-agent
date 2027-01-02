"""상품과 제안을 화면에 줄 모양으로 바꾼다. 여기에서는 새로 계산하지 않는다."""

from fractions import Fraction  # 소수 오차가 없는 분수
from math import ceil, floor  # 올림, 내림

from app.calc.sales import DailySales  # 파는 곳 하나의 하루 판매량
from app.message import needs_short_name  # 짧은 이름을 물을지
from app.models import Supplier  # 거래처 표
from app.shop.facts import DUE, RECOUNT_AFTER_DAYS, Facts, Plan  # 상품에 대해 읽고 계산한 것


def supplier_ref(supplier: Supplier | None) -> dict | None:
    """거래처의 번호와 이름만."""
    return supplier and {"id": supplier.id, "name": supplier.name}


def daily_text(daily: Fraction | None, unit: str = "개") -> str:  # 재고를 세는 단위를 쓴다
    """하루 판매량을 사람이 읽는 글로. 예) 하루 10개, 하루 6.7개, 한 달에 1개."""
    if daily is None:
        return "판매량 모름"
    if 0 < daily < Fraction(1, 10):  # 소수 한 자리로 적으면 0개로 보이는 상품
        return f"한 달에 {ceil(daily * 30)}{unit}"  # 아주 적으면 한 달치로 보여 준다
    shown = round(daily, 1)  # 소수 한 자리까지
    return (
        f"하루 {shown.numerator:,}{unit}" if shown.denominator == 1 else f"하루 {float(shown):,.1f}{unit}"
    )


def places_view(facts: Facts) -> list[dict]:
    """파는 곳마다 하루 몇 개이고 어떻게 구했는지. 판매 파일과 이어지지 않았으면 비어 있다."""

    def one(name: str, place: DailySales) -> dict:
        """파는 곳 하나."""
        return {
            "channel": name,
            "basis": place.basis,
            "daily_text": daily_text(place.per_day, facts.unit_label),  # 재고와 같은 단위
            "days": place.days,  # 평균을 낼 때 나눈 날수
            "last_on": place.last_on,  # 판매 기록이 있는 마지막 날
            "days_old": place.last_on and (facts.today - place.last_on).days,
        }

    return [one(name, place) for name, place in facts.places.items()]


def item_key(facts: Facts) -> dict:
    """상품을 알아보는 칸들. 여러 목록이 함께 쓴다."""
    return {
        "product_id": facts.product.id,
        "name": facts.name,
        "option_name": facts.product.shown_option,
        **({"stock_unit": facts.stock_unit} if facts.stock_unit else {}),  # 세트 상품만 단위를 붙인다
    }


def hold_view(facts: Facts) -> dict:
    """왜 언제까지 미뤘는지."""
    return {"reason": facts.hold.reason, "until_on": facts.hold_until}


def when_view(facts: Facts, plan: Plan | None) -> dict:
    """언제 떨어지는지와 급한지. 상품 화면과 제안이 함께 쓴다."""
    result = plan and plan.result  # 계산할 수 없는 상품이면 None
    stockout_on = result and result.stockout_on
    return {
        "stockout_on": stockout_on,
        "days_left": stockout_on and (stockout_on - facts.today).days,
        # 지금 주문해도 팔 물건이 없는 날이 하루라도 생기면 급하다
        "urgent": bool(result and result.empty_days_if_ordered and plan.basis),
    }


def product_view(facts: Facts) -> dict:
    """상품 화면의 한 줄."""
    product, group, plan, stock = facts.product, facts.group, facts.usual, facts.stock
    point = facts.reorder_point  # 이 수량까지 줄면 주문할 때
    rule = facts.set_rule_on(facts.today)  # 지금 쓰는 세트 답변
    set_rule = None  # 일반 상품이면 물을 일이 없다
    if rule or facts.set_pending:  # 세트 답을 묻거나 답을 고칠 때 쓴다
        set_rule = {
            "pending": facts.set_pending,  # 아직 답하지 않았는지
            "hint": facts.set_candidate[1],  # 이름에서 찾은 수
            "unit": rule.unit if rule else None,  # 낱개 또는 세트
            "per_sale": rule.per_sale if rule else None,  # 판매 한 건의 수
            "counted": facts.count and {"quantity": facts.count.quantity, "on": facts.count.happened_on},  # 전에 센 재고
            "incoming": [{"id": line.id, "quantity": left, "due_on": line.due_on}
                         for line, left in facts.coming],  # 주문 줄마다 새 수량을 확인한다
        }
    return {
        "id": product.id,
        "group_id": group.id,
        "name": group.name,
        "short_name": group.short_name,
        "display_name": facts.name,
        "option_name": product.shown_option,
        "supplier": supplier_ref(facts.supplier),
        "sales_qty": product.sales_answer_qty,
        "sales_days": product.sales_answer_days,
        "daily_text": "자료 없음" if facts.set_pending else daily_text(facts.daily, facts.unit_label),
        "set_rule": set_rule,  # 세트 재고를 세거나 답을 고칠 때 쓴다
        "source": facts.source,
        "places": places_view(facts),
        "unit_price": product.unit_price,
        "box_size": product.box_size,
        "status": product.status,
        "stock": stock  # 한 번도 안 셌으면 0이 아니라 null
        and {
            "expected": floor(stock.quantity),
            "counted": facts.count.quantity,
            "counted_on": facts.count.happened_on,
            "as_of": facts.data_as_of,
            "needs_count": stock.mismatch or recount_view(facts) is not None,
            "mismatch": stock.mismatch,
        },
        "reorder_point": None if point is None else ceil(point),
        "incoming_qty": facts.incoming_qty,
        "next_due_on": plan and plan.result.next_due_on,
        "hold": hold_view(facts) if facts.on_hold else None,
        **when_view(facts, plan),
        "due": plan is not None and plan.basis in DUE,
    }


def recount_view(facts: Facts) -> dict | None:
    """센 지 오래됐거나 재고가 안 맞으면 "지금 50개 맞나요?"를 묻는다."""
    days = (facts.today - facts.count.happened_on).days  # 센 뒤 지난 날수
    wrong = facts.stock.mismatch  # 센 것보다 더 팔렸다. 새로 세면 풀린다
    if days <= RECOUNT_AFTER_DAYS and not wrong:
        return None
    return {"expected": floor(facts.stock.quantity), "days_since": days, "mismatch": wrong}


def learned_view(facts: Facts, plan: Plan) -> dict | None:
    """배운 값으로 계산했으면 무엇을 배웠는지와, 전 값이면 몇 개였을지."""
    # 다른 거래처의 조건으로 미리 본 계산에는 이 거래처에서 배운 값이 들어 있지 않다
    if plan is not facts.usual or plan.basis not in DUE or facts.past is None:
        return None
    old = facts.past.usual  # 전 값으로 한 계산
    return {
        "answer_id": facts.learned.id,  # 되돌릴 답
        "kind": facts.learned.kind,
        # 전 값으로는 아직 주문할 때가 아니면 null
        "before_qty": old.result.order_qty if old and old.basis in DUE else None,
    }


def item_view(facts: Facts, plan: Plan) -> dict:
    """제안 한 줄. 승인하기 전에 봐야 하는 것이 모두 들어 있다."""
    given, result = plan.given, plan.result  # 넣은 값과 결과
    short = result.shortage  # 오는 물건을 기다리다 비는 경우
    return {
        **item_key(facts),
        "group_id": facts.group.id,
        "needs_short_name": needs_short_name(facts.group.name, facts.group.short_name),
        "basis": plan.basis,
        "suggested_qty": result.suggested_qty,
        "order_qty": result.order_qty,
        "unit_price": given.unit_price,
        "amount": result.amount,
        "box_size": given.box_size,
        "stock_expected": floor(given.stock),
        "daily_text": daily_text(given.daily, facts.unit_label),  # 재고와 같은 단위
        "source": given.daily_source,
        "places": places_view(facts),
        "data_as_of": given.data_as_of,
        **when_view(facts, plan),
        "arrival_on": result.arrival_on,
        "wait_today": result.wait_today,
        "wait_tomorrow": result.wait_tomorrow,
        "empty_days": result.empty_days_if_ordered,
        "shortage": short
        and {
            "arrives_on": short.arrives_on,
            "days": (short.arrives_on - facts.today).days,  # 며칠 뒤에 오는지
            "qty": short.qty,
            "empty_days": short.empty_days,
        },
        "unconfirmed_qty": result.unconfirmed_qty,
        "recount": recount_view(facts),
        "lines": [line._asdict() for line in result.lines],
        "last_order": facts.last_order
        and {"ordered_on": facts.last_order[0], "qty": facts.last_order[1]},
        "span_days": given.span_days,
        "safety_days": given.safety_days,
        "incoming_qty": facts.incoming_qty,
        "learned": learned_view(facts, plan),
    }
