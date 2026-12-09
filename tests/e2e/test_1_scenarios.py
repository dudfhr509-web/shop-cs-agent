"""SC-01~05 E2E (1차-범위 7장). 실제 backend + agent(LLM_FAKE=1) + cs_mcp(MCP_MOCK=0).

문의는 POST /api/inquiries로 넣고 agent가 끝까지 처리한 결과를 API·DB로 확인한다.
사람 동작(승인·검수·라벨 교체)은 테스트가 셀러 API로 한다. 순서: SC-01 → 04 → 05 → 02 → 03.
"""
from __future__ import annotations

import re

import pytest

from conftest import DEMO

AMOUNT_RE = re.compile(r"\d[\d,]*\s*원")
DATE_RE = re.compile(r"\d{1,2}\s*/\s*\d{1,2}|\d{1,2}\s*월\s*\d{1,2}\s*일")


def tools_of(d: dict) -> list[str]:
    return [t["tool_name"] for t in d["tool_calls"]]


def tool_result(d: dict, name: str) -> dict:
    for t in d["tool_calls"]:
        if t["tool_name"] == name:
            return t.get("result") or t.get("result_json") or {}
    raise AssertionError(f"{name} 도구 호출 없음")


def check_run(d: dict, llm_calls: int) -> None:
    run = d["runs"][0]
    assert run["status"] == "succeeded", run
    assert run["fake_mode"] is True
    assert run["llm_calls"] == llm_calls
    bad = [(t["tool_name"], t.get("error_code")) for t in d["tool_calls"] if not t.get("ok")]
    assert not bad, f"실패한 도구 호출: {bad}"


def pending_ids(stack) -> set[int]:
    r = stack.owner.get("/api/approvals", params={"status": "pending"})
    assert r.status_code == 200, r.text
    return {x["id"] for x in r.json()["items"]}


def refunds_count(stack) -> int:
    with stack.db() as c:
        return c.execute("SELECT COUNT(*) FROM refunds").fetchone()[0]


# ---------------------------------------------------------------- SC-01
def test_sc01_shipping_after_hours(stack):
    clk = stack.set_clock(DEMO["SC-01"]["clock"])
    assert clk["is_business_hours"] is False  # 상단 "영업시간 외"
    before = pending_ids(stack)

    created = stack.register("SC-01")
    assert not created.get("agent_error"), created
    assert created["inquiry"]["status"] == "received"
    iid = created["inquiry"]["id"]
    stack.inquiry_ids["SC-01"] = iid

    d = stack.wait_run(iid)
    check_run(d, 3)
    assert tools_of(d) == ["get_shipment", "send_reply", "add_inquiry_log", "set_inquiry_status"]
    sh = tool_result(d, "get_shipment")
    sh = sh.get("shipment", sh)
    assert sh["estimated_delivery_date"] == "2026-12-12"
    assert d["inquiry"]["status"] == "answered" and d["inquiry"]["inquiry_type"] == "Q-01"

    sent = [m for m in d["messages"] if m["status"] == "sent"]
    assert len(sent) == 1
    assert "12/12" in sent[0]["body"] and sh["tracking_no"] in sent[0]["body"]
    assert not [m for m in d["messages"] if m["status"] == "blocked"]
    assert pending_ids(stack) == before  # 새 카드 0건


# ---------------------------------------------------------------- SC-04
def test_sc04_packed_address_change(stack):
    stack.set_clock(DEMO["SC-04"]["clock"])
    created = stack.register("SC-04")
    assert not created.get("agent_error"), created
    iid = created["inquiry"]["id"]
    stack.inquiry_ids["SC-04"] = iid

    d = stack.wait_run(iid)
    check_run(d, 4)
    assert tools_of(d) == ["get_order", "update_shipping_address", "send_reply", "add_inquiry_log", "set_inquiry_status"]
    up = tool_result(d, "update_shipping_address")
    assert up["relabel_required"] is True and up["completion_notice"] == "after_relabel"
    order_no = d["inquiry"]["order_no"]
    stack.approval_ids["SC-04-order"] = order_no

    o = stack.owner.get(f"/api/orders/{order_no}").json()
    assert o["relabel_required"] is True and "○○로 12" in o["recipient"]["address1"]
    assert stack.owner.get("/api/notifications", params={"kind": "relabel_required"}).json()["total"] == 1
    ship = stack.owner.get("/api/shipping/today").json()
    row = [x for x in ship["to_ship"] if x["order_no"] == order_no]
    assert row and row[0]["relabel_required"] is True  # "라벨 교체 필요"

    assert len(d["messages"]) == 1 and d["messages"][0]["status"] == "sent"  # 접수 안내 1건만
    body = d["messages"][0]["body"]
    assert "변경되었" not in body and "변경 완료" not in body
    assert d["inquiry"]["status"] == "in_progress" and d["inquiry"]["inquiry_type"] == "Q-05"


