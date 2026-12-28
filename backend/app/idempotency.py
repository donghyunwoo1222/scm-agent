"""같은 요청이 두 번 와도 한 번만 처리한다.

기존 SCM AX의 app/services/idempotency.py에서 생각만 가져왔다. 거기서는 요청 번호 줄을 먼저 넣어
기다리게 했고, 여기서는 사업장 줄을 잠가 한 사업장의 바꾸는 일을 한 줄로 세운다.

한 트랜잭션(모두 되거나 모두 안 되는 묶음) 안의 순서:
1. 사업장 줄을 잠근다. 같은 사업장의 다른 요청은 여기서 기다린다.
2. 이미 처리한 요청 번호면 저장된 답을 돌려준다. 같은 번호에 다른 내용이면 거절한다.
3. 일을 하고, 요청 번호와 답을 함께 저장한다. 중간에 실패하면 셋 다 없던 일이 된다.
"""

import hashlib  # 내용을 짧은 지문(해시)으로 바꾸는 도구
import json  # 값을 글자로 바꾸는 도구
from collections.abc import Callable  # 함수를 받는 타입
from typing import Annotated  # 타입에 설명을 덧붙이는 도구

from fastapi import Depends, Header, Request  # 요청에서 값을 꺼내는 기능
from fastapi.encoders import jsonable_encoder  # 날짜 같은 값을 JSON에 넣을 수 있게 바꾼다
from sqlalchemy import select  # 찾는 문장
from sqlalchemy.orm import Session  # DB 작업 단위

from app.auth.session import Me  # 로그인한 사람
from app.db import DB  # 요청마다 빌리는 DB 작업 단위
from app.errors import AppError  # 업무 오류
from app.models import RequestKey, Workspace  # 요청 번호 표, 사업장 표


def lock_workspace(db: Session, workspace_id: int) -> None:
    """사업장 줄을 잠근다. 저장을 마치거나(commit) 그만두면 풀린다. 오늘 화면도 이 잠금을 쓴다."""
    # FOR NO KEY UPDATE: 바꾸는 요청끼리만 기다리게 하고, 사업장을 가리키는 저장은 막지 않는다
    db.execute(
        select(Workspace.id).where(Workspace.id == workspace_id).with_for_update(key_share=True)
    )
    db.expire_all()  # 잠그기 전에 읽어 둔 값은 낡았을 수 있어 다시 읽게 한다


def get_run_once(
    request: Request,  # 지금 요청
    db: DB,  # DB 작업 단위
    me: Me,  # 로그인하지 않았으면 여기서 막힌다
    # 화면이 버튼을 누를 때 만드는 번호. 없으면 422로 거절한다
    key: Annotated[str, Header(alias="Idempotency-Key", min_length=8, max_length=100)],
) -> Callable[[object, Callable[[], dict]], dict]:
    """바꾸는 주소가 `once: RunOnce`로 받아 `once(body, work)`로 부르는 함수를 만든다."""

    def run(body: object, work: Callable[[], dict]) -> dict:
        """work를 한 번만 하고 저장까지 한다. body는 받은 요청 내용(없으면 None)이다."""
        lock_workspace(db, me.workspace_id)  # 앞선 요청이 끝날 때까지 기다린다
        content = json.dumps(jsonable_encoder(body), sort_keys=True)  # 칸 순서가 달라도 같게 만든다
        asked = {  # 이번 요청이 무엇인지
            "user_id": me.user_id,
            "method": request.method,
            "path": request.url.path,
            "body_hash": hashlib.sha256(content.encode()).hexdigest(),
        }
        saved = db.get(RequestKey, (me.workspace_id, key))  # 이미 처리한 번호인지 본다
        if saved:
            if any(getattr(saved, name) != value for name, value in asked.items()):
                raise AppError(
                    422,
                    "IDEMPOTENCY_KEY_REUSED",
                    "앞에서 보낸 요청과 내용이 달라요. 화면을 새로 열고 다시 해 주세요",
                )
            return saved.response  # 일은 다시 하지 않고 처음 답을 돌려준다

        response = jsonable_encoder(work())  # 여기서 오류가 나면 아무것도 저장되지 않는다
        # shortcut: 요청 번호를 지우지 않는다. 표가 커지면 매일 도는 일(#12)에서 오래된 것을 지운다
        db.add(RequestKey(workspace_id=me.workspace_id, key=key, response=response, **asked))
        db.commit()  # 일과 답을 함께 확정하고 잠금을 푼다
        return response

    return run


RunOnce = Annotated[Callable[[object, Callable[[], dict]], dict], Depends(get_run_once)]
