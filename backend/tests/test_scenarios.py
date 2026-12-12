"""1차-범위 7장 SC-01~05 중 backend 몫. 에이전트 도구 경로를 직접 불러 가짜 LLM 흐름을 재현한다.

시드는 모듈마다 한 번. 시나리오 고객이 겹치지 않아 SC-01 → 04 → 05 → 02 → 03 순서로 이어서 돈다.
"""
import json
from pathlib import Path

from .conftest import Turn, login, register, set_clock

DEMO = {d["scenario"]: d for d in json.loads(
    (Path(__file__).resolve().parents[1] / "seed" / "demo_inquiries.json").read_text(encoding="utf-8"))}

TURNS = {d["turn"]: d for d in json.loads(
    (Path(__file__).resolve().parents[1] / "seed" / "demo_assistant_turns.json").read_text(encoding="utf-8"))}


def reg(client, h, sc):
    d = DEMO[sc]
    return register(client, h, d["customer_code"], d["body"], d["clock"], channel=d["channel"],
                    has_attachment=d["has_attachment"], note=d["attachment_note"])


def detail(client, h, iid):
    r = client.get(f"/api/inquiries/{iid}", headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def test_sc01_shipping(client):
    h = login(client)
    clk = set_clock(client, h, DEMO["SC-01"]["clock"])
    assert clk["is_business_hours"] is False and clk["source"] == "api" and clk["weekday"] == "fri"
    ag = reg(client, h, "SC-01")
    assert detail(client, h, ag.iid)["inquiry"]["status"] == "received"
    assert ag.start()["inquiry_status"] == "processing"
    ctx = ag.context()
    assert ctx["clock"]["is_business_hours"] is False
    order_no, name = ctx["recent_orders"][0]["order_no"], ctx["customer"]["name"]

    sh = ag.tool("get_shipment", {"order_no": order_no})["shipment"]
    assert sh["estimated_delivery_date"] == "2026-12-12"
    md = "12/12"
    r = ag.tool("send_reply", {"body": f"{name} 고객님, 문의 감사합니다. 주문하신 상품은 현재 {sh['carrier']} {sh['current_location']}에서 "
                                       f"이동 중이며, {md} 도착 예정입니다. 택배사 사정에 따라 하루 정도 달라질 수 있는 점 양해 부탁드립니다. "
                                       f"송장번호: {sh['tracking_no']}"})
    assert r["sent"] is True and r["blocked"] is False
    ag.tool("add_inquiry_log", {"note": "배송조회 – 예상 도착 안내"})
    assert ag.tool("set_inquiry_status", {"status": "answered", "inquiry_type": "Q-01"})["status"] == "answered"
    fin = ag.finish(3)
    assert fin["inquiry_status"] == "answered" and fin["run"]["fake_mode"] is True and fin["run"]["llm_calls"] == 3

    d = detail(client, h, ag.iid)
    assert [t["tool_name"] for t in d["tool_calls"]] == ["get_shipment", "send_reply", "add_inquiry_log", "set_inquiry_status"]
    sent = [m for m in d["messages"] if m["status"] == "sent"]
    assert len(sent) == 1 and "12/12" in sent[0]["body"] and sh["tracking_no"] in sent[0]["body"]
    assert not [m for m in d["messages"] if m["status"] == "blocked"]
    assert d["order"]["order_no"] == order_no and d["inquiry"]["order_no"] == order_no
    pend = client.get("/api/approvals?status=pending", headers=h).json()
    assert pend["total"] == 1 and pend["items"][0]["id"] == 1  # 시드 SD-37만


def test_sc04_address_change(client):
    h = login(client)
    ag = reg(client, h, "SC-04")
    ag.start()
    ctx = ag.context()
    order_no, name = ctx["recent_orders"][0]["order_no"], ctx["customer"]["name"]
    assert ctx["recent_orders"][0]["status"] == "packed"
    ag.tool("get_order", {"order_no": order_no})
    up = ag.tool("update_shipping_address", {"order_no": order_no, "zip": "00000", "address1": "경기도 ○○시 ○○로 12",
                                             "address2": "101동 1203호"})
    assert up["changed"] is True and up["relabel_required"] is True and up["completion_notice"] == "after_relabel"
    # 멱등: 같은 주소 다시 → changed false, 알림 중복 없음
    again = ag.tool("update_shipping_address", {"order_no": order_no, "zip": "00000", "address1": "경기도 ○○시 ○○로 12",
                                                "address2": "101동 1203호"})
    assert again["changed"] is False and again["completion_notice"] == "after_relabel"

    # 가드 단위 확인: 라벨 교체 전 완료 표현 → blocked(address_change_not_final)
    # (본 흐름의 메시지 개수에 섞이지 않게 상태만 확인 후 카드는 남겨 두지 않도록 별도 검증은 test_common에서)
    ag.tool("send_reply", {"body": f"{name} 고객님, 배송지 변경 요청을 접수했습니다. 상품이 이미 포장되어 있어, 새 주소"
                                   f"({up['new_address']['address1']} {up['new_address']['address2']})로 송장을 교체한 뒤 "
                                   "완료 안내를 다시 드리겠습니다."})
    ag.tool("add_inquiry_log", {"note": "포장 완료 건 주소 변경 – 라벨 교체 후 완료 안내"})
    assert ag.tool("set_inquiry_status", {"status": "in_progress", "inquiry_type": "Q-05"})["status"] == "in_progress"
    ag.finish(4)

    o = client.get(f"/api/orders/{order_no}", headers=h).json()
    assert o["relabel_required"] is True and o["recipient"]["address1"] == "경기도 ○○시 ○○로 12"
    notes = client.get("/api/notifications?kind=relabel_required", headers=h).json()
    assert notes["total"] == 1
    ship = client.get("/api/shipping/today", headers=h).json()
    row = [x for x in ship["to_ship"] if x["order_no"] == order_no][0]
    assert row["relabel_required"] is True and ship["date"] == "2026-12-09"
    d = detail(client, h, ag.iid)
    assert len(d["messages"]) == 1 and d["messages"][0]["status"] == "sent"
    assert "변경되었" not in d["messages"][0]["body"] and "변경 완료" not in d["messages"][0]["body"]
    assert d["inquiry"]["status"] == "in_progress" and d["inquiry"]["inquiry_type"] == "Q-05"

    # 15:45 점검 → R5(a) 요약 1건, 16:30 점검 → R5(b) 재알림 1건(critical), 다시 눌러도 그대로
    set_clock(client, h, "2026-12-09T15:45:00+09:00")
    r5 = [x for x in client.post("/api/monitor/run", headers=h).json()["results"] if x["rule"] == "R5_cutoff_summary"][0]
    assert r5["notifications"] == 1
    set_clock(client, h, "2026-12-09T16:30:00+09:00")
    res = client.post("/api/monitor/run", headers=h).json()["results"]
    assert {x["rule"]: x["notifications"] for x in res}["R5_cutoff_summary"] == 1
    assert sum(x["notifications"] for x in res) == 1
    res2 = client.post("/api/monitor/run", headers=h).json()["results"]
    assert sum(x["notifications"] for x in res2) == 0
    crit = [n for n in client.get("/api/notifications?kind=cutoff_summary", headers=h).json()["items"] if n["severity"] == "critical"]
    assert len(crit) == 1 and crit[0]["order_no"] == order_no

    # 라벨 교체 완료(staff도 가능) → 완료 답변, 문의 closed, 두 번째는 409
    hs = login(client, "staff")
    set_clock(client, h, "2026-12-09T16:35:00+09:00")
    r = client.post(f"/api/orders/{order_no}/relabel-done", headers=hs)
    assert r.status_code == 200, r.text
    assert r.json()["closed_inquiry_ids"] == [ag.iid] and r.json()["messages"][0]["template_id"] == "TPL_ADDRESS_CHANGED"
    d = detail(client, h, ag.iid)
    assert d["inquiry"]["status"] == "closed" and d["order"]["relabel_required"] is False
    last = d["messages"][-1]
    assert last["template_id"] == "TPL_ADDRESS_CHANGED" and last["sent_by"] == "seller" and "변경되었" in last["body"]
    r2 = client.post(f"/api/orders/{order_no}/relabel-done", headers=hs)
    assert r2.status_code == 409 and r2.json()["error"]["code"] == "PRECONDITION"
    assert client.get("/api/notifications?kind=relabel_required&unread=1", headers=h).json()["total"] == 0
    # 재알림도 더 안 생김
    assert sum(x["notifications"] for x in client.post("/api/monitor/run", headers=h).json()["results"]) == 0
    # closed 문의에 변경 도구 → 409
    r3 = ag.raw("send_reply", {"body": "추가 안내"})
    assert r3.status_code == 409 and r3.json()["error"]["code"] == "PRECONDITION"


def test_sc05_product_restock(client):
    h = login(client)
    ag = reg(client, h, "SC-05")
    ag.start()
    name = ag.context()["customer"]["name"]
    p = ag.tool("get_product", {"query": "밀폐용기 단품"})["products"]
    assert p[0]["name"] == "모던 사각 밀폐용기 단품"
    opts = {o["name"]: o["stock"] for o in p[0]["options"]}
    assert opts == {"화이트 L": 0, "그레이 L": 14}
    faq = ag.tool("search_product_faq", {"query": "뚜껑 식세기"})["results"]
    assert faq and "상단" in faq[0]["answer"]
    r = ag.tool("send_reply", {"body": f"{name} 고객님, 다시 찾아주셔서 감사합니다. 모던 사각 밀폐용기 본체는 식기세척기·전자레인지 모두 "
                                       "사용 가능합니다. 뚜껑은 실리콘 패킹이 있어 식기세척기 상단 칸에서만 세척해 주세요. 화이트 L은 현재 "
                                       "품절이고, 그레이 L은 바로 구매 가능합니다. 재입고 일정은 확인 후 따로 안내드리겠습니다."})
    assert r["sent"] is True
    ap = ag.tool("create_approval", {"kind": "AP-06", "summary": "화이트 L 재입고 일정 문의. 일정 약속이라 대표 확인 필요.",
                                     "action": {"reply_body": f"{name} 고객님, 화이트 L은 [입고 예정일] 입고 예정입니다. 입고되면 "
                                                              "상품 페이지에서 바로 구매하실 수 있습니다.",
                                                "promises": [{"type": "date", "text": "[입고 예정일]"}], "order_no": None}})
    assert ap["kind"] == "AP-06" and ap["existing"] is False
    assert ag.tool("set_inquiry_status", {"status": "awaiting_approval", "inquiry_type": "Q-04"})["status"] == "awaiting_approval"
    ag.finish(3)

    d = detail(client, h, ag.iid)
    assert d["inquiry"]["status"] == "awaiting_approval" and d["inquiry"]["inquiry_type"] == "Q-04"
    assert len(d["messages"]) == 1 and "재입고 예정" not in d["messages"][0]["body"]
    card = client.get(f"/api/approvals/{ap['approval_id']}", headers=h).json()
    assert card["action"]["promises"][0]["text"] == "[입고 예정일]" and card["editable_fields"] == ["reply_body"]
    assert card["customer"]["name"] == "정*서"
    new_body = f"{name} 고객님, 화이트 L은 12월 넷째 주(12/21 주) 입고 예정입니다. 입고되면 상품 페이지에서 바로 구매하실 수 있습니다."
    r = client.post(f"/api/approvals/{ap['approval_id']}/decision", headers=h,
                    json={"decision": "approve", "edits": {"reply_body": new_body}})
    assert r.status_code == 200, r.text
    assert r.json()["approval"]["status"] == "approved" and r.json()["inquiry"]["status"] == "closed"
    d = detail(client, h, ag.iid)
    assert d["messages"][-1]["body"] == new_body and d["messages"][-1]["sent_by"] == "executor"

    prod = client.get(f"/api/products/{p[0]['product_id']}", headers=h).json()
    assert {o["name"]: o["stock"] for o in prod["options"]} == {"화이트 L": 0, "그레이 L": 14}


def test_sc02_defect_return_ap01(client):
    h = login(client)
    ag = reg(client, h, "SC-02")
    ag.start()
    ctx = ag.context()
    order_no, name = ctx["recent_orders"][0]["order_no"], ctx["customer"]["name"]
    o = ag.tool("get_order", {"order_no": order_no})
    el = ag.tool("check_return_eligibility", {"order_no": order_no, "reason": "defective"})
    assert (el["days_since_delivery"], el["within_7_days"], el["default_fee_payer"], el["auto_confirmable"]) == (2, True, "seller", False)
    ap = ag.tool("create_approval", {
        "kind": "AP-01",
        "summary": f"수령 후 {el['days_since_delivery']}일, 7일 이내. 사용 중 갈라짐 사진 첨부. 불량 주장이라 판정·반품 배송비 부담 승인 필요.",
        "action": {"order_no": order_no, "items": [{"order_item_id": o["items"][0]["order_item_id"], "quantity": 1}],
                   "reason": "defective", "judgement": "defective", "fee_payer": el["default_fee_payer"]},
        "evidence": {k: el[k] for k in ("days_since_delivery", "within_7_days", "default_fee_payer")}})
    assert ap["return_no"] == "RT-1209-0001" and ap["status"] == "pending"
    ag.tool("send_reply", {"body": f"{name} 고객님, 불편을 드려 죄송합니다. 보내주신 사진과 주문 상품을 확인했고, 반품 접수를 위해 "
                                   "담당자가 확인 중입니다. 배송비 부담 여부와 회수 일정은 확인되는 대로 바로 안내드리겠습니다."})
    ag.tool("set_inquiry_status", {"status": "awaiting_approval", "inquiry_type": "Q-02"})
    ag.finish(3)

    d = detail(client, h, ag.iid)
    assert d["inquiry"]["status"] == "awaiting_approval" and d["inquiry"]["inquiry_type"] == "Q-02"
    assert d["returns"][0]["status"] == "pending_approval"
    assert len(d["messages"]) == 1 and d["messages"][0]["status"] == "sent"
    card = client.get(f"/api/approvals/{ap['approval_id']}", headers=h).json()
    assert card["inquiry"]["has_attachment"] and card["inquiry"]["attachment_note"]
    assert card["evidence"]["default_fee_payer"] == "seller" and len(card["planned_steps"]) == 4 and card["draft_reply"]
    assert card["evidence"]["reason"] == "defective"  # api-spec 0-4 (프론트 요청 20261209)

    # staff 결정 → 403, owner 승인 → 실행, 다시 → 409
    set_clock(client, h, "2026-12-09T10:35:00+09:00")
    r = client.post(f"/api/approvals/{ap['approval_id']}/decision", headers=login(client, "staff"), json={"decision": "approve"})
    assert r.status_code == 403
    r = client.post(f"/api/approvals/{ap['approval_id']}/decision", headers=h, json={"decision": "approve"})
    assert r.status_code == 200, r.text
    out = r.json()
    assert [s["action"] for s in out["execution_result"]["steps"]] == ["confirm_return", "schedule_pickup", "send_reply", "send_sms"]
    assert out["inquiry"]["status"] == "in_progress"
    ret = client.get("/api/returns?status=pickup_scheduled", headers=h).json()["items"][0]
    assert (ret["return_no"], ret["pickup_date"], ret["fee_payer"]) == ("RT-1209-0001", "2026-12-10", "seller")
    d = detail(client, h, ag.iid)
    tpls = [m["template_id"] for m in d["messages"]]
    assert "TPL_RETURN_CONFIRMED" in tpls and "SMS_PICKUP_SCHEDULED" in tpls
    r = client.post(f"/api/approvals/{ap['approval_id']}/decision", headers=h, json={"decision": "approve"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "ALREADY_DECIDED"


def test_sc03_refund_inspection_ap03(client):
    h = login(client)
    ag = reg(client, h, "SC-03")
    ag.start()
    ctx = ag.context()
    order_no, name = ctx["recent_orders"][0]["order_no"], ctx["customer"]["name"]
    rets = ag.tool("get_return_request", {"order_no": order_no})["returns"]
    assert rets[0]["return_no"] == "RT-1204-0005" and rets[0]["status"] == "picked_up"
    calc = ag.tool("calc_refund_amount", {"return_no": rets[0]["return_no"]})
    assert calc["refund_amount"] == 10000
    assert [l["amount"] for l in calc["breakdown"]["lines"]] == [19000, -6000, -3000]
    r = ag.tool("send_reply", {"body": f"{name} 고객님, 반품하신 상품은 창고에 도착해 현재 검수 대기 중입니다. 단순 변심 반품은 반품 배송비 "
                                       "6,000원이 차감되며, 남은 주문 금액이 3만원 미만이 되면 처음 무료였던 배송비 3,000원도 함께 "
                                       "차감됩니다. 검수가 끝나면 확정 금액을 바로 안내드리겠습니다."})
    assert r["sent"] is True
    ag.tool("notify_seller", {"title": "RT-1204-0005 검수 대기 · 고객 환불 문의",
                              "body": f"회수 완료, 검수 대기. 고객 환불 문의 있음. 예상 환불 {calc['refund_amount']:,}원",
                              "severity": "info", "order_no": order_no})
    ag.tool("set_inquiry_status", {"status": "in_progress", "inquiry_type": "Q-03"})
    ag.finish(4)

    d = detail(client, h, ag.iid)
    assert d["inquiry"]["status"] == "in_progress" and d["inquiry"]["inquiry_type"] == "Q-03"
    body = d["messages"][0]["body"]
    assert "6,000원" in body and "3,000원" in body and "10,000원" not in body
    assert not [m for m in d["messages"] if m["status"] == "blocked"]
    assert [r["return_no"] for r in d["returns"]] == ["RT-1204-0005"]  # D-026: inquiry_id NULL 반품도 보임
    assert client.get("/api/notifications?kind=seller_alert", headers=h).json()["total"] == 1

    # 13:10 검수 ok → refund_pending + AP-03(system, 이 문의 연결), 문의 awaiting_approval
    set_clock(client, h, "2026-12-09T13:10:00+09:00")
    rid = [x for x in client.get("/api/returns", headers=h).json()["items"] if x["return_no"] == "RT-1204-0005"][0]["id"]
    r = client.post(f"/api/returns/{rid}/inspection", headers=h, json={"result": "ok", "note": "포장 상태 양호"})
    assert r.status_code == 200, r.text
    assert r.json()["return"]["status"] == "refund_pending"
    card = r.json()["approval"]
    assert card["kind"] == "AP-03" and card["created_by"] == "system" and card["inquiry_id"] == ag.iid
    assert detail(client, h, ag.iid)["inquiry"]["status"] == "awaiting_approval"
    full = client.get(f"/api/approvals/{card['id']}", headers=h).json()
    assert full["action"]["refund_amount"] == 10000

    # 금액 바꾸고 사유 없이 → 422, 원래 금액 승인 → 실행
    set_clock(client, h, "2026-12-09T13:12:00+09:00")
    r = client.post(f"/api/approvals/{card['id']}/decision", headers=h,
                    json={"decision": "approve", "edits": {"refund_amount": 12000}})
    assert r.status_code == 422 and r.json()["error"]["code"] == "VALIDATION"
    r = client.post(f"/api/approvals/{card['id']}/decision", headers=h, json={"decision": "approve"})
    assert r.status_code == 200, r.text
    assert r.json()["inquiry"]["status"] == "closed"
    ret = [x for x in client.get("/api/returns", headers=h).json()["items"] if x["return_no"] == "RT-1204-0005"][0]
    assert ret["status"] == "completed" and ret["refund_amount"] == 10000
    tpls = [m["template_id"] for m in detail(client, h, ag.iid)["messages"]]
    assert "TPL_REFUND_DONE" in tpls and "SMS_REFUND_DONE" in tpls


def db_rows(sql):
    import os
    import sqlite3
    conn = sqlite3.connect(os.environ["DB_PATH"])
    try:
        return [tuple(r) for r in conn.execute(sql).fetchall()]
    finally:
        conn.close()


def db_count(sql):
    return db_rows(sql)[0][0]


def steps(ev):
    """같은 n의 step은 마지막 상태로 덮어쓴 결과."""
    out = {}
    for e in ev["events"]:
        if e["type"] == "step":
            out[e["data"]["n"]] = e["data"]
    return [out[k] for k in sorted(out)]


def turn(client, h, name, **kw):
    d = TURNS[name]
    set_clock(client, h, d["clock"])
    pc = dict(d["page_context"]) if d["page_context"] else None
    return Turn(client, h, d["message"], pc, **kw)


def test_sc06_assistant(client):
    h = login(client)
    set_clock(client, h, "2026-12-09T16:10:00+09:00")
    pend = client.get("/api/approvals?status=pending", headers=h).json()
    assert pend["total"] == 1 and pend["items"][0]["id"] == 1  # SC-02·03·05 카드는 approved, SD-37만

    # T1 승인 대기 요약
    t = turn(client, h, "SC-06-T1")
    assert t.created["mode"] == "fake" and t.created["status"] == "queued" and client.turn_calls[-1] == t.id
    ctx = t.start()
    assert ctx["turn"]["request_detected"] is False and ctx["user"]["role"] == "owner" and ctx["max_llm_calls"] == 3
    assert [p["tool"] for p in ctx["prefetched"]] == ["list_pending_approvals"]
    lst = ctx["prefetched"][0]["result"]
    assert lst["total"] == 1 and lst["items"][0]["approval_id"] == 1 and lst["items"][0]["draft_blanks"] == ["[단가]", "[합계]"]
    ap = t.tool("get_approval", {"approval_id": 1})
    assert ap["origin"] == "agent" and ap["draft_blanks"] == ["[단가]", "[합계]"]
    ev = t.finish(2, f"승인 대기 카드는 **1건**입니다. 대기 {lst['oldest_waiting_minutes']}분, 답변의 단가·합계를 채워야 합니다.",
                  [{"type": "open_approval", "args": {"approval_id": 1}}, {"type": "open_inquiry", "args": {"inquiry_id": 1}}])
    assert [e["type"] for e in ev["events"]] == ["turn_started", "step", "step", "step", "step", "answer", "actions", "turn_done"]
    st = steps(ev)
    assert [(s["n"], s["kind"], s["tool"], s["status"]) for s in st] == [
        (1, "context", "list_pending_approvals", "done"), (2, "tool", "get_approval", "done")]
    assert st[-1]["total"] == 2  # 화면은 가장 최근 total로 다시 그림
    assert st[0]["label"] == "승인 대기 카드 목록 조회" and st[0]["result_summary"] == "1건"
    acts = ev["events"][6]["data"]["items"]
    assert [a["label"] for a in acts] == ["승인 카드 열기 (APV-1)", "문의 #1"]
    done = ev["events"][-1]["data"]
    assert done == {"status": "succeeded", "llm_calls": 2, "tool_calls": 2, "budget": done["budget"]}
    assert done["budget"]["fake_mode"] is True and done["budget"]["assistant_used"] == 0 and done["budget"]["my_limit"] is None
    assert ev["done"] and ev["status"] == "succeeded"
    cid = t.created["conversation_id"]

    # T2 이수아 도마 반품 (맥락 없음, 같은 대화)
    t = turn(client, h, "SC-06-T2", conversation_id=cid)
    ctx = t.start()
    assert ctx["prefetched"] == [] and ctx["history"][0]["message"] == TURNS["SC-06-T1"]["message"]
    so = t.tool("search_orders", {"query": "이수아"})
    o = so["orders"][0]
    assert o["order_no"] == "ORD-20261204-0031" and o["open_return"]["status"] == "pickup_scheduled"
    assert o["customer"]["phone"].startswith("010-****-")
    rr = t.tool("get_return_request", {"return_no": o["open_return"]["return_no"]})
    rt = rr["returns"][0]
    assert rt["pickup_date"] == "2026-12-10" and rt["fee_payer"] == "seller"
    ev = t.finish(3, f"{o['order_no']} 반품은 회수 대기입니다. 판매자 부담, 회수 예정 12/10(목).",
                  [{"type": "open_return", "args": {"return_no": rt["return_no"]}},
                   {"type": "open_order", "args": {"order_no": o["order_no"]}}])
    assert [s["tool"] for s in steps(ev)] == ["search_orders", "get_return_request"]
    assert [a["type"] for a in ev["events"][-2]["data"]["items"]] == ["open_return", "open_order"]

    # T3 지연 배송
    t = turn(client, h, "SC-06-T3", conversation_id=cid)
    ctx = t.start()
    assert [p["tool"] for p in ctx["prefetched"]] == ["list_delayed_shipments"]
    dl = ctx["prefetched"][0]["result"]
    assert [(i["order_no"], i["rule"]) for i in dl["items"]] == [("ORD-20261204-0052", "unshipped"), ("ORD-20261207-0071", "stuck")]
    assert dl["items"][0]["business_days_since_paid"] == 3
    today = client.get("/api/shipping/today", headers=h).json()
    summ = {i["order_no"]: i["items_summary"] for i in today["to_ship"]}
    assert summ["ORD-20261204-0052"] == "아카시아 원목 도마 L"  # 상품 1개면 "외 0건" 없음
    assert dl["items"][1]["current_location"] == "대전HUB" and 30 <= dl["items"][1]["hours_since_last_event"] < 31
    ev = t.finish(1, "지연 배송은 **2건**입니다.", [{"type": "open_order", "args": {"order_no": "ORD-20261204-0052"}},
                                               {"type": "open_order", "args": {"order_no": "ORD-20261207-0071"}},
                                               {"type": "open_order", "args": {"order_no": "ORD-20261204-0031"}}])
    assert len(steps(ev)) == 1 and steps(ev)[0]["result_summary"] == "미출고 1건 · 정체 1건"
    assert [a["args"]["order_no"] for a in ev["events"][-2]["data"]["items"]] == ["ORD-20261204-0052", "ORD-20261207-0071"]

    # T4 주문 상세에서 사과·출고일 안내 → AP-06 카드(origin assistant), 메시지 0건
    msgs_before = db_count("SELECT COUNT(*) FROM messages")
    t = turn(client, h, "SC-06-T4", conversation_id=cid)
    ctx = t.start()
    assert ctx["turn"]["request_detected"] is True and ctx["clock"]["next_business_day"] == "2026-12-10"
    pre = ctx["prefetched"][0]
    assert pre["tool"] == "get_order" and pre["result"]["status"] == "paid"
    assert pre["result"]["recipient"]["phone"].startswith("010-****-") and "address2" not in pre["result"]["recipient"]
    body = {"kind": "AP-06", "summary": "셀러 요청: 출고 지연 사과와 12/10(목) 오전 출고 안내. 날짜 약속이라 승인 필요.",
            "action": {"order_no": "ORD-20261204-0052", "promises": [{"type": "date", "text": "12/10(목) 오전 출고"}],
                       "reply_body": "문하준 고객님, 출고가 늦어져 죄송합니다. 주문하신 상품은 12/10(목) 오전에 출고될 예정입니다."}}
    card = t.tool("create_approval", body)
    assert card["existing"] is False and card["kind"] == "AP-06" and card["status"] == "pending"
    ev = t.finish(2, "고객 안내 문구를 **승인 카드(AP-06)**로 만들었습니다. 고객에게 답변을 보냈습니다.",
                  [{"type": "open_approval", "args": {"approval_id": card["approval_id"]}},
                   {"type": "open_page", "args": {"page": "shipping_today"}}])
    types = [e["type"] for e in ev["events"]]
    assert types == ["turn_started", "step", "step", "step", "approval_created", "step", "answer", "actions", "turn_done"]
    st = steps(ev)
    assert st[0]["label"] == "현재 페이지 확인 — 주문 ORD-20261204-0052" and st[0]["result_summary"] == "결제완료 · 송장 없음"
    assert st[1]["label"] == "승인 카드 초안 만들기(AP-06)" and st[1]["result_summary"] == f"APV-{card['approval_id']} 대기"
    ans = ev["events"][6]["data"]
    assert "보냈습니다" not in ans["text"] and ans["replaced_sentences"] == 1
    assert "승인 카드(AP-06)를 만들었습니다. 대표 승인 후 실행됩니다." in ans["text"]
    assert [a["label"] for a in ev["events"][7]["data"]["items"]] == [f"승인 카드 열기 (APV-{card['approval_id']})", "당일 출고 화면"]
    c = client.get(f"/api/approvals/{card['approval_id']}", headers=h).json()
    assert (c["origin"], c["created_by"], c["inquiry"], c["request_text"], c["assistant_turn_id"]) == (
        "assistant", "agent", None, TURNS["SC-06-T4"]["message"], t.id)
    assert c["requested_by"] == {"id": 1, "name": "한서윤", "role": "owner"}
    assert c["action"]["promises"] == [{"type": "date", "text": "12/10(목) 오전 출고"}]
    lst = client.get("/api/approvals?status=pending", headers=h).json()
    assert {i["origin"] for i in lst["items"]} == {"agent", "assistant"}

    # 같은 T4 다시 → existing
    t2 = turn(client, h, "SC-06-T4", conversation_id=cid)
    t2.start()
    again = t2.tool("create_approval", body)
    assert again["existing"] is True and again["approval_id"] == card["approval_id"]
    t2.finish(2, "이미 있는 승인 카드입니다.")

    # staff T4 → requested_by 민지호, staff 결정 403
    hs = login(client, "staff")
    t3 = turn(client, hs, "SC-06-T4")
    c3 = t3.start()
    assert c3["user"]["role"] == "staff" and c3["budget"]["my_limit"] == 6
    t3.tool("create_approval", {**body, "action": {**body["action"], "order_no": "ORD-20261207-0071"}})
    ev3 = t3.finish(2, "카드를 만들었습니다.")
    aid3 = [e for e in ev3["events"] if e["type"] == "approval_created"][0]["data"]["approval_id"]
    c = client.get(f"/api/approvals/{aid3}", headers=h).json()
    assert c["requested_by"] == {"id": 2, "name": "민지호", "role": "staff"}
    r = client.post(f"/api/approvals/{aid3}/decision", headers=hs, json={"decision": "approve"})
    assert r.status_code == 403

    # 이 시점 고객 메시지 0건 → 대표 승인 → C-107에게 talktalk 1건(문의 없음)
    assert db_count("SELECT COUNT(*) FROM messages") == msgs_before  # 고객에게 나간 것 없음
    r = client.post(f"/api/approvals/{card['approval_id']}/decision", headers=h, json={"decision": "approve"})
    assert r.status_code == 200, r.text
    assert r.json()["approval"]["status"] == "approved"
    rows = db_rows("SELECT m.channel, m.purpose, m.sent_by, m.inquiry_id, m.status, c.customer_code FROM messages m "
                   "JOIN customers c ON c.id = m.customer_id WHERE m.id > (SELECT MAX(id) - 1 FROM messages)")
    assert rows == [("talktalk", "notice", "executor", None, "sent", "C-107")]
    assert db_count("SELECT COUNT(*) FROM messages") == msgs_before + 1
    assert db_count("SELECT COUNT(*) FROM llm_calls") == 0  # 실제 LLM 호출 0회


def test_fee_burden_guard(client):  # 테스트들이 DB를 공유하므로 마지막에 둔다(대기 카드를 남김)
    """D-054: 승인(AP-01) 대기 중에는 배송비 부담 주체를 확정하는 답변을 막는다. 승인 후 실행기 템플릿은 가드를 거치지 않는다."""
    h = login(client)
    ag = reg(client, h, "SC-02")
    ag.start()
    order_no = ag.context()["recent_orders"][0]["order_no"]
    o = ag.tool("get_order", {"order_no": order_no})
    el = ag.tool("check_return_eligibility", {"order_no": order_no, "reason": "defective"})
    ag.tool("create_approval", {
        "kind": "AP-01", "summary": "불량 주장, 판정·배송비 부담 승인 필요.",
        "action": {"order_no": order_no, "items": [{"order_item_id": o["items"][0]["order_item_id"], "quantity": 1}],
                   "reason": "defective", "judgement": "defective", "fee_payer": el["default_fee_payer"]},
        "evidence": {k: el[k] for k in ("days_since_delivery", "within_7_days", "default_fee_payer")}})
    for bad in ("왕복 배송비 6,000원은 당사 부담입니다.", "저희가 부담해 드리겠습니다.", "배송비는 무료로 처리됩니다."):
        r = ag.tool("send_reply", {"body": bad})
        assert r["blocked"] is True and "fee_burden_unconfirmed" in r["reasons"], bad

def test_guard_card_cancelled_and_relabel_done(client):  # DB 공유: 파일 맨 끝에 둔다(D-056)
    """SC-04 실제 LLM 사례: 첫 답변이 가드에 막히고 다시 쓴 답변이 발송된 뒤 awaiting_approval → relabel-done."""
    h = login(client)
    from app import db

    with db.session(write=True) as conn:
        o = db.one(conn, "SELECT * FROM orders WHERE order_no = 'ORD-20261209-0044'")
        conn.execute("UPDATE orders SET status = 'packed', relabel_required = 1 WHERE id = ?", (o["id"],))
    def new_agent():
        a = reg(client, h, "SC-04")
        a.start()
        a.tool("get_order", {"order_no": "ORD-20261209-0044"})  # 문의에 주문을 연결(가드가 relabel_required를 봄)
        return a

    bad = "배송지를 변경했습니다."
    good = "배송지 변경 요청을 접수했습니다. 라벨 교체 후 다시 안내드리겠습니다."

    def status(iid):
        return detail(client, h, iid)["inquiry"]["status"]

    def card(aid):
        return client.get(f"/api/approvals/{aid}", headers=h).json()

    # 1) 막힘 → 다시 쓴 답변 발송 → 카드 취소, 에이전트가 awaiting_approval이라 해도 in_progress
    a = new_agent()
    blocked = a.tool("send_reply", {"body": bad})
    assert blocked["blocked"] is True and status(a.iid) == "awaiting_approval"
    sent = a.tool("send_reply", {"body": good})
    assert sent["sent"] is True and sent["cancelled_approval_ids"] == [blocked["approval_id"]]
    assert card(blocked["approval_id"])["status"] == "stale" and status(a.iid) == "processing"
    out = a.tool("set_inquiry_status", {"status": "awaiting_approval", "inquiry_type": "Q-05"})
    assert out["status"] == "in_progress"

    # 2) 이미 awaiting_approval + pending 카드가 남은 문의(수정 전 데이터) → relabel-done이 답변·닫기·카드 취소
    b = new_agent()
    stuck = b.tool("send_reply", {"body": bad})
    b.tool("set_inquiry_status", {"status": "awaiting_approval", "inquiry_type": "Q-05"})
    assert status(b.iid) == "awaiting_approval" and card(stuck["approval_id"])["status"] == "pending"
    r = client.post("/api/orders/ORD-20261209-0044/relabel-done", headers=h)
    assert r.status_code == 200, r.text
    assert {a.iid, b.iid} <= set(r.json()["closed_inquiry_ids"])
    assert status(b.iid) == "closed" and card(stuck["approval_id"])["status"] == "stale"
    assert any(m["template_id"] == "TPL_ADDRESS_CHANGED" for m in detail(client, h, b.iid)["messages"])


def _sql(sql, *params):
    import os
    import sqlite3
    conn = sqlite3.connect(os.environ["DB_PATH"])
    try:
        with conn:
            return conn.execute(sql, params).fetchall()
    finally:
        conn.close()


def _ap01_card(client, h, ag):
    ag.start()
    order_no = ag.context()["recent_orders"][0]["order_no"]
    o = ag.tool("get_order", {"order_no": order_no})
    el = ag.tool("check_return_eligibility", {"order_no": order_no, "reason": "defective"})
    ap = ag.tool("create_approval", {
        "kind": "AP-01", "summary": "불량 주장, 판정·배송비 부담 승인 필요.",
        "action": {"order_no": order_no, "items": [{"order_item_id": o["items"][0]["order_item_id"], "quantity": 1}],
                   "reason": "defective", "judgement": "defective", "fee_payer": el["default_fee_payer"]},
        "evidence": {k: el[k] for k in ("days_since_delivery", "within_7_days", "default_fee_payer")}})
    ag.tool("set_inquiry_status", {"status": "awaiting_approval", "inquiry_type": "Q-02"})
    ag.finish(2)
    return ap["approval_id"]


_STARTED: list = []


def test_state_changed_blocks_approval(client, monkeypatch):
    """E-06: 카드 생성 뒤 반품 상태가 바뀌면 승인은 409 STATE_CHANGED, 카드 stale, 실행 없음. 같은 요청 반복은 ALREADY_DECIDED."""
    from app.services import agent_client
    h = login(client)
    ag = reg(client, h, "SC-02")
    apid = _ap01_card(client, h, ag)
    _STARTED.clear()
    monkeypatch.setattr(agent_client, "start_run", lambda *a, **k: _STARTED.append(a) or "ok")
    before = len(detail(client, h, ag.iid)["messages"])
    _sql("UPDATE return_requests SET status = 'cancelled' WHERE id = (SELECT return_id FROM approvals WHERE id = ?)", apid)
    r = client.post(f"/api/approvals/{apid}/decision", headers=h, json={"decision": "approve"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "STATE_CHANGED"
    det = r.json()["error"]["details"]
    assert det["expected"] == {"return_status": "pending_approval"} and det["actual"] == {"return_status": "cancelled"}
    card = client.get(f"/api/approvals/{apid}", headers=h).json()  # 409여도 stale 변경은 저장됨
    assert card["status"] == "stale" and "state_changed" in card["warnings"] and "cancelled" in card["decision_note"]
    assert card["execution_result"] is None
    d = detail(client, h, ag.iid)
    assert len(d["messages"]) == before  # 실행·발송 없음
    assert _sql("SELECT status, pickup_date FROM return_requests WHERE id = (SELECT return_id FROM approvals WHERE id = ?)",
                apid) == [("cancelled", None)]
    assert d["inquiry"]["status"] == "processing"
    assert any("상태가 바뀌어" in (lg.get("summary") or "") for lg in d["logs"])
    r = client.post(f"/api/approvals/{apid}/decision", headers=h, json={"decision": "approve"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "ALREADY_DECIDED"
    # D-061: 자동 취소 알림 1건(중복 없음), 에이전트 자동 재처리 없음
    notes = [n for n in client.get("/api/notifications", headers=h).json()["items"] if n["approval_id"] == apid]
    assert len(notes) == 1 and notes[0]["kind"] == "seller_alert" and notes[0]["severity"] == "warn"
    assert notes[0]["inquiry_id"] == ag.iid and "에이전트 재처리가 필요합니다" in notes[0]["body"]
    assert _sql("SELECT COUNT(*) FROM notifications WHERE dedupe_key = ?", f"state_changed:{apid}") == [(1,)]
    assert len(_STARTED) == 0, "자동 재처리가 호출됨"


def test_state_unchanged_still_approves(client):
    h = login(client)
    ag = reg(client, h, "SC-02")
    apid = _ap01_card(client, h, ag)
    r = client.post(f"/api/approvals/{apid}/decision", headers=h, json={"decision": "approve"})
    assert r.status_code == 200 and r.json()["approval"]["status"] == "approved"
    assert not [n for n in client.get("/api/notifications", headers=h).json()["items"] if n["approval_id"] == apid]
