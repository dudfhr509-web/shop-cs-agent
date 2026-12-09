"""A-04 셀러 비서 단위 확인(1차-범위 7장 SC-06 '단위 확인', api-spec 4-2·5-2·6-1). 시드 직후 DB에서 돈다."""
from app.services import agent_client
from app.services import assistant as asvc

from .conftest import Turn, login, set_clock, svc

ORD = "ORD-20261204-0052"


def ev_types(ev):
    return [e["type"] for e in ev["events"]]


def test_tool_scope_rules(client):
    h = login(client)
    set_clock(client, h, "2026-12-09T16:10:00+09:00")
    t = Turn(client, h, "지연 배송 있는지 봐줘")
    # 시작 전(queued) 도구 → 409, 없는 턴 → 404
    assert t.raw("get_order", {"order_no": ORD}).status_code == 409
    r = client.post("/api/agent-tools/get_order", json={"order_no": ORD}, headers={**svc(), "X-Assistant-Turn-Id": "9999"})
    assert r.status_code == 404
    t.start()
    # 범위 헤더 둘 다 / 둘 다 없음 → 422
    r = client.post("/api/agent-tools/get_order", json={"order_no": ORD},
                    headers={**svc(), "X-Assistant-Turn-Id": str(t.id), "X-Inquiry-Id": "1"})
    assert r.status_code == 422
    assert client.post("/api/agent-tools/get_order", json={"order_no": ORD}, headers=svc()).status_code == 422
    # 셀러 요청 아님 → NOT_REQUESTED
    r = t.raw("create_approval", {"kind": "AP-06", "summary": "s", "action": {"order_no": ORD, "reply_body": "안내"}})
    assert r.status_code == 403 and r.json()["error"]["code"] == "NOT_REQUESTED"
    # 프로필 밖 → not_in_profile
    r = t.raw("send_reply", {"body": "안녕하세요"})
    assert r.status_code == 403 and r.json()["error"]["details"]["reason"] == "not_in_profile"
    # 문의 범위에서 비서 전용 도구 → 403
    r = client.post("/api/agent-tools/search_orders", json={"query": "문하준"}, headers={**svc(), "X-Inquiry-Id": "1"})
    assert r.status_code == 403 and r.json()["error"]["details"]["reason"] == "not_in_profile"
    # 마스킹
    o = t.tool("get_order", {"order_no": ORD})
    rc = o["recipient"]
    assert rc["phone"] == "010-****-0107" and "address2" not in rc and "zip" not in rc and len(rc["address1"].split()) == 2
    ev = t.events()
    assert [s["data"]["status"] for s in ev["events"] if s["type"] == "step"][-3:] == ["error", "running", "done"]
    err_steps = [s["data"] for s in ev["events"] if s["type"] == "step" and s["data"]["status"] == "error"]
    assert {s["error_code"] for s in err_steps} == {"NOT_REQUESTED"}  # 프로필 밖은 단계 없음
    # 답변 검사 + 버튼 필터
    ev = t.finish(1, "## 결과\n지연 배송 확인했습니다. 고객에게 안내 문자를 발송했습니다. [링크](https://x.test) <b>굵게</b>",
                  [{"type": "open_order", "args": {"order_no": ORD}},
                   {"type": "open_order", "args": {"order_no": "ORD-20261209-0001"}},   # 이번 턴에 없음
                   {"type": "open_order", "args": {"order_no": ORD}},                   # 중복
                   {"type": "ask", "args": {"chip": "today_summary"}},                  # 2차
                   {"type": "open_page", "args": {"page": "dashboard"}},                # enum 밖
                   {"type": "open_page", "args": {"page": "approvals"}},
                   "bad"])
    ans = [e for e in ev["events"] if e["type"] == "answer"][0]["data"]
    assert ans["replaced_sentences"] == 1 and "발송했습니다" not in ans["text"]
    assert "이 처리는 아직 실행되지 않았습니다. 승인 카드 화면에서 확인해 주세요." in ans["text"]
    assert "https" not in ans["text"] and "<b>" not in ans["text"] and "링크" in ans["text"] and "##" not in ans["text"]
    acts = [e for e in ev["events"] if e["type"] == "actions"][0]["data"]["items"]
    assert acts == [{"type": "open_order", "args": {"order_no": ORD}, "label": f"주문 {ORD}"},
                    {"type": "open_page", "args": {"page": "approvals"}, "label": "승인 카드 화면"}]
    # 끝난 턴 → 409
    assert t.raw("get_order", {"order_no": ORD}).status_code == 409
    r = client.patch(f"/api/internal/assistant-turns/{t.id}", json={"status": "running"}, headers=svc())
    assert r.status_code == 409
    assert client.get(f"/api/internal/assistant-turns/{t.id}/context", headers=svc()).status_code == 409


def test_card_rules(client):
    h = login(client)
    t = Turn(client, h, "이 주문 고객한테 출고 지연 안내 승인 카드 만들어", {"page": "order_detail", "order_no": ORD})
    t.start()
    body = {"kind": "AP-06", "summary": "출고 지연 안내", "action": {"reply_body": "고객님, 출고가 늦어 죄송합니다."}}
    r = t.raw("create_approval", body)  # order_no 없음 → 422
    assert r.status_code == 422
    c1 = t.tool("create_approval", {**body, "action": {**body["action"], "order_no": ORD}})
    assert c1["existing"] is False
    r = t.raw("create_approval", {**body, "action": {**body["action"], "order_no": "ORD-20261207-0071"}})
    assert r.status_code == 409 and r.json()["error"]["details"]["reason"] == "one_card_per_turn"
    ev = t.finish(2, "카드를 만들었습니다.")
    assert ev_types(ev).count("approval_created") == 1
    # AP-03은 검수 끝난(refund_pending) 반품만
    t = Turn(client, h, "RT-1204-0005 환불해 줘")
    t.start()
    r = t.raw("create_approval", {"kind": "AP-03", "summary": "환불", "action": {"return_no": "RT-1204-0005"}})
    assert r.status_code == 409 and r.json()["error"]["details"]["hint"] == "inspection_first"
    t.finish(1, "검수 먼저 해 주세요.")


