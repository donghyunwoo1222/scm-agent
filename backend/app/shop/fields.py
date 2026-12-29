"""요청 내용의 칸. 말이 안 되는 값은 여기에서 422로 막는다."""

from collections.abc import Hashable  # 겹치는지 비교할 수 있는 값
from datetime import date, timedelta  # 날짜와 날수
from typing import Annotated  # 타입에 조건을 덧붙이는 도구

from pydantic import AfterValidator, BaseModel, Field, StringConstraints  # 칸의 조건

from app.errors import AppError  # 업무 오류
from app.tenant import MAX_ID  # DB 번호 칸에 들어가는 가장 큰 수

DUE_LIMIT_DAYS = 365  # 예정일은 오늘부터 이만큼까지만 받는다

Id = Annotated[int, Field(ge=1, le=MAX_ID)]  # 다른 줄을 가리키는 번호
Amount = Annotated[int, Field(ge=0, le=1_000_000)]  # 0개 이상인 수량
OrderQty = Annotated[int, Field(ge=1, le=1_000_000)]  # 1개 이상인 수량
Price = Annotated[int, Field(ge=0, le=1_000_000_000)]  # 원 단위 금액
Days = Annotated[int, Field(ge=1, le=365)]  # 날수
# 앞뒤 빈칸을 떼고, 줄바꿈 같은 보이지 않는 글자는 막는다(보낼 글의 줄이 깨진다)
Name = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=200, pattern=r"^[^\x00-\x1f]+$"
    ),
]


def _no_repeat(rows: list) -> list:
    """한 요청에 같은 상품이나 줄이 두 번 있으면 막는다."""
    seen: set[Hashable] = set()  # 앞에서 본 번호
    for row in rows:
        # 번호 목록이면 값 그대로, 상품 목록이면 product_id, 주문 줄이면 id를 본다
        key = row if isinstance(row, int) else getattr(row, "product_id", None) or row.id
        if key in seen:
            raise ValueError("같은 것이 두 번 있어요")
        seen.add(key)
    return rows


type Many[T] = Annotated[list[T], Field(min_length=1, max_length=500)]  # 한 줄 이상인 목록
# 한 줄 이상이고 서로 다른 것만 있는 목록. 예) Rows[Id], Rows[ApproveItem]
type Rows[T] = Annotated[Many[T], AfterValidator(_no_repeat)]
# 파일로 한꺼번에 받는 목록. 파일의 줄 수만큼 받는다
type FileRows[T] = Annotated[
    list[T], Field(min_length=1, max_length=10_000), AfterValidator(_no_repeat)
]


def invalid(field: str, reason: str) -> AppError:
    """요청 모양은 맞지만 지금 받을 수 없는 값일 때의 오류."""
    details = [{"field": field, "reason": reason}]  # 어느 칸이 왜 틀렸는지
    return AppError(422, "VALIDATION_ERROR", reason, details)


def check_due(due_on: date | None, today: date) -> None:
    """예정일은 오늘부터 365일까지만 받는다. 아주 먼 날짜는 계산이 오래 걸린다."""
    if due_on and not today <= due_on <= today + timedelta(days=DUE_LIMIT_DAYS):
        raise invalid("due_on", "도착 예정일은 오늘부터 1년 안으로 적어 주세요")


class LineRef(BaseModel):
    """주문 줄 하나와 화면에서 본 번호."""

    id: Id  # 주문 줄
    version: int  # 화면에서 본 바뀐 횟수. 다르면 다른 기기에서 바꾼 것이다
