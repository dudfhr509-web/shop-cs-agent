"""고객 창 공개 API(api-spec '고객 창 API', D-048). 로그인 없이 호출, SC-01을 이 API로 끝까지."""
import json
from pathlib import Path

from .conftest import Agent, login, svc

SC01 = next(d for d in json.loads((Path(__file__).resolve().parents[1] / "seed" / "demo_inquiries.json")
                                  .read_text(encoding="utf-8")) if d["scenario"] == "SC-01")


def test_customer_window_sc01(client):
    # 목록: 로그인 없이, 전화번호 등 없음
    r = client.get("/api/customer/customers")
    assert r.status_code == 200
    items = r.json()["items"]
    assert set(items[0]) == {"id", "customer_code", "name", "order_count"}
    cust = next(c for c in items if c["customer_code"] == SC01["customer_code"])
    assert client.get("/api/customer/conversations/9999/messages").status_code == 404
    assert client.post("/api/customer/messages", json={"customer_id": 9999, "body": "x"}).status_code == 404
    assert client.post("/api/customer/messages", json={"customer_id": cust["id"], "body": "x", "demo_at": "2026-12-11T22:40:00"}
                       ).status_code == 422

    # 메시지 보내기 + demo_at → 가상 시계가 먼저 맞춰짐
    r = client.post("/api/customer/messages", json={"customer_id": cust["id"], "body": SC01["body"], "demo_at": SC01["clock"]})
    assert r.status_code == 201, r.text
    iid, mid = r.json()["inquiry_id"], r.json()["message_id"]
    assert mid == 1
    h = login(client)
    clk = client.get("/api/clock", headers=h).json()
    assert clk["source"] == "api" and clk["now"].startswith("2026-12-11T22:4")
    d = client.get(f"/api/inquiries/{iid}", headers=h).json()
    assert d["inquiry"]["status"] == "received" and d["inquiry"]["received_at"].startswith("2026-12-11T22:4")
    run_id = client.agent_calls[-1]

    # 처리 중에는 고객 본문만 보임
    ag = Agent(client, iid, run_id)
    ag.start()
    conv = client.get(f"/api/customer/conversations/{cust['id']}/messages").json()
    assert [i["sent_by"] for i in conv["items"]] == ["customer"] and conv["inquiry_status"] == "processing"
    assert set(conv["items"][0]) == {"id", "inquiry_id", "sent_by", "body", "created_at", "has_attachment", "attachment_note", "order"}

    assert conv["items"][0]["order"] is None  # 아직 주문 연결 전
    # 에이전트 답변(SC-01 흐름)
    ctx = ag.context()
    order_no, name = ctx["recent_orders"][0]["order_no"], ctx["customer"]["name"]
    sh = ag.tool("get_shipment", {"order_no": order_no})["shipment"]
    ag.tool("send_reply", {"body": f"{name} 고객님, 12/12 도착 예정입니다. 송장번호: {sh['tracking_no']}"})
    ag.tool("set_inquiry_status", {"status": "answered", "inquiry_type": "Q-01"})
    ag.finish(3)

    conv = client.get(f"/api/customer/conversations/{cust['id']}/messages").json()
    assert [(i["id"], i["sent_by"]) for i in conv["items"]] == [(1, "customer"), (2, "agent")]
    assert "12/12" in conv["items"][1]["body"] and conv["inquiry_status"] == "answered"
    for it in conv["items"]:  # 문의에 연결된 주문 요약(고객에게 보이는 정보만)
        assert it["order"] == {"order_no": order_no, "items_summary": it["order"]["items_summary"], "status": "shipped",
                               "status_label": "발송", "tracking_no": sh["tracking_no"], "expected_arrival": "2026-12-12"}
    # after: 이미 본 것은 빠짐
    assert [i["id"] for i in client.get(f"/api/customer/conversations/{cust['id']}/messages?after=1").json()["items"]] == [2]
    assert client.get(f"/api/customer/conversations/{cust['id']}/messages?after=2").json()["items"] == []
    # 전화번호·초안·로그는 어디에도 없음
    raw = json.dumps(conv, ensure_ascii=False)
    assert "010-" not in raw and "recipient" not in raw and "draft" not in raw and "tool_calls" not in raw


def test_customer_window_hides_unsent(client):
    """승인 대기 초안(approvals.draft_reply)과 차단된 답변은 고객 창에 안 나온다."""
    c = next(c for c in client.get("/api/customer/customers").json()["items"] if c["customer_code"] == "C-106")
    items = client.get(f"/api/customer/conversations/{c['id']}/messages").json()["items"]
    bodies = " ".join(i["body"] for i in items)
    assert items and "[단가]" not in bodies  # SD-37 초안(빈칸)은 안 보임
    assert all(i["sent_by"] in ("customer", "agent", "executor", "seller") for i in items)


