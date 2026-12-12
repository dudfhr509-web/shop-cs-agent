"""개발용 모델 비교 `POST /compare` (api-spec 7장, D-076).

`LLM_MODELS` 중 `custom:` 항목(최대 2개)에 같은 메시지를 **동시에** 보내 답·생각 과정·시간을 나란히 돌려준다.
도구·이전 대화·시스템 프롬프트 없는 순수 대화이고, 매번 새 대화다.

- 호출마다 backend에 예약한다(`external`, 모델 `custom:이름`) → `custom` 일일 상한을 지킨다. 결과는 PATCH로 보고.
- 한쪽이 실패해도 다른 쪽 결과는 정상 반환. 재시도하지 않는다(생각 파라미터를 뺀 재시도도 없음 — 에러로 알린다).
- 주소·키·모델 서버 이름은 응답·로그·오류 메시지에 내지 않는다(오류 문구는 고정 한글).
- 생각 길이 지정 방식은 서버 종류마다 달라 `.env`의 `LLM_CUSTOM_<이름>_THINKING_MODE`로 고른다:
  `chat_template`(기본) — `chat_template_kwargs.enable_thinking` + `thinking_budget`, `budget_field` — `thinking_budget`만,
  `none` — 생각 파라미터를 보내지 않는다. (실제 서버에서 확인 필요한 가정이다.)
"""
from __future__ import annotations

import asyncio
import logging
import os
import re
import time
from typing import Any

import openai

from .backend import BackendClient, BackendError
from .config import Settings, custom_env_prefix, is_custom_model, load_custom_endpoint

log = logging.getLogger("cs_agent.compare")

MAX_MODELS = 2
DEFAULT_BUDGET = 1024
MAX_BUDGET = 8192
MAX_MESSAGE = 4000
TIMEOUT_SEC = 120.0
THINKING_MODES = ("chat_template", "budget_field", "none")

ERROR_TEXT = {
    "timeout": "응답 시간 초과",
    "rate_limited": "요청이 몰려 잠시 거절되었습니다",
    "daily_limit": "오늘 호출 한도에 도달했습니다",
    "unavailable": "모델 서버에 연결하지 못했습니다",
    "bad_request": "서버가 요청을 받지 못했습니다(생각 길이 설정 방식을 확인하세요)",
}
_THINK_RE = re.compile(r"<think>(.*?)</think>", re.S | re.I)


def label_for(name: str) -> str:
    raw = (os.getenv(custom_env_prefix(name) + "LABEL") or "").strip()
    return raw or (name[:1].upper() + name[1:])


def thinking_mode_for(name: str) -> str:
    raw = (os.getenv(custom_env_prefix(name) + "THINKING_MODE") or "").strip().lower()
    return raw if raw in THINKING_MODES else "chat_template"


def thinking_params(mode: str, budget: int) -> dict[str, Any]:
    """서버에 보낼 extra_body. none이면 아무것도 보내지 않는다."""
    if mode == "none":
        return {}
    if mode == "budget_field":
        return {"thinking_budget": budget}
    if budget > 0:
        return {"chat_template_kwargs": {"enable_thinking": True}, "thinking_budget": budget}
    return {"chat_template_kwargs": {"enable_thinking": False}}


def split_thinking(content: str | None, reasoning: str | None) -> tuple[str, str | None]:
    """(answer, thinking). reasoning_content가 있으면 그것을, 없으면 본문 <think>…</think>를 분리한다."""
    text = content or ""
    think = (reasoning or "").strip() or None
    m = _THINK_RE.search(text)
    if m:
        if think is None:
            think = m.group(1).strip() or None
        text = _THINK_RE.sub("", text, count=1)
    elif "</think>" in text.lower():  # 여는 태그를 템플릿이 붙여 닫는 태그만 오는 경우
        head, _, tail = re.split(r"(?i)(</think>)", text, maxsplit=1)
        if think is None:
            think = head.replace("<think>", "").strip() or None
        text = tail
    return text.strip(), think


def _reasoning_of(msg: Any) -> str | None:
    for key in ("reasoning_content", "reasoning"):
        v = getattr(msg, key, None)
        if not isinstance(v, str):
            extra = getattr(msg, "model_extra", None) or {}
            v = extra.get(key)
        if isinstance(v, str) and v.strip():
            return v
    return None


def _err(model: str, label: str, code: str) -> dict[str, Any]:
    return {"model": model, "label": label, "ok": False, "error_code": code, "error_message": ERROR_TEXT[code]}