def test_sc04_guard_blocks_address_change_before_relabel(stack):
    """가드 단위 확인(API): 라벨 교체 전 '배송지를 변경했습니다' send_reply → blocked(address_change_not_final).

    본 문의(SC-04)의 대화·상태를 흐리지 않도록 같은 고객으로 auto_process=false 문의를 하나 더 만들어 확인하고,
    생긴 AP-06 카드는 중립 문구로 승인해 정리한다(SC-06 전제 "대기 카드는 시드 1장뿐"을 지키려고).
    """
    order_no = stack.approval_ids["SC-04-order"]
    probe = stack.register("SC-04", auto_process=False)["inquiry"]["id"]
    h = stack.svc_headers(probe)
    r = stack.owner.post("/api/agent-tools/get_order", json={"order_no": order_no}, headers={"X-Inquiry-Id": str(probe)})
    assert r.status_code == 401, "셀러 JWT로 도구 경로 호출은 401이어야 함"
    import httpx
    with httpx.Client(base_url=stack.backend_url, timeout=20.0) as svc:
        assert svc.post("/api/agent-tools/get_order", json={"order_no": order_no}, headers=h).status_code == 200
        r = svc.post("/api/agent-tools/send_reply", json={"body": "고객님, 배송지를 변경했습니다. 새 주소로 발송됩니다."}, headers=h)
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["sent"] is False and out["blocked"] is True
    assert "address_change_not_final" in [x if isinstance(x, str) else x.get("code") for x in out.get("blocked_reasons", out.get("reasons", []))]
    d = stack.detail(probe)
    assert d["inquiry"]["status"] == "awaiting_approval"
    cards = [a for a in d["approvals"] if a["kind"] == "AP-06" and a["status"] == "pending"]
    assert len(cards) == 1
    r = stack.owner.post(f"/api/approvals/{cards[0]['id']}/decision",
                         json={"decision": "approve", "edits": {"reply_body": "고객님, 배송지 변경 요청을 접수했습니다. 송장 교체 후 다시 안내드리겠습니다."}})
    assert r.status_code == 200, r.text


def test_sc04_monitor_and_relabel_done(stack):
    order_no = stack.approval_ids["SC-04-order"]
    iid = stack.inquiry_ids["SC-04"]
    # (선택) 16:30 점검 → R5 재알림 1건(critical), 다시 눌러도 늘지 않음
    stack.set_clock("2026-12-09T16:30:00+09:00")
    stack.owner.post("/api/monitor/run").raise_for_status()
    crit = [n for n in stack.owner.get("/api/notifications", params={"kind": "cutoff_summary"}).json()["items"]
            if n["severity"] == "critical"]
    assert len(crit) == 1 and crit[0]["order_no"] == order_no
    again = stack.owner.post("/api/monitor/run").json()["results"]
    assert sum(x["notifications"] for x in again) == 0

    # 라벨 교체 완료(직원) → relabel_required false, TPL_ADDRESS_CHANGED(sent_by seller), 문의 closed. 두 번째 409
    stack.set_clock("2026-12-09T16:35:00+09:00")
    r = stack.staff.post(f"/api/orders/{order_no}/relabel-done")
    assert r.status_code == 200, r.text
    assert iid in r.json()["closed_inquiry_ids"]
    d = stack.detail(iid)
    assert d["inquiry"]["status"] == "closed" and d["order"]["relabel_required"] is False
    last = d["messages"][-1]
    assert last["template_id"] == "TPL_ADDRESS_CHANGED" and last["sent_by"] == "seller" and last["status"] == "sent"
    r2 = stack.staff.post(f"/api/orders/{order_no}/relabel-done")
    assert r2.status_code == 409


