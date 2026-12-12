"""agent 서비스 :8200 (api-spec 7장). `POST /runs`(A-01), `POST /assistant-turns`(A-04), `GET /health`.
모델 비교(D-076): `POST /compare`.
A2A 입구(D-070): `GET /.well-known/agent-card.json`, `POST /a2a/agora`(A-05 읽기 전용).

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

from .a2a import A2AService, agent_card
from .assistant_loop import run_assistant_turn
from .backend import BackendClient
from .compare import DEFAULT_BUDGET, MAX_BUDGET, MAX_MESSAGE, TIMEOUT_SEC, compare, targets
from .config import Settings
from .loop import run_inquiry
from .mcp_session import McpServerSpec
from .worker import Job, RunJob, RunQueue, TurnJob

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


class RunRequest(BaseModel):
    run_id: int
    inquiry_id: int
    trigger: str = "auto"


class TurnRequest(BaseModel):
    turn_id: int


def _error(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"error": {"code": code, "message": message}})


def create_app(settings: Settings | None = None, mcp_spec: McpServerSpec | None = None,
               backend: BackendClient | None = None, model_factory: Any = None,
               assistant_model_factory: Any = None, a05_model_factory: Any = None,
               a2a_config: Any = None, a2a_clock: Any = None, compare_timeout: float = TIMEOUT_SEC) -> FastAPI:
    settings = settings or Settings.from_env()
    settings.validate()  # 비밀값 비었거나 :free 아닌 모델(실제 모드)이면 시작 실패
    mcp_spec = mcp_spec or McpServerSpec()
    backend = backend or BackendClient(settings.backend_url, settings.service_token)

    async def handle(job: Job):
        if isinstance(job, TurnJob):
            return await run_assistant_turn(job.turn_id, settings=settings, backend=backend, mcp_spec=mcp_spec,
                                            model_factory=assistant_model_factory)
        return await run_inquiry(job.run_id, job.inquiry_id, settings=settings, backend=backend,
                                 mcp_spec=mcp_spec, model_factory=model_factory)

    queue = RunQueue(handle)
    a2a_kwargs: dict[str, Any] = {"model_factory": a05_model_factory, "config": a2a_config}
    if a2a_clock is not None:
        a2a_kwargs["clock"] = a2a_clock
    a2a = A2AService(settings, backend, **a2a_kwargs)  # A-05 외부 응대(D-070). 읽기 전용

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
    app.state.a2a = a2a

    def _authorized(token: str | None) -> bool:
        return bool(token) and hmac.compare_digest(token, settings.service_token)

    def _submit(job: Job) -> JSONResponse:
        accepted, pos = queue.submit(job)
        if not accepted:
            return JSONResponse(status_code=200, content={"accepted": False, "reason": "duplicate"})
        return JSONResponse(status_code=202, content={"accepted": True, "queue_position": pos})

    @app.post("/runs")
    async def post_runs(req: Request, x_service_token: str | None = Header(default=None)):
        if not _authorized(x_service_token):
            return _error(401, "UNAUTHORIZED", "서비스 토큰이 없거나 틀렸습니다.")
        try:
            body = RunRequest.model_validate(await req.json())
        except Exception:
            return _error(422, "VALIDATION", "run_id, inquiry_id(정수)가 필요합니다.")
        return _submit(RunJob(body.run_id, body.inquiry_id, body.trigger))

    @app.post("/assistant-turns")
    async def post_assistant_turns(req: Request, x_service_token: str | None = Header(default=None)):
        if not _authorized(x_service_token):
            return _error(401, "UNAUTHORIZED", "서비스 토큰이 없거나 틀렸습니다.")
        try:
            body = TurnRequest.model_validate(await req.json())
        except Exception:
            return _error(422, "VALIDATION", "turn_id(정수)가 필요합니다.")
        return _submit(TurnJob(body.turn_id))

    @app.post("/compare")
    async def post_compare(req: Request, x_service_token: str | None = Header(default=None)):
        """개발용 모델 비교(D-076): custom: 모델 2개에 같은 메시지를 동시에. 도구·이전 대화 없음."""
        if not _authorized(x_service_token):
            return _error(401, "UNAUTHORIZED", "서비스 토큰이 없거나 틀렸습니다.")
        try:
            body = await req.json()
            msg = body["message"]
            budget = body.get("thinking_budget", DEFAULT_BUDGET)
            if (not isinstance(msg, str) or not 1 <= len(msg.strip()) <= MAX_MESSAGE or isinstance(budget, bool)
                    or not isinstance(budget, int) or not 0 <= budget <= MAX_BUDGET):
                raise ValueError
        except Exception:
            return _error(422, "VALIDATION", f"message(1~{MAX_MESSAGE}자)와 thinking_budget(0~{MAX_BUDGET} 정수)가 필요합니다.")
        if not settings.fake and not targets(settings):
            return _error(409, "NO_CUSTOM_MODEL", "LLM_MODELS에 custom: 모델이 없습니다.")
        return JSONResponse(content=await compare(settings, backend, msg.strip(), budget, timeout=compare_timeout))

    @app.get("/.well-known/agent-card.json")
    async def get_agent_card(req: Request):
        return agent_card(str(req.base_url), a2a.cfg.public_url)

    @app.post("/a2a/agora")
    async def post_a2a(req: Request, x_service_token: str | None = Header(default=None)):
        """JSON-RPC message/send. 로컬 리스너(a2a_listener)가 서비스 토큰과 함께 넘긴다."""
        if not _authorized(x_service_token):
            return _error(401, "UNAUTHORIZED", "서비스 토큰이 없거나 틀렸습니다.")
        try:
            payload = await req.json()
        except Exception:
            return JSONResponse(content={"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "JSON을 읽지 못했습니다."}})
        return JSONResponse(content=await a2a.handle_rpc(payload))

    @app.get("/health")
    async def health():
        return {
            "ok": True,
            "fake_mode": settings.fake,
            "models": settings.models,
            "queue_length": queue.queue_length,
            "current_run_id": queue.current_run_id,
            "current_turn_id": queue.current_turn_id,
        }

    return app


def __getattr__(name: str):
    # `uvicorn cs_agent.server:app` 때만 앱을 만든다(import만으로 설정 검사가 돌지 않게).
    if name == "app":
        global app
        app = create_app()
        return app
    raise AttributeError(name)