def targets(settings: Settings) -> list[str]:
    return [m[len("custom:"):] for m in settings.models if is_custom_model(m)][:MAX_MODELS]


async def _one(name: str, message: str, budget: int, backend: BackendClient | Any, timeout: float,
               http_client: Any = None) -> dict[str, Any]:
    label = label_for(name)
    model_key = f"custom:{name}"
    call_id = None
    try:
        r = await backend.reserve_llm_call(None, model_key, external=True)
    except BackendError:
        return _err(name, label, "unavailable")
    if not r.get("allowed"):
        return _err(name, label, "daily_limit")
    call_id = r.get("call_id")

    async def finish(result: str, actual: str | None = None) -> None:
        if call_id is None:
            return
        try:
            await backend.finish_llm_call(call_id, result, model=actual)
        except BackendError:
            log.warning("llm-calls 결과 보고 실패")

    t0 = time.perf_counter()
    try:
        ep = load_custom_endpoint(model_key)
        client = openai.AsyncOpenAI(base_url=ep.base_url, api_key=ep.api_key or "EMPTY", max_retries=0, timeout=timeout,
                                    http_client=http_client)
        extra = thinking_params(thinking_mode_for(name), budget)
        kwargs: dict[str, Any] = {"extra_body": extra} if extra else {}
        resp = await asyncio.wait_for(
            client.chat.completions.create(model=ep.model, messages=[{"role": "user", "content": message}], **kwargs),
            timeout=timeout + 1)
    except (asyncio.TimeoutError, openai.APITimeoutError):
        await finish("error")
        return _err(name, label, "timeout")
    except openai.RateLimitError:
        await finish("rate_limited")
        return _err(name, label, "rate_limited")
    except openai.BadRequestError:
        await finish("error")
        log.warning("compare: 모델 %s 요청 거절(HTTP 400) — 생각 파라미터 방식을 확인하세요", name)
        return _err(name, label, "bad_request")
    except Exception as e:  # noqa: BLE001 — 연결 실패·5xx·설정 오류. 내용은 로그에 남기지 않는다.
        await finish("error")
        log.warning("compare: 모델 %s 호출 실패(%s)", name, type(e).__name__)
        return _err(name, label, "unavailable")
    elapsed = time.perf_counter() - t0
    actual = getattr(resp, "model", None)
    await finish("ok", actual if isinstance(actual, str) and actual and actual != model_key else None)
    if not resp.choices:
        return _err(name, label, "unavailable")
    msg = resp.choices[0].message
    answer, thinking = split_thinking(msg.content, _reasoning_of(msg))
    usage = getattr(resp, "usage", None)
    tokens = getattr(usage, "completion_tokens", None)
    return {"model": name, "label": label, "ok": True, "answer": answer, "thinking": thinking,
            "elapsed_sec": round(elapsed, 1), "tokens": tokens if isinstance(tokens, int) else None, "chars": len(answer)}


def _fake(settings: Settings, message: str, budget: int) -> dict[str, Any]:
    """LLM_FAKE=1: 모델을 부르지 않는다. 두 모델이 서로 다른 시간·길이. '오류테스트'가 있으면 두 번째만 timeout."""
    names = targets(settings) or ["qwen", "gemma"]
    specs = [(2.1, 1.0), (4.6, 2.1)]
    results = []
    for i, name in enumerate(names[:MAX_MODELS]):
        label = label_for(name)
        sec, scale = specs[i]
        if i == 1 and "오류테스트" in message:
            results.append(_err(name, label, "timeout"))
            continue
        answer = (f"[가짜 {label} 답변] 질문하신 \"{message[:40]}\"에 대한 안내입니다. " + "주문 상태를 확인한 뒤 자세히 안내드리겠습니다. " * int(2 + 3 * scale))
        thinking = None if budget == 0 else f"[가짜 생각] 질문 의도를 파악하고 답변 순서를 정리합니다. (생각 길이 설정 {budget})"
        results.append({"model": name, "label": label, "ok": True, "answer": answer.strip(), "thinking": thinking,
                        "elapsed_sec": sec, "tokens": int(len(answer) / 2.2), "chars": len(answer.strip())})
    return {"results": results}


async def compare(settings: Settings, backend: Any, message: str, budget: int, timeout: float = TIMEOUT_SEC,
                  http_client: Any = None) -> dict[str, Any]:
    if settings.fake:
        return _fake(settings, message, budget)
    names = targets(settings)
    results = await asyncio.gather(*[_one(n, message, budget, backend, timeout, http_client) for n in names])
    return {"results": list(results)}
