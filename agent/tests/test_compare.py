"""POST /compare (D-076) 테스트. 로컬 가짜 OpenAI 호환 서버(임시 포트)만 쓴다. 외부 호출 0회."""
from __future__ import annotations

import json
import logging
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import pytest
from fastapi.testclient import TestClient

from conftest import FakeBackend
from cs_agent.compare import split_thinking, thinking_params
from cs_agent.config import Settings
from cs_agent.server import create_app

SVC = "t-" + "compare-service"
QKEY, GKEY = "qwen-fake-key-1234567890", "gemma-fake-key-1234567890"


class FakeServer:
    def __init__(self):
        self.requests: list[dict[str, Any]] = []
        self.mode = {QKEY: "ok", GKEY: "ok"}   # ok | think_tag | reasoning | slow | 429 | 400 | 500
        owner = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers.get("content-length", 0))) or b"{}")
                key = (self.headers.get("authorization") or "").removeprefix("Bearer ")
                owner.requests.append({"key": key, "body": body, "t": time.monotonic()})
                mode = owner.mode[key]
                if mode == "slow":
                    time.sleep(3)
                if mode in ("429", "400", "500"):
                    return self._send(int(mode), {"error": {"message": "x"}})
                msg: dict[str, Any] = {"role": "assistant", "content": "안녕하세요 답변입니다"}
                if mode == "think_tag":
                    msg["content"] = "<think>먼저 생각합니다</think>\n\n최종 답변입니다"
                if mode == "reasoning":
                    msg["reasoning_content"] = "서버가 분리한 생각"
                self._send(200, {"id": "g", "object": "chat.completion", "created": 0, "model": "served-" + body["model"],
                                 "choices": [{"index": 0, "message": msg, "finish_reason": "stop"}],
                                 "usage": {"prompt_tokens": 3, "completion_tokens": 42, "total_tokens": 45}})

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
def srv(monkeypatch):
    s = FakeServer()
    for n, k in (("QWEN", QKEY), ("GEMMA", GKEY)):
        monkeypatch.setenv(f"LLM_CUSTOM_{n}_BASE_URL", s.url)
        monkeypatch.setenv(f"LLM_CUSTOM_{n}_API_KEY", k)
        monkeypatch.setenv(f"LLM_CUSTOM_{n}_MODEL", f"{n.lower()}-real-name")
    monkeypatch.delenv("LLM_CUSTOM_QWEN_LABEL", raising=False)
    monkeypatch.delenv("LLM_CUSTOM_GEMMA_LABEL", raising=False)
    monkeypatch.delenv("LLM_CUSTOM_QWEN_THINKING_MODE", raising=False)
    monkeypatch.delenv("LLM_CUSTOM_GEMMA_THINKING_MODE", raising=False)
    yield s
    s.close()


def client(backend=None, fake=False, models=("custom:qwen", "custom:gemma"), timeout=120.0):
    st = Settings(service_token=SVC, fake=fake, models=list(models), openrouter_key="k")
    app = create_app(st, backend=backend or FakeBackend(), compare_timeout=timeout)
    return TestClient(app)


H = {"X-Service-Token": SVC}


def post(c, message="택배가 안 와요, 어떻게 하나요?", **kw):
    return c.post("/compare", headers=H, json={"message": message, **kw})


def by_model(r):
    return {x["model"]: x for x in r.json()["results"]}


# ---------------------------------------------------------------- 실제 호출 경로(가짜 서버)
def test_two_models_called_concurrently_with_independent_fresh_conversation(srv):
    srv.mode = {QKEY: "slow", GKEY: "slow"}
    with client(timeout=10) as c:
        t0 = time.monotonic()
        r = post(c)
        total = time.monotonic() - t0
    assert r.status_code == 200 and all(x["ok"] for x in r.json()["results"])
    assert total < 5.5, f"두 모델이 순서대로 불린 듯함({total:.1f}s)"        # 3초짜리 둘이 동시면 약 3초
    assert abs(srv.requests[0]["t"] - srv.requests[1]["t"]) < 1.0
    for q in srv.requests:
        assert q["body"]["messages"] == [{"role": "user", "content": "택배가 안 와요, 어떻게 하나요?"}]   # 도구·시스템·이전 대화 없음
        assert "tools" not in q["body"]
    assert {q["body"]["model"] for q in srv.requests} == {"qwen-real-name", "gemma-real-name"}


