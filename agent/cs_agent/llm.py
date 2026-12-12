"""OpenRouter 클라이언트 (LLM_FAKE=0일 때만, 아키텍처 10장).

- `:free` 모델과 `openrouter/free`만(D-021, config에서 시작 시 검사, 여기서도 한 번 더 막는다).
  예외: `custom:이름`(사용자 지정 개인 OpenAI 호환 엔드포인트, D-069). 주소·키·모델 이름은 `.env`에서 읽고
  로그·오류 메시지에 절대 내지 않는다. 예약은 `custom:이름`으로, 결과 보고에는 실제 모델 이름을 보낸다.
- 호출 전 backend `POST /api/internal/llm-calls`로 예약 → allowed=false면 호출하지 않는다.
  예약 API가 없거나 실패해도 호출하지 않는다(무료 한도 보호가 먼저).
- 실패·429 → `LLM_MODELS` 다음 모델로 **1회만** 넘긴다. 또 실패하면 LLMError로 멈춘다(재시도 반복 금지).
  두 번 모두 429면 `POST /api/internal/agent-pause`(E-02).
- openai SDK 자체 재시도는 끈다(max_retries=0). 켜 두면 429에 SDK가 몰래 2번 더 부른다.
- 실제 호출 사이 최소 간격 LLM_MIN_INTERVAL_SEC (프로세스 전체 공용).
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

import openai

from .backend import BackendClient, BackendError
from .config import OPENROUTER_BASE_URL, ConfigError, check_free_models, is_custom_model, load_custom_endpoint
from .turns import LLMError, LLMTurn, ToolCall

log = logging.getLogger("cs_agent.llm")

_interval_lock = asyncio.Lock()
_last_call_at = 0.0


async def _wait_interval(min_interval: float) -> None:
    global _last_call_at
    async with _interval_lock:
        wait = _last_call_at + min_interval - time.monotonic()
        if wait > 0:
            await asyncio.sleep(wait)
        _last_call_at = time.monotonic()


def _parse_turn(resp: Any, model: str) -> LLMTurn:
    if not resp.choices:
        raise LLMError("LLM_ERROR", "빈 응답")
    msg = resp.choices[0].message
    calls: list[ToolCall] = []
    for tc in msg.tool_calls or []:
        try:
            args = json.loads(tc.function.arguments or "{}")
            if not isinstance(args, dict):
                raise ValueError
        except (json.JSONDecodeError, ValueError):
            # 인자 JSON이 깨졌으면 도구가 VALIDATION으로 돌려주게 원문을 넘긴다
            args = {"__invalid_json__": (tc.function.arguments or "")[:500]}
        calls.append(ToolCall(id=tc.id, name=tc.function.name, arguments=args))
    return LLMTurn(content=msg.content, tool_calls=calls, model=model)


_KST = timezone(timedelta(hours=9))
_custom_used: dict[str, int] = {}  # KST 날짜 → custom 호출 수(프로세스 안 안전망. 정식 한도는 backend 예약)


def _custom_count_today() -> int:
    return _custom_used.get(datetime.now(_KST).date().isoformat(), 0)


def _custom_count_add() -> None:
    day = datetime.now(_KST).date().isoformat()
    _custom_used.clear() if day not in _custom_used else None
    _custom_used[day] = _custom_used.get(day, 0) + 1


_SECRET_RE = re.compile(r"(?i)(sk-[A-Za-z0-9_\-]{8,}|bearer\s+\S+|https?://\S+)")


def mask_secrets(text: str) -> str:
    """로그·오류 문구용: 키·토큰·URL 모양을 가린다."""
    return _SECRET_RE.sub("***", text or "")


def _routed_model(resp: Any, requested: str) -> str:
    """OpenRouter 응답의 model(실제 라우팅된 모델). openrouter/free처럼 별칭을 보내면 여기서 실제 모델을 안다."""
    actual = getattr(resp, "model", None)
    return actual if isinstance(actual, str) and actual else requested


class OpenRouterLLM:
    """run 1개마다 만든다. 예비 모델로 넘어가면 그 run의 나머지 라운드도 그 모델을 쓴다."""

    def __init__(self, models: list[str], api_key: str, backend: BackendClient, run_id: int | None,
                 min_interval_sec: float = 3.0, http_client: Any = None, turn_id: int | None = None,
                 custom_daily_limit: int = 200, external: bool = False):
        # http_client: openai SDK가 쓰는 HTTP 클라이언트(openai 3.x는 httpx2.AsyncClient). 테스트에서 MockTransport를 넣는다.
        bad = check_free_models(models)
        if bad or not models:
            raise LLMError("LLM_CONFIG", "':free' 모델과 openrouter/free(또는 custom:이름)만 사용할 수 있습니다.")
        self.models = models[:2]  # 기본 1개 + 예비 1개(한 번만 넘긴다)
        if any(not is_custom_model(m) for m in self.models) and not api_key:
            raise LLMError("LLM_CONFIG", "OPENROUTER_KEY가 비어 있습니다.")
        self._idx = 0
        self.backend = backend
        self.run_id = run_id
        self.turn_id = turn_id  # A-04 턴이면 예약을 turn_id로, 429 두 번이면 비서만 멈춤
        self.min_interval_sec = min_interval_sec
        self.custom_daily_limit = custom_daily_limit
        self.external = external  # A-05(외부 응대): 예약을 run/turn 없이 external로
        self._http_client = http_client
        self._api_key = api_key
        self._clients: dict[str, tuple[Any, str]] = {}  # 모델 → (SDK 클라이언트, 실제로 보낼 모델 이름)
        self.calls_made = 0  # 실제로 OpenRouter에 보낸 요청 수
        self.models_used: list[str] = []
        self._fallback_used = False

    def _client_for(self, model: str) -> tuple[Any, str]:
        """모델 항목 → (클라이언트, 요청에 넣을 모델 이름). custom:은 .env의 주소·키·모델."""
        if model in self._clients:
            return self._clients[model]
        if is_custom_model(model):
            ep = load_custom_endpoint(model)
            client = openai.AsyncOpenAI(base_url=ep.base_url, api_key=ep.api_key or "EMPTY", max_retries=0,
                                        timeout=120.0, http_client=self._http_client)
            pair = (client, ep.model)
        else:
            client = openai.AsyncOpenAI(base_url=OPENROUTER_BASE_URL, api_key=self._api_key, max_retries=0,
                                        timeout=60.0, http_client=self._http_client)
            pair = (client, model)
        self._clients[model] = pair
        return pair

    async def _reserve(self, model: str) -> int | None:
        try:
            if self.external:
                r = await self.backend.reserve_llm_call(None, model, external=True)
            else:
                r = await self.backend.reserve_llm_call(self.run_id, model, turn_id=self.turn_id)
        except BackendError as e:
            raise LLMError("LLM_RESERVE_FAILED", f"LLM 호출 예약 실패({e.code})") from e
        if not r.get("allowed"):
            raise LLMError("LLM_LIMIT", f"오늘 LLM 호출 한도 도달({r.get('reason')})")
        return r.get("call_id")

    async def _finish(self, call_id: int | None, result: str, model: str | None = None) -> None:
        if call_id is None:
            return
        try:
            await self.backend.finish_llm_call(call_id, result, model=model)
        except BackendError:
            log.warning("llm-calls 결과 보고 실패(call_id=%s)", call_id)

    async def chat(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> LLMTurn:
        errors: list[str] = []
        while True:
            model = self.models[self._idx]
            custom = is_custom_model(model)
            if custom and _custom_count_today() >= self.custom_daily_limit:
                raise LLMError("LLM_LIMIT", "오늘 custom 모델 호출 한도(LLM_CUSTOM_DAILY_LIMIT)에 도달했습니다.")
            call_id = await self._reserve(model)
            await _wait_interval(self.min_interval_sec)
            self.calls_made += 1
            if custom:
                _custom_count_add()
            try:
                client, request_model = self._client_for(model)
                resp = await client.chat.completions.create(
                    model=request_model, messages=messages, tools=tools or openai.NOT_GIVEN,
                    tool_choice="auto" if tools else openai.NOT_GIVEN,
                )
                actual = _routed_model(resp, request_model if custom else model)
                turn = _parse_turn(resp, actual)
            except openai.RateLimitError:
                await self._finish(call_id, "rate_limited")
                errors.append("rate_limited")
            except openai.BadRequestError as e:
                await self._finish(call_id, "error")
                errors.append("error:tools_unsupported_or_bad_request" if tools else f"error:{type(e).__name__}")
                if tools:
                    # 서버가 tools/tool_choice를 못 받는 경우(예: vLLM에 자동 도구 선택 옵션이 없음)가 흔하다.
                    log.warning("모델 %s: 요청이 거절됨(HTTP %s) — 도구 호출(tools/tool_choice)을 지원하지 않는 모델·서버일 수 있음. %s",
                                model, getattr(e, "status_code", "?"), mask_secrets(str(getattr(e, "message", ""))[:160]))
            except (openai.APIError, LLMError, ConfigError) as e:
                await self._finish(call_id, "error")
                errors.append(f"error:{type(e).__name__}")
            else:
                await self._finish(call_id, "ok", model=actual if actual != model else None)
                if actual not in self.models_used:
                    self.models_used.append(actual)
                return turn

            # 실패: 예비 모델로 한 번만 넘긴다
            if not self._fallback_used and self._idx + 1 < len(self.models):
                self._fallback_used = True
                self._idx += 1
                log.warning("LLM 실패(%s) → 예비 모델로 1회 넘김", errors[-1])
                continue
            break

        if errors and all(e == "rate_limited" for e in errors[-2:]) and len(errors) >= 2:
            try:
                await self.backend.pause_agent("rate_limited", "예비 모델까지 429",
                                               scope="assistant" if self.turn_id is not None else None)
            except BackendError:
                log.warning("agent-pause 보고 실패")
            raise LLMError("LLM_RATE_LIMITED", "예비 모델까지 429. 오늘 자동 처리를 멈춥니다.")
        if errors and errors[-1] == "rate_limited":
            raise LLMError("LLM_RATE_LIMITED", "429 한도 초과(예비 모델 없음 또는 이미 사용)")
        raise LLMError("LLM_ERROR", f"LLM 호출 실패: {', '.join(errors)}")
