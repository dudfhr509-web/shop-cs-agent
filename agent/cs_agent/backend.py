"""backend 내부 API(/api/internal/*) 호출. 헤더 X-Service-Token (api-spec 5장)."""
from __future__ import annotations

from typing import Any

import httpx


class BackendError(RuntimeError):
    def __init__(self, code: str, message: str, status: int | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status


class BackendClient:
    def __init__(self, base_url: str, service_token: str, timeout: float = 15.0,
                 transport: httpx.AsyncBaseTransport | None = None):
        self._client = httpx.AsyncClient(
            base_url=base_url,
            headers={"X-Service-Token": service_token},
            timeout=timeout,
            transport=transport,
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    async def _req(self, method: str, path: str, json: Any = None) -> Any:
        try:
            r = await self._client.request(method, path, json=json)
        except httpx.HTTPError as e:
            raise BackendError("BACKEND_UNAVAILABLE", f"backend 연결 실패: {type(e).__name__}") from e
        if r.status_code >= 400:
            code, msg = "INTERNAL", f"HTTP {r.status_code}"
            try:
                err = r.json().get("error") or {}
                code, msg = err.get("code", code), err.get("message", msg)
            except Exception:
                pass
            raise BackendError(code, msg, r.status_code)
        return r.json() if r.content else None

    # --- 1차 ---
    async def get_context(self, inquiry_id: int) -> dict[str, Any]:
        return await self._req("GET", f"/api/internal/inquiries/{inquiry_id}/context")

    async def patch_run(self, run_id: int, body: dict[str, Any]) -> dict[str, Any]:
        return await self._req("PATCH", f"/api/internal/agent-runs/{run_id}", json=body)

    # --- A-04 셀러 비서 (api-spec 5-2) ---
    async def get_assistant_context(self, turn_id: int) -> dict[str, Any]:
        return await self._req("GET", f"/api/internal/assistant-turns/{turn_id}/context")

    async def patch_assistant_turn(self, turn_id: int, body: dict[str, Any]) -> dict[str, Any]:
        return await self._req("PATCH", f"/api/internal/assistant-turns/{turn_id}", json=body)

    # --- 실제 LLM 경로(2차, LLM_FAKE=0일 때만) ---
    async def reserve_llm_call(self, run_id: int | None, model: str, turn_id: int | None = None,
                               external: bool = False) -> dict[str, Any]:
        """A-01은 {run_id, model}, A-04는 {turn_id, model}, A-05(외부 응대)는 {external: true, model}."""
        if external:
            body: dict[str, Any] = {"external": True, "model": model}
        else:
            body = {"turn_id": turn_id, "model": model} if turn_id is not None else {"run_id": run_id, "model": model}
        return await self._req("POST", "/api/internal/llm-calls", json=body)

    async def finish_llm_call(self, call_id: int, result: str, model: str | None = None) -> None:
        body: dict[str, Any] = {"result": result}
        if model:
            body["model"] = model  # 실제 라우팅된 모델(요청이 openrouter/free 별칭일 때). backend가 받아 저장
        await self._req("PATCH", f"/api/internal/llm-calls/{call_id}", json=body)

    async def pause_agent(self, reason: str, detail: str, scope: str | None = None) -> None:
        body: dict[str, Any] = {"reason": reason, "detail": detail}
        if scope:
            body["scope"] = scope  # A-04는 "assistant"(비서만 멈춤)
        await self._req("POST", "/api/internal/agent-pause", json=body)
