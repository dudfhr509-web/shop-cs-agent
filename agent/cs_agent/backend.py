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

    # --- 실제 LLM 경로(2차, LLM_FAKE=0일 때만) ---
    async def reserve_llm_call(self, run_id: int, model: str) -> dict[str, Any]:
        return await self._req("POST", "/api/internal/llm-calls", json={"run_id": run_id, "model": model})

    async def finish_llm_call(self, call_id: int, result: str) -> None:
        await self._req("PATCH", f"/api/internal/llm-calls/{call_id}", json={"result": result})

    async def pause_agent(self, reason: str, detail: str) -> None:
        await self._req("POST", "/api/internal/agent-pause", json={"reason": reason, "detail": detail})
