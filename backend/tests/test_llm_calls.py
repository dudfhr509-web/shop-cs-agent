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


def test_external_a05_reservation_and_separate_limit(client, monkeypatch):
    _limits(monkeypatch)
    monkeypatch.setenv("EXTERNAL_DAILY_LIMIT", "2")
    before_a01 = _sql("SELECT COUNT(*) FROM llm_calls WHERE agent = 'A-01'")[0][0]
    # 셋 중 정확히 하나만
    for bad in ({}, {"external": True, "run_id": 1}, {"external": True, "turn_id": 1}):
        assert client.post("/api/internal/llm-calls", json={"model": "m", **bad}, headers=svc()).status_code == 422
    a = _reserve(client, external=True)
    assert a["allowed"] is True and a["agent"] == "A-05" and a["is_reserve"] is False and a["limit"] == 45
    row = _sql(f"SELECT agent, run_id, inquiry_id, turn_id, user_id, provider FROM llm_calls WHERE id = {a['call_id']}")[0]
    assert row == ("A-05", None, None, None, None, "openrouter")
    assert _reserve(client, external=True)["allowed"] is True
    d = _reserve(client, external=True)  # A-05 몫(2) 소진
    assert d == {"allowed": False, "reason": "external_limit", "used_today": 2, "limit": 2}
    # A-01·A-04 몫은 A-05가 갉아먹지 않는다
    assert _sql("SELECT COUNT(*) FROM llm_calls WHERE agent = 'A-01'")[0][0] == before_a01
    assert _reserve(client, run_id=_run(client, "C-105"))["allowed"] is True
    # 하루 전체 한도에는 포함된다
    _limits(monkeypatch, total=str(_sql("SELECT COUNT(*) FROM llm_calls WHERE provider = 'openrouter'")[0][0]))
    assert _reserve(client, external=True)["reason"] == "daily_limit"
    # 문의·비서 중지의 영향은 받지 않는다
    _limits(monkeypatch)
    client.post("/api/internal/agent-pause", json={"reason": "rate_limited"}, headers=svc())
    client.post("/api/internal/agent-pause", json={"reason": "rate_limited", "scope": "assistant"}, headers=svc())
    monkeypatch.setenv("EXTERNAL_DAILY_LIMIT", "99")
    assert _reserve(client, external=True)["allowed"] is True
    _sql("DELETE FROM app_settings WHERE key IN ('agent_paused_date', 'assistant_paused_date')")


def test_custom_models_counted_separately(client, monkeypatch):
    _limits(monkeypatch)
    run = _run(client, "C-106")
    monkeypatch.setenv("LLM_CUSTOM_DAILY_LIMIT", "2")
    c1 = _reserve(client, run_id=run, model="custom:qwen")
    assert c1["allowed"] is True and c1["limit"] == 2 and c1["used_today"] >= 1
    assert _sql(f"SELECT provider FROM llm_calls WHERE id = {c1['call_id']}") == [("custom",)]
    # 실제 모델 이름으로 덮어써도 custom으로 계속 센다
    client.patch(f"/api/internal/llm-calls/{c1['call_id']}", json={"result": "ok", "model": "qwen-real"}, headers=svc())
    assert _sql(f"SELECT model, provider FROM llm_calls WHERE id = {c1['call_id']}") == [("qwen-real", "custom")]
    used0 = _sql("SELECT COUNT(*) FROM llm_calls WHERE provider = 'custom'")[0][0]
    for _ in range(2 - used0):
        _reserve(client, external=True, model="custom:gemma")
    d = _reserve(client, run_id=run, model="custom:qwen")
    assert d["allowed"] is False and d["reason"] == "custom_daily_limit" and d["limit"] == 2 and d["used_today"] == 2
    assert _reserve(client, external=True, model="custom:x")["reason"] == "custom_daily_limit"
    # OpenRouter 예약은 custom 한도와 무관, custom 호출은 OpenRouter 몫·전체에 안 섞인다
    openrouter_before = _sql("SELECT COUNT(*) FROM llm_calls WHERE provider = 'openrouter'")[0][0]
    _limits(monkeypatch, total=str(openrouter_before + 1), agent="1000", assistant="0")
    assert _reserve(client, run_id=run)["allowed"] is True
    assert _reserve(client, run_id=run)["reason"] == "daily_limit"
    # 반대로 OpenRouter 전체 한도가 차도 custom은 한도 안이면 허용(custom 한도를 늘리면)
    monkeypatch.setenv("LLM_CUSTOM_DAILY_LIMIT", "50")
    assert _reserve(client, run_id=run, model="custom:qwen")["allowed"] is True
    # custom은 OpenRouter 중지의 영향도 받지 않는다
    _limits(monkeypatch)
    client.post("/api/internal/agent-pause", json={"reason": "rate_limited"}, headers=svc())
    assert _reserve(client, run_id=run, model="custom:qwen")["allowed"] is True
    assert _reserve(client, run_id=run)["reason"] == "paused"
    _sql("DELETE FROM app_settings WHERE key IN ('agent_paused_date', 'assistant_paused_date')")


def test_migration_rebuilds_old_llm_calls(tmp_path, monkeypatch):
    from app import config, db
    old = tmp_path / "old.db"
    ddl = config.SCHEMA_PATH.read_text(encoding="utf-8")
    ddl = ddl.replace("CHECK (agent IN ('A-01','A-04','A-05'))", "CHECK (agent IN ('A-01','A-04'))").replace(
        "  provider TEXT NOT NULL DEFAULT 'openrouter' CHECK (provider IN ('openrouter','custom')),\n", "")
    assert "provider" not in ddl.split("CREATE TABLE IF NOT EXISTS llm_calls")[1].split(");")[0]
    conn = sqlite3.connect(old)
    conn.executescript(ddl)
    conn.executemany("INSERT INTO llm_calls(agent, model, kst_date, created_at, updated_at) VALUES ('A-01', ?, '2026-12-12', 't', 't')",
                     [("google/x:free",), ("custom:qwen",)])
    conn.commit()
    conn.close()
    monkeypatch.setenv("DB_PATH", str(old))
    db.init_db()
    db.init_db()  # 두 번째는 아무 일 없음
    c = sqlite3.connect(old)
    assert c.execute("SELECT model, provider FROM llm_calls ORDER BY id").fetchall() == [("google/x:free", "openrouter"), ("custom:qwen", "custom")]
    c.execute("INSERT INTO llm_calls(agent, model, kst_date, created_at, updated_at) VALUES ('A-05', 'm', '2026-12-12', 't', 't')")
    assert c.execute("SELECT COUNT(*) FROM sqlite_master WHERE name = 'idx_llm_calls_date'").fetchone()[0] == 1
    c.commit()
    c.close()