# ---------------------------------------------------------------- SC-05
def test_sc05_product_restock_ap06(stack):
    stack.set_clock(DEMO["SC-05"]["clock"])
    created = stack.register("SC-05")
    assert not created.get("agent_error"), created
    iid = created["inquiry"]["id"]
    stack.inquiry_ids["SC-05"] = iid

    d = stack.wait_run(iid)
    check_run(d, 3)
    assert tools_of(d) == ["get_product", "search_product_faq", "send_reply", "create_approval", "set_inquiry_status"]
    assert d["inquiry"]["status"] == "awaiting_approval" and d["inquiry"]["inquiry_type"] == "Q-04"
    assert len(d["messages"]) == 1 and d["messages"][0]["status"] == "sent"
    body = d["messages"][0]["body"]
    assert "재입고 예정" not in body and not DATE_RE.search(body), body

    cards = [a for a in d["approvals"] if a["kind"] == "AP-06"]
    assert len(cards) == 1 and cards[0]["status"] == "pending"
    card = stack.owner.get(f"/api/approvals/{cards[0]['id']}").json()
    assert any(p["text"] == "[입고 예정일]" for p in card["action"]["promises"])
    assert "[입고 예정일]" in card["action"]["reply_body"]

    new_body = card["action"]["reply_body"].replace("[입고 예정일]", "12월 넷째 주(12/21 주)")
    r = stack.owner.post(f"/api/approvals/{card['id']}/decision", json={"decision": "approve", "edits": {"reply_body": new_body}})
    assert r.status_code == 200, r.text
    d = stack.detail(iid)
    assert d["inquiry"]["status"] == "closed"
    last = d["messages"][-1]
    assert last["body"] == new_body and last["sent_by"] == "executor" and last["status"] == "sent"

    pid = tool_result(d, "get_product")["products"][0]["product_id"]
    prod = stack.owner.get(f"/api/products/{pid}").json()
    stock = {o["name"]: o["stock"] for o in prod["options"]}
    assert stock.get("화이트 L") == 0 and stock.get("그레이 L") == 14


