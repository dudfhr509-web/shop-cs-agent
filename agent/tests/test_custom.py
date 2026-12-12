"""custom:이름 엔드포인트(D-069) 테스트. 로컬 가짜 OpenAI 호환 서버(임시 포트)만 쓴다. 외부 호출 0회.

주소·키 값은 테스트 안에서 만든 가짜 값이다.
"""
from __future__ import annotations

import asyncio
import json
import logging
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import pytest

from conftest import FakeBackend
from cs_agent import llm as llm_mod
from cs_agent.config import (ConfigError, Settings, check_free_models, is_custom_model, is_free_model,
                             load_custom_endpoint)
from cs_agent.llm import OpenRouterLLM, mask_secrets
from cs_agent.turns import LLMError

QKEY, GKEY = "qwen-fake-key-1234567890", "gemma-fake-key-1234567890"
MSGS = [{"role": "system", "content": "s"}, {"role": "user", "content": "u"}]
TOOLS = [{"type": "function", "function": {"name": "get_order", "description": "d",
                                           "parameters": {"type": "object", "properties": {}}}}]


class FakeOpenAIServer:
    """키(Authorization)로 어느 엔드포인트인지 구분. tools_ok=False면 tools가 있는 요청에 400."""

    def __init__(self):
        self.requests: list[dict[str, Any]] = []
        self.behavior: dict[str, str] = {QKEY: "ok", GKEY: "ok"}  # ok | no_tools | 429
        owner = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):  # 서버 로그 끄기
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers.get("content-length", 0))) or b"{}")
                key = (self.headers.get("authorization") or "").removeprefix("Bearer ")
                owner.requests.append({"path": self.path, "key": key, "body": body})
                mode = owner.behavior.get(key, "ok")
                if mode == "429":
                    return self._send(429, {"error": {"message": "rate", "code": 429}})
                if mode == "no_tools" and body.get("tools"):
                    return self._send(400, {"error": {"message": "auto tool choice requires --enable-auto-tool-choice", "code": 400}})
                msg = {"role": "assistant", "content": None, "tool_calls": [
                    {"id": "c1", "type": "function", "function": {"name": "get_order", "arguments": "{\"order_no\": \"ORD-1\"}"}}]}
                self._send(200, {"id": "g", "object": "chat.completion", "created": 0, "model": "served-" + body["model"],
                                 "choices": [{"index": 0, "message": msg, "finish_reason": "tool_calls"}]})

            def _send(self, code, obj):
                raw = json.dumps(obj).encode()
                self.send_response(code)
                self.send_header("content-type", "application/json")
                self.send_header("content-length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}/v1"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


@pytest.fixture
def server(monkeypatch):
    s = FakeOpenAIServer()
    monkeypatch.setenv("LLM_CUSTOM_QWEN_BASE_URL", s.url)
    monkeypatch.setenv("LLM_CUSTOM_QWEN_API_KEY", QKEY)
    monkeypatch.setenv("LLM_CUSTOM_QWEN_MODEL", "qwen-real-name")
    monkeypatch.setenv("LLM_CUSTOM_GEMMA_BASE_URL", s.url)
    monkeypatch.setenv("LLM_CUSTOM_GEMMA_API_KEY", GKEY)
    monkeypatch.setenv("LLM_CUSTOM_GEMMA_MODEL", "gemma-real-name")
    llm_mod._custom_used.clear()
    yield s
    s.close()


def make(models, b=None, **kw):
    return OpenRouterLLM(models, "", b or FakeBackend(), run_id=5, min_interval_sec=0, **kw)


def chat(llm):
    return asyncio.run(llm.chat(MSGS, TOOLS))


# ---------------------------------------------------------------- config
def test_custom_name_detection_and_free_check_scope():
    assert is_custom_model("custom:qwen") and not is_custom_model("custom:") and not is_custom_model("qwen")
    assert not is_free_model("custom:qwen")           # 무료 모델은 아니지만
    assert check_free_models(["custom:qwen", "a/b:free", "openrouter/free"]) == []   # 검사에서만 면제
    assert check_free_models(["custom:qwen", "vendor/paid", "x:paid"]) == ["vendor/paid", "x:paid"]  # OpenRouter는 그대로


def test_real_mode_custom_only_needs_no_openrouter_key(server):
    s = Settings(service_token="t", fake=False, models=["custom:qwen", "custom:gemma"])
    s.validate()


def test_real_mode_custom_plus_paid_openrouter_still_rejected(server):
    with pytest.raises(ConfigError):
        Settings(service_token="t", fake=False, models=["custom:qwen", "vendor/paid"], openrouter_key="k").validate()


def test_real_mode_mixed_needs_openrouter_key(server):
    with pytest.raises(ConfigError):
        Settings(service_token="t", fake=False, models=["custom:qwen", "a/b:free"]).validate()


def test_missing_env_names_variables_not_values(monkeypatch):
    monkeypatch.delenv("LLM_CUSTOM_QWEN_BASE_URL", raising=False)
    monkeypatch.setenv("LLM_CUSTOM_QWEN_MODEL", "secret-model-name")
    with pytest.raises(ConfigError) as e:
        load_custom_endpoint("custom:qwen")
    assert "LLM_CUSTOM_QWEN_BASE_URL" in str(e.value) and "secret-model-name" not in str(e.value)


def test_endpoint_repr_hides_values(server):
    ep = load_custom_endpoint("custom:qwen")
    text = repr(ep) + str(ep)
    assert server.url not in text and QKEY not in text and "qwen-real-name" not in text


def test_fake_mode_keeps_custom_models(monkeypatch):
    s = Settings(service_token="t", fake=True, models=["custom:qwen", "vendor/paid"])
    s.validate()
    assert s.models == ["custom:qwen"]


# ---------------------------------------------------------------- 호출
def test_custom_call_uses_env_url_key_and_real_model_name(server):
    b = FakeBackend()
    turn = chat(make(["custom:qwen"], b))
    req = server.requests[0]
    assert req["path"] == "/v1/chat/completions" and req["key"] == QKEY
    assert req["body"]["model"] == "qwen-real-name" and req["body"]["tool_choice"] == "auto"
    assert turn.tool_calls[0].name == "get_order"
    assert b.llm_reservations == [(5, "custom:qwen")]          # 예약은 custom:이름(backend가 한도 구분)
    assert turn.model == "served-qwen-real-name"
    assert b.llm_actual_models == {1: "served-qwen-real-name"}  # 결과 보고에는 실제 모델 이름


def test_http_library_does_not_log_endpoint_url(server, caplog):
    with caplog.at_level(logging.INFO):
        chat(make(["custom:qwen"]))
    assert server.url not in caplog.text and "127.0.0.1" not in caplog.text and QKEY not in caplog.text


def test_tools_unsupported_falls_back_once_with_clear_masked_warning(server, caplog):
    server.behavior[QKEY] = "no_tools"
    b = FakeBackend()
    with caplog.at_level(logging.WARNING, logger="cs_agent.llm"):
        turn = chat(make(["custom:qwen", "custom:gemma"], b))
    assert [r["key"] for r in server.requests] == [QKEY, GKEY]    # 1회만 넘김
    assert turn.model == "served-gemma-real-name"
    text = "\n".join(r.getMessage() for r in caplog.records)
    assert "도구 호출" in text and "custom:qwen" in text
    assert server.url not in text and QKEY not in text and "127.0.0.1" not in text


def test_both_custom_fail_stops_no_third_call(server):
    server.behavior = {QKEY: "no_tools", GKEY: "no_tools"}
    with pytest.raises(LLMError) as e:
        chat(make(["custom:qwen", "custom:gemma"]))
    assert len(server.requests) == 2
    assert QKEY not in str(e.value) and server.url not in str(e.value)


def test_429_policy_same_as_openrouter(server):
    server.behavior = {QKEY: "429", GKEY: "429"}
    b = FakeBackend()
    with pytest.raises(LLMError) as e:
        chat(make(["custom:qwen", "custom:gemma"], b))
    assert e.value.code == "LLM_RATE_LIMITED" and len(server.requests) == 2 and b.paused


def test_custom_daily_limit_in_process(server):
    llm = make(["custom:qwen"], custom_daily_limit=2)
    chat(llm)
    chat(llm)
    with pytest.raises(LLMError) as e:
        chat(llm)
    assert e.value.code == "LLM_LIMIT" and len(server.requests) == 2


def test_mask_secrets():
    t = mask_secrets("fail at https://x.example/v1 with Bearer abc123 and sk-abcdefgh12345678")
    assert "x.example" not in t and "abc123" not in t and "sk-abcdefgh" not in t
