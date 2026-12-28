"""오류 응답을 한 모양으로 맞춘다: {"error": {"code", "message", "details"}}.

기존 SCM AX의 app/errors.py에서 가져와 문장만 쉬운 말로 바꿨다.
"""

from fastapi import FastAPI, Request  # 앱, 요청
from fastapi.encoders import jsonable_encoder  # 날짜 같은 값을 JSON에 넣을 수 있게 바꾼다
from fastapi.exceptions import RequestValidationError  # 요청 모양이 틀렸을 때 나는 오류
from fastapi.responses import JSONResponse  # JSON 응답
from starlette.exceptions import HTTPException  # 없는 주소처럼 도구가 내는 오류


class AppError(Exception):
    """업무 오류. 어디서든 raise 하면 아래 처리기가 정해진 모양의 응답으로 바꾼다."""

    def __init__(self, status: int, code: str, message: str, details=None):
        super().__init__(code)  # 서버 기록에는 코드만 남는다
        self.status = status  # HTTP 상태 번호 (예: 404)
        self.code = code  # 화면이 구분할 때 쓰는 영문 코드 (예: NOT_FOUND)
        self.message = message  # 화면에 그대로 보여 줄 문장
        self.details = details  # 어느 칸이 문제인지 같은 추가 정보 (없으면 None)


def error_response(status: int, code: str, message: str, details=None) -> JSONResponse:
    """정해진 모양의 오류 응답을 만든다."""
    body = {"error": {"code": code, "message": message, "details": details}}  # 공통 모양
    return JSONResponse(body, status_code=status)


def register_error_handlers(app: FastAPI) -> None:
    """앱에 오류 처리기를 붙인다."""

    @app.exception_handler(AppError)  # 우리가 낸 업무 오류
    async def handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        # 추가 정보에 날짜가 들어 있어도 보낼 수 있게 글자로 바꾼다
        return error_response(exc.status, exc.code, exc.message, jsonable_encoder(exc.details))

    @app.exception_handler(HTTPException)  # 없는 주소, 깨진 본문 등
    async def handle_http_error(request: Request, exc: HTTPException) -> JSONResponse:
        code = "NOT_FOUND" if exc.status_code == 404 else "HTTP_ERROR"  # 404만 따로 구분한다
        return error_response(exc.status_code, code, "요청을 처리할 수 없어요", exc.detail)

    @app.exception_handler(RequestValidationError)  # 빠진 칸, 숫자 자리에 글자 등
    async def handle_validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        # 어느 칸이 왜 틀렸는지만 알린다. 보낸 값은 되돌려 보내지 않는다
        details = [
            {"field": ".".join(str(part) for part in err["loc"][1:]), "reason": err["msg"]}
            for err in exc.errors()
        ]
        return error_response(422, "VALIDATION_ERROR", "입력한 값을 확인해 주세요", details)
