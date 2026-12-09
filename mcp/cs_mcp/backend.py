"""실제 모드: POST {BACKEND_URL}/api/agent-tools/{tool_name} 호출 + 에러 변환 (api-spec 6장).

DB에 직접 접근하지 않는다. 입력 검증·범위 검사·기록은 backend 몫.
"""

from __future__ import annotations

from typing import Any

import httpx

from .config import Settings
from .result import err, ok

_STATUS_CODE = {
    401: "UNAUTHORIZED",
    403: "FORBIDDEN",
    404: "NOT_FOUND",
    409: "PRECONDITION",
    422: "VALIDATION",
}


def _headers(s: Settings) -> dict[str, str]:
    """범위 헤더는 프로필마다 하나만(api-spec 6장): A-01 X-Inquiry-Id(+X-Run-Id), A-04 X-Assistant-Turn-Id."""
    if s.profile == "assistant":
        return {"X-Service-Token": s.service_token, "X-Assistant-Turn-Id": s.assistant_turn_id}
    h = {"X-Service-Token": s.service_token, "X-Inquiry-Id": s.inquiry_id}
    if s.run_id:
        h["X-Run-Id"] = s.run_id
    return h


async def call_backend(s: Settings, client: httpx.AsyncClient, tool_name: str, args: dict[str, Any]) -> dict[str, Any]:
    if s.scope_error():
        return err("INTERNAL", s.scope_error() or "")
    url = f"{s.backend_url}/api/agent-tools/{tool_name}"
    try:
        resp = await client.post(url, json=args, headers=_headers(s), timeout=s.timeout_sec)
    except (httpx.ConnectError, httpx.ConnectTimeout) as e:
        return err("BACKEND_UNAVAILABLE", f"backend 연결 실패: {type(e).__name__}")
    except httpx.TimeoutException as e:
        return err("BACKEND_UNAVAILABLE", f"backend 응답 시간 초과: {type(e).__name__}")
    except httpx.HTTPError as e:
        return err("BACKEND_UNAVAILABLE", f"backend 호출 실패: {type(e).__name__}")

    try:
        body = resp.json()
    except ValueError:
        body = None

    if 200 <= resp.status_code < 300:
        if body is None:
            return err("INTERNAL", "backend 응답이 JSON이 아닙니다.", {"http_status": resp.status_code})
        return ok(body)

    # 0-2 에러 형식: {"error": {"code", "message", "details"}}
    if isinstance(body, dict) and isinstance(body.get("error"), dict):
        e = body["error"]
        return err(
            str(e.get("code") or _STATUS_CODE.get(resp.status_code, "INTERNAL")),
            str(e.get("message") or ""),
            e.get("details") if isinstance(e.get("details"), dict) else None,
        )
    return err(
        _STATUS_CODE.get(resp.status_code, "INTERNAL"),
        f"backend HTTP {resp.status_code}",
        {"http_status": resp.status_code},
    )