def test_response_shape_label_tokens_chars_and_no_secrets(srv, monkeypatch, caplog):
    monkeypatch.setenv("LLM_CUSTOM_GEMMA_LABEL", "젬마")
    with caplog.at_level(logging.DEBUG):
        with client() as c:
            r = post(c)
    res = by_model(r)
    q = res["qwen"]
    assert q["label"] == "Qwen" and res["gemma"]["label"] == "젬마"
    assert q["ok"] and q["answer"] == "안녕하세요 답변입니다" and q["chars"] == len("안녕하세요 답변입니다") and q["tokens"] == 42
    assert isinstance(q["elapsed_sec"], float) and q["thinking"] is None
    blob = r.text + caplog.text
    for secret in (srv.url, "127.0.0.1", QKEY, GKEY, "qwen-real-name", "served-"):
        assert secret not in blob


def test_think_tag_and_reasoning_content_split(srv):
    srv.mode = {QKEY: "think_tag", GKEY: "reasoning"}
    with client() as c:
        res = by_model(post(c))
    assert res["qwen"]["thinking"] == "먼저 생각합니다" and res["qwen"]["answer"] == "최종 답변입니다"
    assert res["gemma"]["thinking"] == "서버가 분리한 생각" and res["gemma"]["answer"] == "안녕하세요 답변입니다"


def test_split_thinking_unit():
    assert split_thinking("<think>a</think>b", None) == ("b", "a")
    assert split_thinking("a</think>b", None) == ("b", "a")                       # 여는 태그가 템플릿에 붙은 경우
    assert split_thinking("<think>a</think>b", "서버 생각") == ("b", "서버 생각")   # reasoning_content 우선, 태그는 제거
    assert split_thinking("그냥 답", None) == ("그냥 답", None)


def test_thinking_budget_passed_default_mode(srv):
    with client() as c:
        post(c, thinking_budget=2048)
        post(c)                       # 기본 1024
        post(c, thinking_budget=0)
    b = [q["body"] for q in srv.requests]
    assert b[0]["chat_template_kwargs"] == {"enable_thinking": True} and b[0]["thinking_budget"] == 2048
    assert b[2]["thinking_budget"] == 1024
    assert b[4]["chat_template_kwargs"] == {"enable_thinking": False} and "thinking_budget" not in b[4]


def test_thinking_modes_selectable(srv, monkeypatch):
    monkeypatch.setenv("LLM_CUSTOM_QWEN_THINKING_MODE", "budget_field")
    monkeypatch.setenv("LLM_CUSTOM_GEMMA_THINKING_MODE", "none")
    with client() as c:
        post(c, thinking_budget=512)
    bodies = {q["key"]: q["body"] for q in srv.requests}
    assert bodies[QKEY]["thinking_budget"] == 512 and "chat_template_kwargs" not in bodies[QKEY]
    assert "thinking_budget" not in bodies[GKEY] and "chat_template_kwargs" not in bodies[GKEY]
    assert thinking_params("none", 10) == {} and thinking_params("budget_field", 0) == {"thinking_budget": 0}


def test_one_timeout_other_still_ok(srv):
    srv.mode = {QKEY: "ok", GKEY: "slow"}
    with client(timeout=1.0) as c:
        res = by_model(post(c))
    assert res["qwen"]["ok"] and res["gemma"]["ok"] is False
    assert res["gemma"]["error_code"] == "timeout" and "시간 초과" in res["gemma"]["error_message"]


def test_one_429_other_ok_and_no_retry(srv):
    srv.mode = {QKEY: "429", GKEY: "ok"}
    with client() as c:
        res = by_model(post(c))
    assert res["qwen"]["error_code"] == "rate_limited" and res["gemma"]["ok"]
    assert sum(1 for q in srv.requests if q["key"] == QKEY) == 1


def test_bad_request_no_retry_without_params(srv, caplog):
    srv.mode = {QKEY: "400", GKEY: "ok"}
    with caplog.at_level(logging.WARNING):
        with client() as c:
            res = by_model(post(c, thinking_budget=512))
    assert res["qwen"]["error_code"] == "bad_request" and "생각 길이" in res["qwen"]["error_message"]
    assert sum(1 for q in srv.requests if q["key"] == QKEY) == 1              # 파라미터 빼고 재시도하지 않는다
    assert srv.url not in caplog.text and QKEY not in caplog.text