def test_customer_orders_and_order_link(client):
    cs = {c["customer_code"]: c for c in client.get("/api/customer/customers").json()["items"]}
    c102, c101 = cs["C-102"], cs["C-101"]
    assert client.get("/api/customer/customers/9999/orders").status_code == 404
    items = client.get(f"/api/customer/customers/{c102['id']}/orders").json()["items"]
    assert items and set(items[0]) == {"order_no", "ordered_at", "items_summary", "status", "status_label", "tracking_no",
                                       "expected_arrival", "total_price"}
    assert [i["ordered_at"] for i in items] == sorted((i["ordered_at"] for i in items), reverse=True)
    mine = items[0]["order_no"]
    other = client.get(f"/api/customer/customers/{c101['id']}/orders").json()["items"][0]["order_no"]
    # 남의 주문 → 422, 아무것도 만들어지지 않음
    r = client.post("/api/customer/messages", json={"customer_id": c102["id"], "body": "문의", "order_no": other})
    assert r.status_code == 422
    assert client.get(f"/api/customer/conversations/{c102['id']}/messages").json()["items"] == []
    # 내 주문 → 문의에 연결, 대화 item.order에 바로 보임
    r = client.post("/api/customer/messages", json={"customer_id": c102["id"], "body": "이 주문 문의", "order_no": mine})
    assert r.status_code == 201, r.text
    h = login(client)
    assert client.get(f"/api/inquiries/{r.json()['inquiry_id']}", headers=h).json()["order"]["order_no"] == mine
    it = client.get(f"/api/customer/conversations/{c102['id']}/messages").json()["items"][0]
    assert it["order"]["order_no"] == mine


def _ask(client, code, body, demo_at):
    c = next(c for c in client.get("/api/customer/customers").json()["items"] if c["customer_code"] == code)
    r = client.post("/api/customer/messages", json={"customer_id": c["id"], "body": body, "demo_at": demo_at})
    assert r.status_code == 201, r.text
    return c["id"], r.json()["inquiry_id"], client.agent_calls[-1]


def test_handoff_ack_on_needs_human(client):
    """시나리오에 없는 문장 → needs_human이어도 고객에게 접수 안내 1건(TPL_HANDOFF_ACK), 중복 없음."""
    from app import db
    from app.common import send_handoff_ack

    cid, iid, run_id = _ask(client, "C-104", "언제오나요", "2026-12-09T11:00:00+09:00")  # 영업시간 안
    ag = Agent(client, iid, run_id)
    ag.start()
    ag.tool("set_inquiry_status", {"status": "needs_human", "reason": "의도 불명"})
    ag.finish(1)
    conv = client.get(f"/api/customer/conversations/{cid}/messages").json()
    assert conv["inquiry_status"] == "needs_human"
    assert [i["sent_by"] for i in conv["items"]] == ["customer", "executor"]
    assert conv["items"][1]["body"] == ("문의 남겨 주셔서 감사합니다. 확인 후 답변드릴게요. 영업시간(평일 10~17시) 내에 연락드립니다.")
    h = login(client)
    logs = client.get(f"/api/inquiries/{iid}", headers=h).json()["logs"]
    assert [l["action"] for l in logs].count("message_sent") == 1
    with db.session(write=True) as conn:  # 다시 needs_human 경로를 타도 중복 없음
        assert send_handoff_ack(conn, iid, "2026-12-09T11:05:00+09:00") is None
    assert len(client.get(f"/api/customer/conversations/{cid}/messages").json()["items"]) == 2

    # run 실패 경로 + 영업시간 밖 문구
    cid2, iid2, run2 = _ask(client, "C-105", "도와주세요", "2026-12-11T22:40:00+09:00")
    r = client.patch(f"/api/internal/agent-runs/{run2}", json={"status": "failed", "error_code": "LLM_ERROR"},
                     headers=svc())
    assert r.status_code == 200, r.text
    items = client.get(f"/api/customer/conversations/{cid2}/messages").json()["items"]
    assert [i["sent_by"] for i in items] == ["customer", "executor"]
    assert "영업시간 밖" in items[1]["body"] and "12월 14일(월)" in items[1]["body"]

    # 이미 고객에게 답변이 나간 문의는 보내지 않는다
    cid3, iid3, run3 = _ask(client, "C-103", "문의", "2026-12-09T11:10:00+09:00")
    ag = Agent(client, iid3, run3)
    ag.start()
    ag.tool("send_reply", {"body": "접수했습니다. 확인 후 안내드리겠습니다."})
    ag.tool("set_inquiry_status", {"status": "needs_human", "reason": "사람 확인"})
    ag.finish(2)
    assert [i["sent_by"] for i in client.get(f"/api/customer/conversations/{cid3}/messages").json()["items"]] == ["customer", "agent"]
