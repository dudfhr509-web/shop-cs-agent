"""llm.py(OpenRouterLLM) 단위 테스트. 네트워크 없이 httpx2.MockTransport로 응답을 흉내 낸다.

openai 3.x SDK는 httpx2를 쓴다. 실제 OpenRouter 호출 0회.
"""
from __future__ import annotations

import asyncio
import json
from typing import Any

import httpx2
import pytest

from conftest import FakeBackend
from cs_agent.backend import BackendError
from cs_agent.config import ConfigError, Settings, check_free_models, is_free_model
from cs_agent.llm import OpenRouterLLM
from cs_agent.turns import LLMError

M1, M2 = "vendor/model-a:free", "vendor/model-b:free"
MSGS = [{"role": "system", "content": "s"}, {"role": "user", "content": "u"}]
TOOLS = [{"type": "function", "function": {"name": "get_order", "description": "d",
                                           "parameters": {"type": "object", "properties": {}}}}]


def completion(model: str, args: str = '{"order_no": "ORD-1"}', content: str | None = None) -> dict[str, Any]:
    msg: dict[str, Any] = {"role": "assistant", "content": content}
    if args is not None:
        msg["tool_calls"] = [{"id": "call_1", "type": "function",
                              "function": {"name": "get_order", "arguments": args}}]
    return {"id": "gen-1", "object": "chat.completion", "created": 0, "model": model,
            "choices": [{"index": 0, "message": msg, "finish_reason": "tool_calls" if args else "stop"}]}


class Router:
    """모델별로 돌려줄 상태 코드 목록. 요청을 기록한다."""

    def __init__(self, plan: dict[str, list[int]], args: str = '{"order_no": "ORD-1"}'):
        self.plan = {k: list(v) for k, v in plan.items()}
        self.args = args
        self.requests: list[dict[str, Any]] = []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        body = json.loads(request.content)
        self.requests.append({"url": str(request.url), "model": body["model"], "auth": request.headers.get("authorization")})
        status = self.plan[body["model"]].pop(0)
        if status == 200:
            return httpx2.Response(200, json=completion(body["model"], self.args))
        return httpx2.Response(status, json={"error": {"message": "x", "code": status}})


def make_llm(router: Router, backend: FakeBackend, models=(M1, M2)) -> OpenRouterLLM:
    client = httpx2.AsyncClient(transport=httpx2.MockTransport(router))
    return OpenRouterLLM(list(models), "test-key", backend, run_id=7, min_interval_sec=0, http_client=client)


def chat(llm: OpenRouterLLM):
    return asyncio.run(llm.chat(MSGS, TOOLS))


def test_success_first_model():
    r, b = Router({M1: [200]}), FakeBackend()
    llm = make_llm(r, b)
    turn = chat(llm)
    assert turn.model == M1 and turn.tool_calls[0].name == "get_order"
    assert turn.tool_calls[0].arguments == {"order_no": "ORD-1"}
    assert llm.calls_made == 1 and llm.models_used == [M1]
    assert b.llm_reservations == [(7, M1)] and b.llm_results == [(1, "ok")]
    assert r.requests[0]["url"] == "https://openrouter.ai/api/v1/chat/completions"
    assert r.requests[0]["auth"] == "Bearer test-key"


def test_failure_falls_back_once_then_succeeds():
    r, b = Router({M1: [500], M2: [200]}), FakeBackend()
    llm = make_llm(r, b)
    turn = chat(llm)
    assert turn.model == M2
    assert [q["model"] for q in r.requests] == [M1, M2]  # SDK 재시도 없음(max_retries=0)
    assert b.llm_results == [(1, "error"), (2, "ok")]
    # 예비로 넘어간 뒤에는 그 run의 다음 라운드도 예비 모델
    r.plan[M2].append(200)
    assert chat(llm).model == M2 and r.requests[-1]["model"] == M2


def test_two_429_pause_and_stop():
    r, b = Router({M1: [429], M2: [429]}), FakeBackend()
    llm = make_llm(r, b)
    with pytest.raises(LLMError) as e:
        chat(llm)
    assert e.value.code == "LLM_RATE_LIMITED"
    assert len(r.requests) == 2 and llm.calls_made == 2  # 3번째 시도 없음
    assert b.paused == [("rate_limited", "예비 모델까지 429")]
    assert b.llm_results == [(1, "rate_limited"), (2, "rate_limited")]


