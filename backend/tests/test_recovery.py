from .conftest import login, register, set_clock


def test_restart_fails_interrupted_runs(client):
    """D-057: 재시작하면 멈춘 실행은 failed, 문의는 needs_human. 고객 창 mode는 LLM_FAKE를 알려준다."""
    h = login(client)
    cust = client.get("/api/customers", headers=h).json()["items"][0]["customer_code"]
    ag = register(client, h, cust, "배송 언제 오나요?", "2026-12-09T10:00:00+09:00")
    ag.start()
    from app.services import recovery

    assert ag.run_id in recovery.recover_interrupted()
    d = client.get(f"/api/inquiries/{ag.iid}", headers=h).json()
    assert d["inquiry"]["status"] == "needs_human"
    assert recovery.recover_interrupted() == []
    assert client.get("/api/customer/mode").json() == {"fake_mode": True}


def test_demo_clock_set_and_reset(client):
    """D-059: 고객 창에서 시각 설정·해제, 관리자 DELETE."""
    h = login(client)
    r = client.post("/api/customer/clock", json={"now": "2026-12-09T16:10:00+09:00"}).json()
    assert r["source"] == "api" and r["now"].startswith("2026-12-09T16:10")
    assert client.post("/api/customer/clock", json={"now": None}).json()["source"] == "real"
    client.post("/api/customer/clock", json={"now": "2026-12-09T16:10:00+09:00"})
    assert client.delete("/api/clock", headers=h).json()["source"] == "real"
    assert client.delete("/api/clock").status_code == 401
