"""POST /api/dev/compare(D-076): owner 확인 + 검증 + agent /compare 전달. 가짜 agent는 로컬 HTTP 서버."""
import json
import os
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from .conftest import login

RESULT = {"results": [
    {"model": "qwen", "label": "Qwen", "ok": True, "answer": "안녕하세요", "thinking": "생각", "elapsed_sec": 1.5, "tokens": 10, "chars": 5},
    {"model": "gemma", "label": "Gemma", "ok": False, "error_code": "timeout", "error_message": "응답 시간 초과"}]}


@pytest.fixture()
def fake_agent(monkeypatch):
    seen = []

    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            n = int(self.headers.get("content-length") or 0)
            seen.append({"path": self.path, "token": self.headers.get("x-service-token"), "body": json.loads(self.rfile.read(n))})
            out = json.dumps(RESULT).encode()
            self.send_response(200)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)

        def log_message(self, *a):
            pass

    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setenv("AGENT_URL", f"http://127.0.0.1:{srv.server_port}")
    yield seen
    srv.shutdown()


def test_forward_ok_and_default_budget(client, fake_agent):
    h = login(client)
    r = client.post("/api/dev/compare", headers=h, json={"message": "택배가 안 와요"})
    assert r.status_code == 200 and r.json() == RESULT  # agent 응답을 그대로
    assert fake_agent == [{"path": "/compare", "token": os.environ["SERVICE_TOKEN"],
                           "body": {"message": "택배가 안 와요", "thinking_budget": 1024}}]
    r = client.post("/api/dev/compare", headers=h, json={"message": "x", "thinking_budget": 0})
    assert r.status_code == 200 and fake_agent[-1]["body"]["thinking_budget"] == 0
    assert client.post("/api/dev/compare", headers=h, json={"message": "x" * 4000, "thinking_budget": 8192}).status_code == 200
    assert os.environ["SERVICE_TOKEN"] not in r.text


@pytest.mark.parametrize("body", [
    {}, {"message": ""}, {"message": "x" * 4001}, {"message": "a", "thinking_budget": -1}, {"message": "a", "thinking_budget": 8193},
    {"message": "a", "thinking_budget": "1024"}, {"message": "a", "thinking_budget": 1.5}, {"message": "a", "thinking_budget": True}, {"message": 5},
])
def test_validation_422_not_forwarded(client, fake_agent, body):
    r = client.post("/api/dev/compare", headers=login(client), json=body)
    assert r.status_code == 422 and r.json()["error"]["code"] == "VALIDATION", body
    assert fake_agent == []


def test_auth(client, fake_agent):
    assert client.post("/api/dev/compare", json={"message": "a"}).status_code == 401
    assert client.post("/api/dev/compare", json={"message": "a"}, headers={"X-Service-Token": os.environ["SERVICE_TOKEN"]}).status_code == 401
    r = client.post("/api/dev/compare", json={"message": "a"}, headers=login(client, "staff"))
    assert r.status_code == 403 and r.json()["error"]["code"] == "FORBIDDEN"
    assert fake_agent == []


def test_agent_down_503_without_internals(client, monkeypatch):
    monkeypatch.setenv("AGENT_URL", "http://127.0.0.1:9")  # 닫힌 포트
    r = client.post("/api/dev/compare", headers=login(client), json={"message": "a"})
    assert r.status_code == 503 and r.json()["error"]["code"] == "AGENT_UNAVAILABLE"
    assert "127.0.0.1" not in r.text and os.environ["SERVICE_TOKEN"] not in r.text
    assert "연결하지 못했습니다" in r.json()["error"]["message"]


def test_agent_bad_response_503(client, monkeypatch):
    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            self.send_response(500)
            self.send_header("content-length", "0")
            self.end_headers()

        def log_message(self, *a):
            pass

    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setenv("AGENT_URL", f"http://127.0.0.1:{srv.server_port}")
    try:
        r = client.post("/api/dev/compare", headers=login(client), json={"message": "a"})
        assert r.status_code == 503 and r.json()["error"]["code"] == "AGENT_UNAVAILABLE"
    finally:
        srv.shutdown()
