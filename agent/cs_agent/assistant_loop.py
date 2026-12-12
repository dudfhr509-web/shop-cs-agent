"""A-04 셀러 비서 턴 1개 처리 (api-spec 7장 `POST /assistant-turns`, 5-2, 1차-범위 5-4).

PATCH {running} → GET context → cs_mcp(assistant 프로필) → LLM/가짜 라운드 최대 max_llm_calls(기본 3)
→ PATCH {succeeded|failed}. 단계 이벤트는 agent가 내지 않는다(backend가 도구 호출에서 냄, D-036).

- 한 응답의 도구가 ok:false면 같은 응답의 남은 도구는 SKIPPED(A-01과 같음, D-025).
- 상한에 닿았는데 최종 답변이 없으면 {succeeded, answer: null, error_code: MAX_LLM_CALLS} → backend가 규칙 요약.
- 실패 코드: LLM_LIMIT / LLM_RATE_LIMITED / LLM_ERROR / INTERNAL.
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Any, Callable

from .backend import BackendClient, BackendError
from .config import Settings
from .fake_assistant import FakeAssistant
from .loop import ExecutedCall
from .mcp_session import McpServerSpec, McpSession
from .prompts import assistant_system_prompt, assistant_user_message, split_actions, wrap_tool_result
from .turns import ChatModel, LLMError

log = logging.getLogger("cs_agent.assistant")

# LLMError 코드 → 턴 error_code (api-spec 4-2 턴 오류 코드)
_LLM_CODE = {"LLM_LIMIT": "LLM_LIMIT", "LLM_RESERVE_FAILED": "LLM_LIMIT", "LLM_RATE_LIMITED": "LLM_RATE_LIMITED",
             "LLM_ERROR": "LLM_ERROR", "LLM_CONFIG": "INTERNAL"}


@dataclass
class AssistantOutcome:
    turn_id: int
    status: str = "failed"  # succeeded | failed
    llm_calls: int = 0
    fake_mode: bool = True
    models_used: list[str] = field(default_factory=list)
    answer: str | None = None
    actions: list[dict[str, Any]] = field(default_factory=list)
    error_code: str | None = None
    error_message: str | None = None
    tool_calls: list[ExecutedCall] = field(default_factory=list)
    pattern: str | None = None

    def report(self) -> dict[str, Any]:
        body: dict[str, Any] = {"status": self.status, "llm_calls": self.llm_calls, "fake_mode": self.fake_mode,
                                "models_used": self.models_used}
        if self.status == "succeeded":
            body["answer"] = self.answer
            if self.answer is None:
                body["error_code"] = self.error_code  # MAX_LLM_CALLS
            else:
                body["actions"] = self.actions
        else:
            body["error_code"] = self.error_code
            body["error_message"] = self.error_message
        return body


AssistantModelFactory = Callable[[dict[str, Any], int], ChatModel]


def default_assistant_factory(settings: Settings, backend: BackendClient) -> AssistantModelFactory:
    def make(ctx: dict[str, Any], turn_id: int) -> ChatModel:
        if settings.fake:
            return FakeAssistant(ctx)
        from .llm import OpenRouterLLM  # 가짜 모드에서는 import도 안 한다
        return OpenRouterLLM(settings.models, settings.openrouter_key, backend, run_id=None, turn_id=turn_id,
                             min_interval_sec=settings.min_interval_sec,
                             custom_daily_limit=settings.custom_daily_limit)
    return make


async def run_assistant_turn(
    turn_id: int,
    *,
    settings: Settings,
    backend: BackendClient,
    mcp_spec: McpServerSpec,
    model_factory: AssistantModelFactory | None = None,
) -> AssistantOutcome:
    """턴 1개를 끝까지 처리하고 backend에 결과를 보고한다. 예외를 밖으로 던지지 않는다."""
    out = AssistantOutcome(turn_id=turn_id, fake_mode=settings.fake)
    model_factory = model_factory or default_assistant_factory(settings, backend)
    try:
        await backend.patch_assistant_turn(turn_id, {"status": "running"})
    except BackendError as e:
        log.error("turn %s running 보고 실패: %s", turn_id, e.code)
        out.error_code, out.error_message = "INTERNAL", e.message
        return out

    try:
        await _run(out, settings, backend, mcp_spec, model_factory)
    except LLMError as e:
        out.status, out.error_code, out.error_message = "failed", _LLM_CODE.get(e.code, "LLM_ERROR"), e.message
    except BackendError as e:
        out.status, out.error_code, out.error_message = "failed", "INTERNAL", f"{e.code}: {e.message}"
    except Exception as e:  # MCP 프로세스 시작 실패 등
        log.exception("turn %s 실패", turn_id)
        out.status, out.error_code = "failed", "INTERNAL"
        out.error_message = f"{type(e).__name__}: {e}"[:500]

    try:
        await backend.patch_assistant_turn(turn_id, out.report())
    except BackendError as e:
        log.error("turn %s 결과 보고 실패: %s", turn_id, e.code)
    return out


async def _run(out: AssistantOutcome, settings: Settings, backend: BackendClient, mcp_spec: McpServerSpec,
               model_factory: AssistantModelFactory) -> None:
    ctx = await backend.get_assistant_context(out.turn_id)
    max_calls = ctx.get("max_llm_calls") if isinstance(ctx.get("max_llm_calls"), int) else None
    max_calls = max(1, max_calls or settings.assistant_max_llm_calls)

    model = model_factory(ctx, out.turn_id)
    if isinstance(model, FakeAssistant):
        out.pattern = model.pattern
        out.models_used = ["fake"]

    messages: list[dict[str, Any]] = [
        {"role": "system", "content": assistant_system_prompt(max_calls)},
        {"role": "user", "content": assistant_user_message(ctx)},
    ]

    async with McpSession(mcp_spec, assistant_turn_id=out.turn_id) as mcp:
        tools = mcp.openai_tools
        for round_no in range(1, max_calls + 1):
            turn = await model.chat(messages, tools)
            out.llm_calls = round_no
            if not settings.fake and turn.model not in out.models_used:
                out.models_used.append(turn.model)
            messages.append(turn.to_message())

            if not turn.tool_calls:
                text, parsed = split_actions(turn.content)
                out.status = "succeeded"
                out.answer = text or None
                out.actions = turn.actions or parsed
                if out.answer is None:
                    out.error_code = "MAX_LLM_CALLS" if round_no >= max_calls else None
                    out.answer = None if out.error_code else "답변을 만들지 못했습니다. 질문을 좁혀 주세요."
                return

            stop_rest = False
            for tc in turn.tool_calls:
                if stop_rest:
                    result = {"ok": False, "code": "SKIPPED", "message": "같은 응답의 앞 도구가 실패해 실행하지 않음"}
                    executed = False
                else:
                    t0 = time.perf_counter()
                    result = await mcp.call(tc.name, tc.arguments)
                    log.info("turn %s R%d %s ok=%s (%.0fms)", out.turn_id, round_no, tc.name,
                             result.get("ok"), (time.perf_counter() - t0) * 1000)
                    executed = True
                    stop_rest = not result.get("ok")
                out.tool_calls.append(ExecutedCall(round_no, tc.name, tc.arguments, result, executed))
                messages.append({"role": "tool", "tool_call_id": tc.id, "content": wrap_tool_result(tc.name, result)})

        # 상한 도달: 답변 없이 끝 → backend가 규칙 요약(5-2)
        out.status = "succeeded"
        out.answer = None
        out.error_code = "MAX_LLM_CALLS"
