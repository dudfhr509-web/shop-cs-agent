"""공통 에러 형식(api-spec 0-2): {"error": {"code", "message", "details"}}."""
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, details: dict | None = None):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.details = details or {}

    def body(self) -> dict:
        return {"error": {"code": self.code, "message": self.message, "details": self.details}}


def unauthorized(msg="인증이 필요합니다."):
    return ApiError(401, "UNAUTHORIZED", msg)


def forbidden(msg="권한이 없습니다.", details=None):
    return ApiError(403, "FORBIDDEN", msg, details)


def not_found(msg="대상을 찾을 수 없습니다.", details=None):
    return ApiError(404, "NOT_FOUND", msg, details)


def precondition(msg, details=None):
    return ApiError(409, "PRECONDITION", msg, details)


def validation(msg, fields: dict | None = None, details: dict | None = None):
    d = dict(details or {})
    if fields:
        d["fields"] = fields
    return ApiError(422, "VALIDATION", msg, d)


def fields_from_pydantic(errors) -> dict:
    out = {}
    for e in errors:
        loc = [str(x) for x in e.get("loc", ()) if x not in ("body", "query", "path", "header")]
        out[".".join(loc) or "_"] = e.get("msg", "")
    return out


_STATUS_CODE = {401: "UNAUTHORIZED", 403: "FORBIDDEN", 404: "NOT_FOUND", 405: "NOT_FOUND", 409: "CONFLICT", 422: "VALIDATION"}


def install(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def _api(_: Request, exc: ApiError):
        return JSONResponse(exc.body(), status_code=exc.status)

    @app.exception_handler(RequestValidationError)
    async def _val(_: Request, exc: RequestValidationError):
        return JSONResponse(
            validation("입력 형식이 올바르지 않습니다.", fields_from_pydantic(exc.errors())).body(), status_code=422
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http(_: Request, exc: StarletteHTTPException):
        code = _STATUS_CODE.get(exc.status_code, "INTERNAL")
        msg = "대상을 찾을 수 없습니다." if exc.status_code in (404, 405) else str(exc.detail)
        return JSONResponse({"error": {"code": code, "message": msg, "details": {}}}, status_code=exc.status_code)

    @app.exception_handler(Exception)
    async def _any(_: Request, exc: Exception):
        return JSONResponse({"error": {"code": "INTERNAL", "message": "서버 오류", "details": {"type": type(exc).__name__}}}, status_code=500)
