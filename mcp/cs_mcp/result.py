"""도구 반환 형식 (mcp-도구-목록 0-2). 설명·지시문을 덧붙이지 않고 데이터만."""

from __future__ import annotations

from typing import Any


class ToolError(Exception):
    """구조화된 도구 에러. {ok:false, code, message, details}로 바뀐다."""

    def __init__(self, code: str, message: str, details: dict[str, Any] | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details


def ok(data: Any) -> dict[str, Any]:
    return {"ok": True, "data": data}


def err(code: str, message: str, details: dict[str, Any] | None = None) -> dict[str, Any]:
    out: dict[str, Any] = {"ok": False, "code": code, "message": message}
    if details:
        out["details"] = details
    return out
