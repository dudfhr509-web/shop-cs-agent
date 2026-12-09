"""실제 LLM 호출 예약·결과·중지 내부 API(api-spec 5장, D-037). 가짜 LLM에서는 agent가 부르지 않는다."""
import os
import sqlite3

from app import db

from .conftest import Turn, login, svc


def _run(client, code="C-101"):
    c = next(c for c in client.get("/api/customer/customers").json()["items"] if c["customer_code"] == code)
    r = client.post("/api/customer/messages", json={"customer_id": c["id"], "body": "문의"})
    assert r.status_code == 201, r.text
    return client.agent_calls[-1]


def _reserve(client, **body):
    r = client.post("/api/internal/llm-calls", json={"model": "test/model:free", **body}, headers=svc())
    assert r.status_code == 200, r.text
    return r.json()


def _limits(mp, total="45", agent="30", assistant="12", staff="6"):
    for k, v in (("LLM_DAILY_LIMIT", total), ("AGENT_DAILY_LIMIT", agent), ("ASSISTANT_DAILY_LIMIT", assistant),
                 ("ASSISTANT_STAFF_DAILY_LIMIT", staff)):
        mp.setenv(k, v)


def _sql(sql):
    conn = sqlite3.connect(os.environ["DB_PATH"])
    try:
        with conn:
            return conn.execute(sql).fetchall()
    finally:
        conn.close()


def test_reserve_and_result(client, monkeypatch):
    _limits(monkeypatch)
    run = _run(client)
    assert client.post("/api/internal/llm-calls", json={"model": "m"}, headers=svc()).status_code == 422
    assert client.post("/api/internal/llm-calls", json={"model": "m", "run_id": 1, "turn_id": 1}, headers=svc()).status_code == 422
    assert client.post("/api/internal/llm-calls", json={"model": "m", "run_id": 9999}, headers=svc()).status_code == 404
    assert client.post("/api/internal/llm-calls", json={"model": "m", "run_id": run}).status_code == 401  # 토큰 없음
    a = _reserve(client, run_id=run)
    assert a["allowed"] is True and a["agent"] == "A-01" and a["is_reserve"] is False and a["limit"] == 45 and a["used_today"] == 1
    r = client.patch(f"/api/internal/llm-calls/{a['call_id']}", json={"result": "rate_limited"}, headers=svc())
    assert r.status_code == 200 and r.json() == {"id": a["call_id"], "result": "rate_limited"}
    # 실제 라우팅된 모델명 저장(요청 별칭 → 응답 model)
    r = client.patch(f"/api/internal/llm-calls/{a['call_id']}", json={"result": "ok", "model": "google/real:free"}, headers=svc())
    assert r.status_code == 200 and r.json()["result"] == "ok"
    assert _sql(f"SELECT model FROM llm_calls WHERE id = {a['call_id']}")[0][0] == "google/real:free"
    client.patch(f"/api/internal/llm-calls/{a['call_id']}", json={"result": "ok"}, headers=svc())  # model 없으면 유지
    assert _sql(f"SELECT model FROM llm_calls WHERE id = {a['call_id']}")[0][0] == "google/real:free"
    assert client.patch(f"/api/internal/llm-calls/{a['call_id']}", json={"result": "ok", "model": ""}, headers=svc()).status_code == 422
    assert client.patch(f"/api/internal/llm-calls/{a['call_id']}", json={"result": "bad"}, headers=svc()).status_code == 422
    assert client.patch("/api/internal/llm-calls/9999", json={"result": "ok"}, headers=svc()).status_code == 404


def test_limits(client, monkeypatch):
    run = _run(client, "C-102")
    used = db.one(db.connect(), "SELECT COUNT(*) n FROM llm_calls")["n"]
    # A-01 일반 몫: 이미 쓴 만큼이 상한이면 거부, 전체 상한이 먼저
    _limits(monkeypatch, total=str(used), agent="30")
    d = _reserve(client, run_id=run)
    assert d == {"allowed": False, "reason": "daily_limit", "used_today": used, "limit": used}
    _limits(monkeypatch, agent="1")
    d = _reserve(client, run_id=run)
    assert d["allowed"] is False and d["reason"] == "agent_limit" and d["limit"] == 1
    # 예비(reprocess): 45-30-12=3, 여기서는 1-1-0=0 → reserve_limit
    _sql(f"UPDATE agent_runs SET trigger = 'reprocess' WHERE id = {run}")
    _limits(monkeypatch, total="1000", agent="1000", assistant="0")
    assert _reserve(client, run_id=run)["reason"] == "reserve_limit"
    _limits(monkeypatch, total="11", agent="10", assistant="0")
    ok = _reserve(client, run_id=run)
    assert ok["allowed"] and ok["is_reserve"] is True
    _limits(monkeypatch, total="11", agent="10", assistant="0")
    assert _reserve(client, run_id=run)["reason"] == "reserve_limit"  # 예비 몫 0 → 거부(예비 1행 있음)


def test_assistant_limits_and_pause(client, monkeypatch):
    hs = login(client, "staff")
    t = Turn(client, hs, "주문 봐줘")
    t.start()
    _limits(monkeypatch, assistant="12", staff="1")
    a = _reserve(client, turn_id=t.id)
    assert a["allowed"] and a["agent"] == "A-04" and a["is_reserve"] is False
    d = _reserve(client, turn_id=t.id)  # 직원 1인 몫 1회 소진
    assert d["allowed"] is False and d["reason"] == "staff_limit" and d["limit"] == 1
    _limits(monkeypatch, assistant="1", staff="6")
    assert _reserve(client, turn_id=t.id)["reason"] == "assistant_limit"
    # 비서 중지: A-04만 paused, A-01은 영향 없음, 새 턴은 규칙 모드
    _limits(monkeypatch)
    r = client.post("/api/internal/agent-pause", json={"reason": "rate_limited", "detail": "429", "scope": "assistant"},
                    headers=svc())
    assert r.status_code == 200 and r.json()["paused_date"]
    assert _reserve(client, turn_id=t.id)["reason"] == "paused"
    assert _reserve(client, run_id=_run(client, "C-103"))["allowed"] is True
    h = login(client)
    notis = client.get("/api/notifications", headers=h).json()["items"]
    assert [n["title"] for n in notis if n["kind"] == "agent_paused"] == ["셀러 비서 규칙 모드 전환"]
    # 문의 중지(scope 기본 agent): A-01 paused
    client.post("/api/internal/agent-pause", json={"reason": "rate_limited"}, headers=svc())
    assert _reserve(client, run_id=_run(client, "C-104"))["reason"] == "paused"
    _sql("DELETE FROM app_settings WHERE key IN ('agent_paused_date', 'assistant_paused_date')")  # 다른 테스트에 영향 없게
