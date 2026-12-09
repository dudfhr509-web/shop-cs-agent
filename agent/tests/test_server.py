"""agent 서버(:8200) 테스트: POST /runs, GET /health, 순차 큐 (api-spec 7장).

FastAPI TestClient(lifespan 포함) + FakeBackend + MCP 스텁. 실제 backend·OpenRouter 호출 없음.
"""
from __future__ import annotations

import asyncio
import time

import pytest
from fastapi.testclient import TestClient

from conftest import SCENARIOS, FakeBackend, make_context
from cs_agent.config import ConfigError, Settings
from cs_agent.server import create_app

TOKEN = "test-service-token"
H = {"X-Service-Token": TOKEN}


class SlowBackend(FakeBackend):
    """컨텍스트 조회를 늦춰 run이 처리 중인 동안 요청을 더 넣을 수 있게 한다."""

    async def get_context(self, inquiry_id):
        await asyncio.sleep(0.4)
        return await super().get_context(inquiry_id)


def _backend(cls=FakeBackend) -> FakeBackend:
    ctxs = {}
    for i, sc in enumerate(SCENARIOS, start=1):
        d = SCENARIOS[sc]
        ctxs[i] = make_context(i, d["body"], d["customer"], d["order_no"])
    return cls(ctxs)


def _wait_done(app, n: int, timeout: float = 60.0) -> None:
    q = app.state.queue
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if len(q.finished) >= n and q.current_run_id is None and q.queue_length == 0:
            return
        time.sleep(0.05)
    raise AssertionError("run이 시간 안에 끝나지 않음")


@pytest.fixture
def client_factory(settings, stub_mcp):
    def make(backend):
        app = create_app(settings=settings, mcp_spec=stub_mcp, backend=backend)
        return app, TestClient(app)
    return make


def test_health(client_factory):
    app, c = client_factory(_backend())
    with c:
        r = c.get("/health")
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is True and body["fake_mode"] is True
    assert body["queue_length"] == 0 and body["current_run_id"] is None
    assert isinstance(body["models"], list)


@pytest.mark.parametrize("headers", [{}, {"X-Service-Token": "wrong"}])
def test_runs_requires_service_token(client_factory, headers):
    app, c = client_factory(_backend())
    with c:
        r = c.post("/runs", json={"run_id": 1, "inquiry_id": 1}, headers=headers)
    assert r.status_code == 401 and r.json()["error"]["code"] == "UNAUTHORIZED"
    assert app.state.queue.finished == []


@pytest.mark.parametrize("body", [{}, {"run_id": "x", "inquiry_id": 1}, {"run_id": 1}, [1, 2]])
def test_runs_validation(client_factory, body):
    app, c = client_factory(_backend())
    with c:
        r = c.post("/runs", json=body, headers=H)
    assert r.status_code == 422 and r.json()["error"]["code"] == "VALIDATION"


def test_runs_not_json(client_factory):
    app, c = client_factory(_backend())
    with c:
        r = c.post("/runs", content=b"not json", headers={**H, "Content-Type": "application/json"})
    assert r.status_code == 422


def test_runs_accepted_and_processed(client_factory):
    backend = _backend()
    app, c = client_factory(backend)
    with c:
        r = c.post("/runs", json={"run_id": 11, "inquiry_id": 1, "trigger": "auto"}, headers=H)
        assert r.status_code == 202
        assert r.json() == {"accepted": True, "queue_position": 1}
        _wait_done(app, 1)
    assert backend.patches[0] == (11, {"status": "running"})
    final = backend.patches[-1][1]
    assert final["status"] == "succeeded" and final["llm_calls"] == 3 and final["fake_mode"] is True


def test_duplicate_run_id_returns_200(client_factory):
    backend = _backend(SlowBackend)
    app, c = client_factory(backend)
    with c:
        assert c.post("/runs", json={"run_id": 21, "inquiry_id": 1}, headers=H).status_code == 202
        dup = c.post("/runs", json={"run_id": 21, "inquiry_id": 1}, headers=H)
        assert dup.status_code == 200 and dup.json() == {"accepted": False, "reason": "duplicate"}
        _wait_done(app, 1)
        # 끝난 뒤에는 같은 run_id를 다시 받을 수 있다(재처리)
        assert c.post("/runs", json={"run_id": 21, "inquiry_id": 1}, headers=H).status_code == 202
        _wait_done(app, 2)
    assert [p for p in backend.patches if p[1] == {"status": "running"}] == [(21, {"status": "running"})] * 2


def test_queue_runs_one_at_a_time(client_factory):
    backend = _backend(SlowBackend)
    app, c = client_factory(backend)
    with c:
        positions = [c.post("/runs", json={"run_id": 30 + i, "inquiry_id": i}, headers=H).json()["queue_position"]
                     for i in (1, 4, 5)]
        h = c.get("/health").json()
        assert h["current_run_id"] in (31, 34) and h["queue_length"] >= 1
        _wait_done(app, 3)
    assert positions[0] == 1 and positions[1] >= 2 and positions[2] >= 3
    # running/결과 보고가 run마다 붙어서 나온다(겹치지 않음) = 순차 처리
    seq = [(rid, body["status"]) for rid, body in backend.patches]
    assert seq == [(31, "running"), (31, "succeeded"), (34, "running"), (34, "succeeded"),
                   (35, "running"), (35, "succeeded")]


def test_unknown_inquiry_reports_failed(client_factory):
    backend = _backend()
    app, c = client_factory(backend)
    with c:
        assert c.post("/runs", json={"run_id": 41, "inquiry_id": 999}, headers=H).status_code == 202
        _wait_done(app, 1)
    assert backend.patches[-1] == (41, {"status": "failed", "llm_calls": 0, "fake_mode": True, "models_used": [],
                                        "error_code": "NOT_FOUND", "error_message": "문의 없음"})


def test_create_app_fails_without_service_token(stub_mcp):
    s = Settings(fake=True, service_token="")
    with pytest.raises(ConfigError):
        create_app(settings=s, mcp_spec=stub_mcp, backend=FakeBackend())


def test_create_app_fails_real_mode_non_free(stub_mcp):
    s = Settings(fake=False, service_token="t", models=["vendor/paid"], openrouter_key="k")
    with pytest.raises(ConfigError):
        create_app(settings=s, mcp_spec=stub_mcp, backend=FakeBackend())
