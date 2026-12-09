"""공통 규칙: 인증 3종, 도구 경로 404·403·422, 가드 차단, agent 연결 실패, 1차 범위 밖 422."""
from .conftest import login, register, svc


def test_auth_boundaries(client):
    assert client.post("/api/auth/login", json={"username": "owner", "password": "wrong"}).status_code == 401
    h = login(client)
    assert client.get("/api/auth/me", headers=h).json()["role"] == "owner"
    assert client.get("/api/auth/me").status_code == 401
    # 서비스 토큰으로 셀러 API → 401, 셀러 토큰으로 내부·도구 API → 401
    assert client.get("/api/approvals", headers=svc()).status_code == 401
    assert client.get("/api/internal/inquiries/1/context", headers=h).status_code == 401
    r = client.post("/api/agent-tools/get_order", json={"order_no": "x"}, headers={**h, "X-Inquiry-Id": "1"})
    assert r.status_code == 401 and r.json()["error"]["code"] == "UNAUTHORIZED"


def test_tool_route_rules(client):
    h = login(client)
    ag = register(client, h, "C-101", "택배 언제 오나요", "2026-12-11T10:00:00+09:00")
    ag.start()
    # 실행 동작·2차 도구·없는 도구 → 404
    for name in ("execute_refund", "confirm_return", "schedule_pickup", "cancel_order", "nope"):
        assert ag.raw(name, {}).status_code == 404
    # 없는 문의 → 404
    r = client.post("/api/agent-tools/get_order", json={"order_no": "ORD-20261210-0087"},
                    headers={**svc(), "X-Inquiry-Id": "99999"})
    assert r.status_code == 404
    # 다른 고객 주문 → 403, 기록은 남음
    r = ag.raw("get_order", {"order_no": "ORD-20261204-0031"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "FORBIDDEN"
    # 입력 형식 → 422 (fields)
    r = ag.raw("check_return_eligibility", {"order_no": "ORD-20261210-0087", "reason": "bad"})
    assert r.status_code == 422 and "reason" in r.json()["error"]["details"]["fields"]
    # 2차 카드 종류 → 422 not_in_phase1
    r = ag.raw("create_approval", {"kind": "AP-04", "summary": "x", "action": {}})
    assert r.status_code == 422 and r.json()["error"]["details"]["reason"] == "not_in_phase1"
    # 발송된 주문 주소 변경 → 409 + AP-05 제안
    r = ag.raw("update_shipping_address", {"order_no": "ORD-20261210-0087", "zip": "1", "address1": "a"})
    assert r.status_code == 409 and r.json()["error"]["details"]["suggest_approval"] == "AP-05"
    # 가드: 도구 결과에 없는 날짜·금액·약속 표현 → blocked + AP-06(system) + awaiting_approval
    r = ag.tool("send_reply", {"body": "12월 25일까지 보내드리겠습니다. 5,000원 할인 쿠폰도 드려요."})
    assert r["blocked"] is True and r["approval_id"]
    assert {"date_not_in_tool_results", "amount_not_in_tool_results", "promise_words"} <= set(r["reasons"])
    d = client.get(f"/api/inquiries/{ag.iid}", headers=h).json()
    assert d["inquiry"]["status"] == "awaiting_approval"
    assert [t["ok"] for t in d["tool_calls"]].count(False) >= 4  # 실패 호출도 기록
    card = client.get(f"/api/approvals/{r['approval_id']}", headers=h).json()
    assert card["created_by"] == "system" and card["kind"] == "AP-06"
    # 1차 범위 밖 결정 → 422
    r2 = client.post(f"/api/approvals/{r['approval_id']}/decision", headers=h, json={"decision": "reject", "reject_reason": "manual"})
    assert r2.status_code == 422 and r2.json()["error"]["details"]["reason"] == "not_in_phase1"
    # answered로 바꾸려 해도 pending 카드가 있으면 awaiting_approval 유지
    assert ag.tool("set_inquiry_status", {"status": "answered", "inquiry_type": "Q-01"})["status"] == "awaiting_approval"
    ag.finish(2)
    # 끝난 run 다시 보고 → 409
    r = client.patch(f"/api/internal/agent-runs/{ag.run_id}", json={"status": "running"}, headers=svc())
    assert r.status_code == 409


def test_address_guard_before_relabel(client):
    """SC-04 가드 단위 확인: 라벨 교체 전 '배송지를 변경했습니다' → blocked(address_change_not_final)."""
    h = login(client)
    ag = register(client, h, "C-104", "주소 바꿔주세요", "2026-12-09T15:40:00+09:00")
    ag.start()
    ag.tool("update_shipping_address", {"order_no": "ORD-20261209-0044", "zip": "00000", "address1": "경기도 ○○시 ○○로 12",
                                        "address2": "101동 1203호"})
    r = ag.tool("send_reply", {"body": "배송지를 변경했습니다."})
    assert r["blocked"] is True and "address_change_not_final" in r["reasons"]


def test_agent_unavailable(client, monkeypatch):
    from app.services import agent_client
    monkeypatch.setattr(agent_client, "start_run", lambda *a, **k: "AGENT_UNAVAILABLE")
    h = login(client)
    cid = client.get("/api/customers?q=C-101", headers=h).json()["items"][0]["id"]
    r = client.post("/api/inquiries", headers=h, json={"customer_id": cid, "channel": "talktalk", "body": "안녕하세요"})
    assert r.status_code == 201
    d = r.json()
    assert d["agent_error"] == "AGENT_UNAVAILABLE" and d["run"]["status"] == "failed" and d["inquiry"]["status"] == "received"
    assert client.post("/api/inquiries", headers=h, json={"customer_id": 9999, "channel": "talktalk", "body": "x"}).status_code == 404
    assert client.put("/api/clock", headers=h, json={"now": "2026-12-09T10:00:00"}).status_code == 422
