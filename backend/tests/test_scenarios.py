"""1차-범위 7장 SC-01~05 중 backend 몫. 에이전트 도구 경로를 직접 불러 가짜 LLM 흐름을 재현한다.

시드는 모듈마다 한 번. 시나리오 고객이 겹치지 않아 SC-01 → 04 → 05 → 02 → 03 순서로 이어서 돈다.
"""
import json
from pathlib import Path

from .conftest import login, register, set_clock

DEMO = {d["scenario"]: d for d in json.loads(
    (Path(__file__).resolve().parents[1] / "seed" / "demo_inquiries.json").read_text(encoding="utf-8"))}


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
    assert client.get("/api/approvals?status=pending", headers=h).json()["total"] == 0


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
