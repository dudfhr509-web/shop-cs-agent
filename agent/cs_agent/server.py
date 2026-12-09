"""agent 서비스 :8200 (api-spec 7장). `POST /runs`, `GET /health`.

실행: cd agent; ..\\.venv\\Scripts\\python -m uvicorn cs_agent.server:app --port 8200
"""
from __future__ import annotations

import hmac
import logging
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Header, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from .backend import BackendClient
from .config import Settings
from .loop import run_inquiry
from .mcp_session import McpServerSpec
from .worker import RunJob, RunQueue

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


class RunRequest(BaseModel):
    run_id: int
    inquiry_id: int
    trigger: str = "auto"


def _error(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"error": {"code": code, "message": message}})


def create_app(settings: Settings | None = None, mcp_spec: McpServerSpec | None = None,
               backend: BackendClient | None = None, model_factory: Any = None) -> FastAPI:
    settings = settings or Settings.from_env()
    settings.validate()  # 비밀값 비었거나 :free 아닌 모델(실제 모드)이면 시작 실패
    mcp_spec = mcp_spec or McpServerSpec()
    backend = backend or BackendClient(settings.backend_url, settings.service_token)

    async def handle(job: RunJob):
        return await run_inquiry(job.run_id, job.inquiry_id, settings=settings, backend=backend,
                                 mcp_spec=mcp_spec, model_factory=model_factory)

    queue = RunQueue(handle)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        queue.start()
        logging.getLogger("cs_agent").info("agent 시작: fake_mode=%s, models=%d개", settings.fake, len(settings.models))
        yield
        await queue.stop()
        await backend.aclose()

    app = FastAPI(title="cs_agent", lifespan=lifespan)
    app.state.queue = queue
    app.state.settings = settings

    @app.post("/runs")
    async def post_runs(req: Request, x_service_token: str | None = Header(default=None)):
        if not x_service_token or not hmac.compare_digest(x_service_token, settings.service_token):
            return _error(401, "UNAUTHORIZED", "서비스 토큰이 없거나 틀렸습니다.")
        try:
            body = RunRequest.model_validate(await req.json())
        except Exception:
            return _error(422, "VALIDATION", "run_id, inquiry_id(정수)가 필요합니다.")
        accepted, pos = queue.submit(RunJob(body.run_id, body.inquiry_id, body.trigger))
        if not accepted:
            return JSONResponse(status_code=200, content={"accepted": False, "reason": "duplicate"})
        return JSONResponse(status_code=202, content={"accepted": True, "queue_position": pos})

    @app.get("/health")
    async def health():
        return {
            "ok": True,
            "fake_mode": settings.fake,
            "models": settings.models,
            "queue_length": queue.queue_length,
            "current_run_id": queue.current_run_id,
        }

    return app


def __getattr__(name: str):
    # `uvicorn cs_agent.server:app` 때만 앱을 만든다(import만으로 설정 검사가 돌지 않게).
    if name == "app":
        global app
        app = create_app()
        return app
    raise AttributeError(name)