def test_server_error_is_unavailable_and_unreachable(srv, monkeypatch):
    srv.mode = {QKEY: "500", GKEY: "ok"}
    monkeypatch.setenv("LLM_CUSTOM_GEMMA_BASE_URL", "http://127.0.0.1:9/v1")   # 닫힌 포트
    with client() as c:
        res = by_model(post(c))
    assert res["qwen"]["error_code"] == "unavailable" and res["gemma"]["error_code"] == "unavailable"
    assert "127.0.0.1" not in json.dumps(res, ensure_ascii=False)


def test_reservation_per_call_and_daily_limit_only_that_model(srv):
    class LimitedBackend(FakeBackend):
        async def reserve_llm_call(self, run_id, model, turn_id=None, external=False):
            await super().reserve_llm_call(run_id, model, turn_id, external)
            if model == "custom:gemma":
                return {"allowed": False, "reason": "custom_daily_limit"}
            return {"allowed": True, "call_id": len(self.llm_reservations)}
    b = LimitedBackend()
    with client(backend=b) as c:
        res = by_model(post(c))
    assert b.llm_reservations == [(("external", None), "custom:qwen"), (("external", None), "custom:gemma")]
    assert res["qwen"]["ok"] and res["gemma"]["error_code"] == "daily_limit" and "한도" in res["gemma"]["error_message"]
    assert [x for x in srv.requests if x["key"] == GKEY] == []                  # 한도 초과 모델은 호출하지 않음
    assert b.llm_results and b.llm_actual_models                                # 결과 보고(실제 모델 이름)


def test_validation_and_auth(srv):
    with client() as c:
        assert c.post("/compare", json={"message": "x"}).status_code == 401
        assert c.post("/compare", headers={"X-Service-Token": "no"}, json={"message": "x"}).status_code == 401
        for bad in ({}, {"message": ""}, {"message": "   "}, {"message": "가" * 4001}, {"message": "x", "thinking_budget": -1},
                    {"message": "x", "thinking_budget": 8193}, {"message": "x", "thinking_budget": "1"}, {"message": "x", "thinking_budget": True}):
            assert c.post("/compare", headers=H, json=bad).status_code == 422, bad
        assert c.post("/compare", headers=H, content=b"{").status_code == 422
        assert c.post("/compare", headers=H, json={"message": "가" * 4000, "thinking_budget": 8192}).status_code == 200
    with client(models=("a/b:free",)) as c2:
        assert post(c2).status_code == 409   # custom 모델 없음


def test_max_two_models(srv, monkeypatch):
    monkeypatch.setenv("LLM_CUSTOM_THIRD_BASE_URL", srv.url)
    monkeypatch.setenv("LLM_CUSTOM_THIRD_MODEL", "third")
    srv.mode["EMPTY"] = "ok"
    with client(models=("custom:qwen", "custom:gemma", "custom:third")) as c:
        r = post(c)
    assert [x["model"] for x in r.json()["results"]] == ["qwen", "gemma"]


# ---------------------------------------------------------------- 가짜 모드
def test_fake_mode_no_calls_different_times_and_error_case(srv):
    with client(fake=True) as c:
        r = post(c)
        res = r.json()["results"]
        assert [x["model"] for x in res] == ["qwen", "gemma"] and all(x["ok"] for x in res)
        assert res[0]["elapsed_sec"] != res[1]["elapsed_sec"] and res[0]["chars"] != res[1]["chars"]
        assert res[0]["thinking"] and res[0]["tokens"]
        off = post(c, thinking_budget=0).json()["results"]
        assert off[0]["thinking"] is None
        err = by_model(post(c, message="오류테스트 입니다"))
        assert err["qwen"]["ok"] and err["gemma"]["ok"] is False and err["gemma"]["error_code"] == "timeout"
    assert srv.requests == []                                                   # 모델을 부르지 않았다


def test_fake_mode_works_without_custom_models():
    with client(fake=True, models=()) as c:
        assert [x["model"] for x in post(c).json()["results"]] == ["qwen", "gemma"]
