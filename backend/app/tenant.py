"""사업장 분리. 업무 자료를 찾을 때는 늘 이 세 함수만 쓴다.

기존 SCM AX의 app/services/tenant.py에서 가져왔다. 회사 번호를 사업장 번호로 바꾸고, 줄 잠금은
뺐다. 바꾸는 요청은 app/idempotency.py가 사업장 전체를 먼저 잠그기 때문이다.
사업장 번호는 요청 내용이 아니라 로그인 정보(me.workspace_id)에서만 가져와 넘긴다.
"""

from sqlalchemy import Select, select  # 찾는 문장
from sqlalchemy.orm import Session  # DB 작업 단위

from app.errors import AppError  # 업무 오류
from app.models import Owned  # 사업장 번호가 있는 표의 부모

MAX_ID = 2**63 - 1  # DB 번호 칸에 들어가는 가장 큰 수


def scoped[M: Owned](workspace_id: int, model: type[M]) -> Select[tuple[M]]:
    """목록을 찾는 시작점. 우리 사업장 것만 남기는 조건이 이미 붙어 있다."""
    return select(model).where(model.workspace_id == workspace_id)


def get_owned[M: Owned](workspace_id: int, db: Session, model: type[M], row_id: int) -> M:
    """번호로 한 줄을 찾는다. 없는 번호와 다른 사업장의 번호는 똑같이 "없음"이다."""
    row = None  # 아직 못 찾았다
    if (
        0 < row_id <= MAX_ID
    ):  # DB에 넣을 수 없는 큰 수는 찾지 않는다(그대로 넣으면 서버 오류가 난다)
        row = db.scalar(
            scoped(workspace_id, model).where(model.id == row_id)
        )  # 두 조건을 함께 본다
    if row is None:  # 다른 사업장에 있다는 사실도 알려 주지 않는다
        raise AppError(404, "NOT_FOUND", "찾을 수 없어요")
    return row


def check_ref[M: Owned](
    workspace_id: int, db: Session, model: type[M], row_id: int, field: str
) -> M:
    """요청 내용이 가리키는 번호를 확인한다. 못 찾으면 어느 칸이 틀렸는지도 알린다."""
    try:
        return get_owned(workspace_id, db, model, row_id)  # 찾는 방법은 같다
    except AppError as error:
        error.details = [{"field": field, "reason": "not_found"}]  # 틀린 칸 이름을 붙인다
        raise