def test_turn_api_errors_and_paths(client, monkeypatch):
    h, hs = login(client), login(client, "staff")
    assert client.post("/api/assistant/turns", headers=h, json={"message": ""}).status_code == 422
    assert client.post("/api/assistant/turns", headers=h, json={"message": "x", "page_context": {"page": "dashboard"}}).status_code == 422
    assert client.post("/api/assistant/turns", headers=h, json={"message": "x" * 501}).status_code == 422
    # 없는 맥락 ID는 버림(단계 없음)
    t = Turn(client, h, "이 주문 봐줘", {"page": "order_detail", "order_no": "ORD-20991231-9999"})
    ctx = t.start()
    assert ctx["prefetched"] == [] and ctx["page_context"]["order_no"] is None
    # 진행 중 턴 있으면 409 CONFLICT, 남의 대화·남의 턴 404
    r = client.post("/api/assistant/turns", headers=h, json={"message": "또"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "CONFLICT"
    r = client.post("/api/assistant/turns", headers=hs, json={"message": "x", "conversation_id": t.created["conversation_id"]})
    assert r.status_code == 404
    assert client.get(f"/api/assistant/turns/{t.id}/events", headers=hs).status_code == 404
    # MAX_LLM_CALLS → 규칙 요약 + error(retryable false)
    t.tool("get_order", {"order_no": ORD})
    r = client.patch(f"/api/internal/assistant-turns/{t.id}", headers=svc(),
                     json={"status": "succeeded", "llm_calls": 3, "answer": None, "error_code": "MAX_LLM_CALLS"})
    assert r.status_code == 200
    ev = t.events()
    assert ev_types(ev)[-4:] == ["answer", "actions", "error", "turn_done"]
    assert ev["events"][-4]["data"]["text"] == "조회한 내용: 주문 1건, 반품 0건. 질문을 좁혀 주세요."
    assert ev["events"][-3]["data"]["items"][0]["type"] == "open_order"
    assert ev["events"][-2]["data"] == {"code": "MAX_LLM_CALLS", "message": ev["events"][-2]["data"]["message"], "retryable": False}
    # after 폴링: after=0이면 전체 다시, after=next_after면 빈 목록
    assert len(t.events(0)["events"]) == len(ev["events"]) and t.events(ev["next_after"])["events"] == []
    assert t.events(2)["events"][0]["seq"] == 3
    # failed → error(retryable true) → turn_done failed
    t = Turn(client, h, "주문 봐줘")
    t.start()
    client.patch(f"/api/internal/assistant-turns/{t.id}", headers=svc(),
                 json={"status": "failed", "llm_calls": 1, "error_code": "LLM_ERROR", "error_message": "모델 오류"})
    ev = t.events()
    assert ev_types(ev)[-2:] == ["error", "turn_done"] and ev["events"][-2]["data"]["retryable"] is True
    assert ev["events"][-1]["data"]["status"] == "failed" and ev["status"] == "failed"
    # agent 서비스 연결 실패 → 턴 failed, 그래도 202
    monkeypatch.setattr(agent_client, "start_assistant_turn", lambda turn_id: "AGENT_UNAVAILABLE")
    r = client.post("/api/assistant/turns", headers=h, json={"message": "지연 배송 있는지 봐줘"})
    assert r.status_code == 202 and r.json()["status"] == "failed"
    ev = client.get(f"/api/assistant/turns/{r.json()['turn_id']}/events", headers=h).json()
    assert ev_types(ev) == ["turn_started", "step", "step", "error", "turn_done"]
    assert ev["events"][-2]["data"]["code"] == "AGENT_UNAVAILABLE"


def test_rule_mode(client, monkeypatch):
    h = login(client)
    calls = []
    monkeypatch.setattr(agent_client, "start_assistant_turn", lambda turn_id: calls.append(turn_id))
    monkeypatch.setenv("ASSISTANT_DAILY_LIMIT", "0")
    r = client.post("/api/assistant/turns", headers=h, json={"message": "오늘 승인 대기 요약해줘"})
    assert r.status_code == 202 and r.json()["mode"] == "rule" and r.json()["status"] == "succeeded" and calls == []
    ev = client.get(f"/api/assistant/turns/{r.json()['turn_id']}/events", headers=h).json()
    assert ev_types(ev) == ["turn_started", "step", "step", "answer", "actions", "turn_done"]
    assert ev["events"][3]["data"]["text"] == "오늘 비서 호출을 모두 썼습니다(0/0). 승인 카드·당일 출고 화면을 직접 확인해 주세요."
    assert [a["args"]["page"] for a in ev["events"][4]["data"]["items"]] == ["approvals", "shipping_today"]


def test_check_answer_unit():
    text, n = asvc.check_answer("- 반품을 접수했습니다.\n1. **환불해 드렸**어요. 다음 단계는 `검수`입니다.", "AP-03")
    assert n == 2 and text.startswith("- 승인 카드(AP-03)를 만들었습니다.") and "`검수`" in text
    assert asvc.request_detected("답 보내줘") and not asvc.request_detected("지연 배송 있는지 봐줘")