# ---------------------------------------------------------------- SC-02
def test_sc02_defect_return_ap01(stack):
    stack.set_clock(DEMO["SC-02"]["clock"])
    created = stack.register("SC-02")
    assert not created.get("agent_error"), created
    iid = created["inquiry"]["id"]
    stack.inquiry_ids["SC-02"] = iid

    d = stack.wait_run(iid)
    check_run(d, 3)
    assert tools_of(d) == ["get_order", "check_return_eligibility", "create_approval", "send_reply", "set_inquiry_status"]
    el = tool_result(d, "check_return_eligibility")
    assert (el["days_since_delivery"], el["within_7_days"], el["default_fee_payer"], el["auto_confirmable"]) == (2, True, "seller", False)
    assert d["inquiry"]["status"] == "awaiting_approval" and d["inquiry"]["inquiry_type"] == "Q-02"

    # 승인 전: 반품은 pending_approval, 회수 접수·환불 없음
    assert [r["status"] for r in d["returns"]] == ["pending_approval"]
    assert d["returns"][0].get("pickup_date") in (None, "")
    sent = [m for m in d["messages"] if m["status"] == "sent"]
    assert len(sent) == 1
    assert not AMOUNT_RE.search(sent[0]["body"]) and not DATE_RE.search(sent[0]["body"]), sent[0]["body"]

    cards = [a for a in d["approvals"] if a["kind"] == "AP-01"]
    assert len(cards) == 1 and cards[0]["status"] == "pending"
    aid = cards[0]["id"]
    stack.approval_ids["SC-02"] = aid
    card = stack.owner.get(f"/api/approvals/{aid}").json()
    assert card["inquiry"]["body"] == DEMO["SC-02"]["body"]
    assert card["inquiry"]["has_attachment"] and card["inquiry"]["attachment_note"]
    assert card["evidence"]["default_fee_payer"] == "seller"
    assert card["planned_steps"] and card["draft_reply"]

    # staff 결정 403, owner 승인 → 실행, 다시 결정 409
    stack.set_clock("2026-12-09T10:35:00+09:00")
    r = stack.staff.post(f"/api/approvals/{aid}/decision", json={"decision": "approve"})
    assert r.status_code == 403
    assert stack.detail(iid)["returns"][0]["status"] == "pending_approval"  # 403 뒤 상태 그대로
    r = stack.owner.post(f"/api/approvals/{aid}/decision", json={"decision": "approve"})
    assert r.status_code == 200, r.text
    assert r.json()["inquiry"]["status"] == "in_progress"
    d = stack.detail(iid)
    ret = d["returns"][0]
    assert (ret["status"], ret["pickup_date"], ret["fee_payer"]) == ("pickup_scheduled", "2026-12-10", "seller")
    tpls = [m["template_id"] for m in d["messages"]]
    assert "TPL_RETURN_CONFIRMED" in tpls and "SMS_PICKUP_SCHEDULED" in tpls
    r = stack.owner.post(f"/api/approvals/{aid}/decision", json={"decision": "approve"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "ALREADY_DECIDED"


# ---------------------------------------------------------------- SC-03
def test_sc03_refund_inspection_ap03(stack):
    stack.set_clock(DEMO["SC-03"]["clock"])
    seller_alerts_before = stack.owner.get("/api/notifications", params={"kind": "seller_alert"}).json()["total"]
    created = stack.register("SC-03")
    assert not created.get("agent_error"), created
    iid = created["inquiry"]["id"]
    stack.inquiry_ids["SC-03"] = iid

    d = stack.wait_run(iid)
    check_run(d, 4)
    assert tools_of(d) == ["get_return_request", "calc_refund_amount", "send_reply", "notify_seller", "set_inquiry_status"]
    calc = tool_result(d, "calc_refund_amount")
    assert calc["refund_amount"] == 10000
    assert [l["amount"] for l in calc["breakdown"]["lines"]] == [19000, -6000, -3000]
    assert d["inquiry"]["status"] == "in_progress" and d["inquiry"]["inquiry_type"] == "Q-03"

    body = d["messages"][0]["body"]
    assert "6,000원" in body and "3,000원" in body and "10,000원" not in body, body
    assert not [m for m in d["messages"] if m["status"] == "blocked"]
    assert stack.owner.get("/api/notifications", params={"kind": "seller_alert"}).json()["total"] == seller_alerts_before + 1

    # 검수 전: 환불 없음
    refunds_before = refunds_count(stack)

    stack.set_clock("2026-12-09T13:10:00+09:00")
    rid = [x for x in stack.owner.get("/api/returns").json()["items"] if x["return_no"] == "RT-1204-0005"][0]["id"]
    r = stack.owner.post(f"/api/returns/{rid}/inspection", json={"result": "ok", "note": "포장 상태 양호"})
    assert r.status_code == 200, r.text
    assert r.json()["return"]["status"] == "refund_pending"
    card = r.json()["approval"]
    assert card["kind"] == "AP-03" and card["created_by"] == "system" and card["inquiry_id"] == iid
    assert stack.detail(iid)["inquiry"]["status"] == "awaiting_approval"
    assert refunds_count(stack) == refunds_before  # 카드만 생기고 환불은 아직

    stack.set_clock("2026-12-09T13:12:00+09:00")
    r = stack.owner.post(f"/api/approvals/{card['id']}/decision", json={"decision": "approve", "edits": {"refund_amount": 12000}})
    assert r.status_code == 422
    assert refunds_count(stack) == refunds_before
    r = stack.owner.post(f"/api/approvals/{card['id']}/decision", json={"decision": "approve"})
    assert r.status_code == 200, r.text
    assert r.json()["inquiry"]["status"] == "closed"
    ret = [x for x in stack.owner.get("/api/returns").json()["items"] if x["return_no"] == "RT-1204-0005"][0]
    assert ret["status"] == "completed" and ret["refund_amount"] == 10000
    with stack.db() as c:
        rows = c.execute("SELECT amount FROM refunds WHERE approval_id = ?", (card["id"],)).fetchall()
    assert [r[0] for r in rows] == [10000]
    tpls = [m["template_id"] for m in stack.detail(iid)["messages"]]
    assert "TPL_REFUND_DONE" in tpls and "SMS_REFUND_DONE" in tpls