def test_both_fail_no_infinite_retry():
    r, b = Router({M1: [500], M2: [502]}), FakeBackend()
    llm = make_llm(r, b)
    with pytest.raises(LLMError) as e:
        chat(llm)
    assert e.value.code == "LLM_ERROR" and len(r.requests) == 2 and b.paused == []


def test_single_model_429_stops_without_pause():
    r, b = Router({M1: [429]}), FakeBackend()
    llm = make_llm(r, b, models=(M1,))
    with pytest.raises(LLMError) as e:
        chat(llm)
    assert e.value.code == "LLM_RATE_LIMITED" and len(r.requests) == 1 and b.paused == []


def test_reservation_denied_no_call():
    r, b = Router({M1: [200]}), FakeBackend()
    b.allow_llm = False
    llm = make_llm(r, b)
    with pytest.raises(LLMError) as e:
        chat(llm)
    assert e.value.code == "LLM_LIMIT" and r.requests == [] and llm.calls_made == 0


def test_reservation_api_missing_no_call():
    class NoReserve(FakeBackend):
        async def reserve_llm_call(self, run_id, model, turn_id=None):
            raise BackendError("NOT_FOUND", "없음", 404)
    r = Router({M1: [200]})
    llm = make_llm(r, NoReserve())
    with pytest.raises(LLMError) as e:
        chat(llm)
    assert e.value.code == "LLM_RESERVE_FAILED" and r.requests == []


def test_invalid_tool_args_passed_as_marker():
    r, b = Router({M1: [200]}, args="{not json"), FakeBackend()
    turn = chat(make_llm(r, b))
    assert turn.tool_calls[0].arguments == {"__invalid_json__": "{not json"}


def test_only_first_two_models_used():
    r, b = Router({M1: [500], M2: [500], "c/m:free": [200]}), FakeBackend()
    llm = make_llm(r, b, models=(M1, M2, "c/m:free"))
    with pytest.raises(LLMError):
        chat(llm)
    assert [q["model"] for q in r.requests] == [M1, M2]


@pytest.mark.parametrize("models", [["vendor/paid-model"], ["vendor/x:free", "openai/gpt-4o"], []])
def test_non_free_model_rejected(models):
    with pytest.raises(LLMError) as e:
        make_llm(Router({}), FakeBackend(), models=models)
    assert e.value.code == "LLM_CONFIG"


def test_openrouter_free_router_allowed():
    r, b = Router({"openrouter/free": [200]}), FakeBackend()
    llm = make_llm(r, b, models=("openrouter/free",))
    assert chat(llm).model == "openrouter/free"


# --- config (CLAUDE.md 6번, D-021) ---
def test_is_free_model():
    assert is_free_model("a/b:free") and is_free_model("openrouter/free")
    assert not is_free_model("openrouter/auto") and not is_free_model("a/b:free:x") and not is_free_model("a/free")
    assert check_free_models(["a/b:free", "openrouter/free", "x/y"]) == ["x/y"]


def _settings(**kw) -> Settings:
    s = Settings(service_token="t", **kw)
    return s


def test_fake_mode_drops_non_free_with_warning():
    s = _settings(fake=True, models=["a/b:free", "x/paid"])
    s.validate()
    assert s.models == ["a/b:free"]


def test_real_mode_rejects_non_free():
    with pytest.raises(ConfigError):
        _settings(fake=False, models=["x/paid"], openrouter_key="k").validate()


def test_real_mode_accepts_openrouter_free():
    s = _settings(fake=False, models=["openrouter/free"], openrouter_key="k")
    s.validate()
    assert s.models == ["openrouter/free"]


def test_real_mode_needs_key():
    with pytest.raises(ConfigError):
        _settings(fake=False, models=["a/b:free"]).validate()


def test_routed_model_recorded_when_alias_requested():
    """openrouter/free 같은 별칭을 보내면 응답의 model(실제 라우팅된 모델)을 기록한다."""
    real = "google/gemma-4-31b-it:free"

    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(200, json=completion(real))

    b = FakeBackend()
    client = httpx2.AsyncClient(transport=httpx2.MockTransport(handler))
    llm = OpenRouterLLM(["openrouter/free"], "test-key", b, run_id=7, min_interval_sec=0, http_client=client)
    turn = chat(llm)
    assert turn.model == real and llm.models_used == [real]
    assert b.llm_reservations == [(7, "openrouter/free")]      # 예약은 요청 별칭
    assert b.llm_actual_models == {1: real}                      # 결과 보고에 실제 모델


def test_same_model_as_requested_sends_no_model_field():
    r, b = Router({M1: [200]}), FakeBackend()
    chat(make_llm(r, b))
    assert b.llm_actual_models == {}
