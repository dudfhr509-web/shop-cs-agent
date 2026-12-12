"""A-01 도구 호출 루프 (아키텍처 5-1, 1차-범위 5-1).

run 보고: running → (컨텍스트 → MCP 자식 프로세스 → LLM/도구 라운드) → succeeded | failed | skipped.
- LLM 응답 1번 = 1라운드. 문의당 최대 AGENT_MAX_LLM_CALLS(기본 6).
- 한 응답의 도구 여러 개는 위에서부터 순서대로 실행한다. 하나가 ok:false면 같은 응답의 남은 도구는
  실행하지 않고 SKIPPED 결과를 돌려준다(LLM이 실패를 보고 다시 판단하게).
- 상한에 닿았는데 set_inquiry_status가 한 번도 성공하지 않았으면 LLM 없이 needs_human으로 바꾸고 run failed(E-05).
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Any, Callable

from .backend import BackendClient, BackendError
from .config import Settings
from .fake_llm import FakeLLM
from .mcp_session import McpServerSpec, McpSession
from .prompts import system_prompt, user_message, wrap_tool_result
from .turns import ChatModel, LLMError

log = logging.getLogger("cs_agent.loop")


@dataclass
class ExecutedCall:
    round: int
    name: str
    arguments: dict[str, Any]
    result: dict[str, Any]
    executed: bool = True


@dataclass
class RunOutcome:
    run_id: int
    status: str  # succeeded | failed | skipped
    llm_calls: int = 0
    fake_mode: bool = True
    models_used: list[str] = field(default_factory=list)
    final_message: str | None = None
    error_code: str | None = None
    error_message: str | None = None
    tool_calls: list[ExecutedCall] = field(default_factory=list)
    scenario: str | None = None

    def report(self) -> dict[str, Any]:
        body: dict[str, Any] = {"status": self.status}
        if self.status == "skipped":
            body["error_code"] = self.error_code
            return body
        body.update(llm_calls=self.llm_calls, fake_mode=self.fake_mode, models_used=self.models_used)
        if self.status == "succeeded":
            body["final_message"] = self.final_message
        else:
            body["error_code"] = self.error_code
            body["error_message"] = self.error_message
        return body


ModelFactory = Callable[[dict[str, Any], int], ChatModel]


def default_model_factory(settings: Settings, backend: BackendClient) -> ModelFactory:
    def make(ctx: dict[str, Any], run_id: int) -> ChatModel:
        if settings.fake:
            return FakeLLM(ctx)
        from .llm import OpenRouterLLM  # 가짜 모드에서는 import도 안 한다
        return OpenRouterLLM(settings.models, settings.openrouter_key, backend, run_id,
                             min_interval_sec=settings.min_interval_sec,
                             custom_daily_limit=settings.custom_daily_limit)
    return make


async def run_inquiry(
    run_id: int,
    inquiry_id: int,
    *,
    settings: Settings,
    backend: BackendClient,
    mcp_spec: McpServerSpec,
    model_factory: ModelFactory | None = None,
) -> RunOutcome:
    """run 1개를 끝까지 처리하고 backend에 결과를 보고한다. 예외를 밖으로 던지지 않는다."""
    outcome = RunOutcome(run_id=run_id, status="failed", fake_mode=settings.fake)
    model_factory = model_factory or default_model_factory(settings, backend)
    try:
        await backend.patch_run(run_id, {"status": "running"})
    except BackendError as e:
        log.error("run %s running 보고 실패: %s", run_id, e.code)
        outcome.error_code, outcome.error_message = e.code, e.message
        return outcome  # backend가 없으면 더 할 수 없다

    try:
        await _run(outcome, inquiry_id, settings, backend, mcp_spec, model_factory)
    except LLMError as e:
        outcome.status, outcome.error_code, outcome.error_message = "failed", e.code, e.message
    except BackendError as e:
        outcome.status, outcome.error_code, outcome.error_message = "failed", e.code, e.message
    except Exception as e:  # MCP 프로세스 시작 실패 등
        log.exception("run %s 실패", run_id)
        outcome.status, outcome.error_code = "failed", "AGENT_ERROR"
        outcome.error_message = f"{type(e).__name__}: {e}"[:500]

    try:
        await backend.patch_run(run_id, outcome.report())
    except BackendError as e:
        log.error("run %s 결과 보고 실패: %s", run_id, e.code)
    return outcome


async def _run(outcome: RunOutcome, inquiry_id: int, settings: Settings, backend: BackendClient,
               mcp_spec: McpServerSpec, model_factory: ModelFactory) -> None:
    ctx = await backend.get_context(inquiry_id)
    if ctx.get("agent_paused") and not settings.fake:
        outcome.status, outcome.error_code = "skipped", "LLM_LIMIT"
        return

    model = model_factory(ctx, outcome.run_id)
    if isinstance(model, FakeLLM):
        outcome.scenario = model.scenario
        outcome.models_used = ["fake"]

    messages: list[dict[str, Any]] = [
        {"role": "system", "content": system_prompt(settings.max_llm_calls)},
        {"role": "user", "content": user_message(ctx)},
    ]
    status_set = False
    last_content: str | None = None

    async with McpSession(mcp_spec, inquiry_id, outcome.run_id) as mcp:
        tools = mcp.openai_tools
        for round_no in range(1, settings.max_llm_calls + 1):
            turn = await model.chat(messages, tools)
            outcome.llm_calls = round_no
            if not settings.fake and turn.model not in outcome.models_used:
                outcome.models_used.append(turn.model)
            messages.append(turn.to_message())
            last_content = turn.content or last_content

            if not turn.tool_calls:
                outcome.status = "succeeded"
                outcome.final_message = (turn.content or "").strip() or "처리를 마쳤습니다."
                if not status_set:
                    log.info("run %s: set_inquiry_status 없이 종료(backend가 needs_human 처리)", outcome.run_id)
                return

            stop_rest = False
            for tc in turn.tool_calls:
                if stop_rest:
                    result = {"ok": False, "code": "SKIPPED", "message": "같은 응답의 앞 도구가 실패해 실행하지 않음"}
                    executed = False
                else:
                    t0 = time.perf_counter()
                    result = await mcp.call(tc.name, tc.arguments)
                    log.info("run %s R%d %s ok=%s (%.0fms)", outcome.run_id, round_no, tc.name,
                             result.get("ok"), (time.perf_counter() - t0) * 1000)
                    executed = True
                    if not result.get("ok"):
                        stop_rest = True
                    elif tc.name == "set_inquiry_status":
                        status_set = True
                outcome.tool_calls.append(ExecutedCall(round_no, tc.name, tc.arguments, result, executed))
                messages.append({"role": "tool", "tool_call_id": tc.id, "content": wrap_tool_result(tc.name, result)})

        # 상한 도달(E-05)
        if status_set:
            outcome.status = "succeeded"
            outcome.final_message = (last_content or "").strip() or "최대 LLM 호출 수에 도달해 처리를 마쳤습니다."
            return
        args = {"status": "needs_human", "reason": "MAX_LLM_CALLS"}
        result = await mcp.call("set_inquiry_status", args)
        outcome.tool_calls.append(ExecutedCall(0, "set_inquiry_status", args, result))  # round 0 = 루프가 직접 호출
        outcome.status = "failed"
        outcome.error_code = "MAX_LLM_CALLS"
        outcome.error_message = f"문의당 최대 LLM 호출 {settings.max_llm_calls}회에 도달"
