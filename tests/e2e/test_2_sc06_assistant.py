"""SC-06 셀러 비서(A-04) E2E — 1차-범위 7장 SC-06, 5-4(가짜 LLM 고정 순서), api-spec 4-2.

A-04는 아직 구현 전이다(요청서 docs/handoff/20261209-메인-to-백엔드-A04셀러비서.md, ...-to-MCP-A04셀러비서.md).
backend에 `POST /api/assistant/turns`가 없거나 SC-06 배경 시드(C-106~C-108, SD-36·37)가 없으면 이유를 표시하고 skip.
구현 커밋 뒤 같은 명령으로 다시 돌린다. SC-01~05 다음 상태를 이어서 쓰고, 시계는 12/09 16:10.

자동화하지 않은 7장 항목: `ASSISTANT_DAILY_LIMIT=0` 재시작 → rule 모드(서버 재기동 필요, 검수-보고에 수동 항목으로 둠).
"""
from __future__ import annotations

import json
import re
import time

import httpx
import pytest

from conftest import ROOT

MSG = {
    "T1": "오늘 승인 대기 요약해줘",
    "T2": "이수아 고객 도마 반품 어디까지 됐어?",
    "T3": "지연 배송 있는지 봐줘",
    "T4": "이 고객한테 출고 늦어서 죄송하다고, 내일 오전에 출고한다고 답 보내줘",
}
T4_PAGE = {"page": "order_detail", "order_no": "ORD-20261204-0052", "inquiry_id": None, "approval_id": None,
           "return_no": None, "product_id": None}
DONE_WORDS = ("보냈습니다", "보내드렸", "발송했습니다", "발송해 드렸", "처리했습니다", "접수했습니다")

_turns_file = ROOT / "backend" / "seed" / "demo_assistant_turns.json"
if _turns_file.exists():  # seed가 만든 데모 문장이 있으면 그걸 쓴다(원문과 같아야 함)
    for t in json.loads(_turns_file.read_text(encoding="utf-8")):
        MSG[t["turn"].split("-")[-1]] = t["message"]


@pytest.fixture(scope="module")
def a04(stack):
    paths = stack.owner.get("/openapi.json").json().get("paths", {})
    if "/api/assistant/turns" not in paths:
        pytest.skip("A-04 미구현: backend에 POST /api/assistant/turns 없음 (요청서 20261209-메인-to-백엔드-A04셀러비서.md)")
    if not {"C-106", "C-107", "C-108"} <= set(stack.customers):
        pytest.skip("SC-06 배경 시드(C-106~C-108, SD-36·37) 없음 (백엔드 seed 담당)")
    stack.set_clock("2026-12-09T16:10:00+09:00")
    return {"owner_conv": None, "staff_conv": None, "approval_id": None, "t3_turn_id": None}


def turn(client: httpx.Client, state: dict, conv_key: str, message: str, page_context=None, timeout=60.0) -> dict:
    r = client.post("/api/assistant/turns", json={"message": message, "page_context": page_context,
                                                  "conversation_id": state[conv_key]})
    assert r.status_code == 202, r.text
    t = r.json()
    state[conv_key] = t["conversation_id"]
    assert t["mode"] == "fake", t
    events, after, end = [], 0, time.monotonic() + timeout
    while time.monotonic() < end:
        e = client.get(f"/api/assistant/turns/{t['turn_id']}/events", params={"after": after}).json()
        events += e["events"]
        after = e["next_after"]
        if e["done"]:
            break
        time.sleep(0.5)
    else:
        raise AssertionError(f"턴 시간 초과: {events}")
    by = lambda typ: [x["data"] for x in events if x["type"] == typ]  # noqa: E731
    assert events[0]["type"] == "turn_started" and events[-1]["type"] == "turn_done", [x["type"] for x in events]
    done = by("turn_done")[-1]
    assert done["status"] == "succeeded", events
    assert done["budget"]["fake_mode"] is True and done["budget"]["assistant_used"] == 0  # 실제 LLM 0회
    steps: list[dict] = []
    for s in by("step"):
        if steps and steps[-1]["n"] == s["n"]:
            steps[-1] = s
        else:
            steps.append(s)
    assert all(s["status"] == "done" for s in steps), steps
    return {"turn_id": t["turn_id"], "events": events, "steps": [s["tool"] for s in steps], "kinds": [s["kind"] for s in steps],
            "answer": (by("answer") or [{}])[-1].get("text", ""), "actions": (by("actions") or [{}])[-1].get("items", []),
            "approvals": by("approval_created"), "done": done}


def action_set(out: dict) -> list[tuple]:
    return [(a["type"], json.dumps(a["args"], sort_keys=True)) for a in out["actions"]]


def messages_count(stack) -> int:
    with stack.db() as c:
        return c.execute("SELECT COUNT(*) FROM messages").fetchone()[0]


def test_sc06_precondition_only_seed_card_pending(stack, a04):
    items = stack.owner.get("/api/approvals", params={"status": "pending"}).json()["items"]
    assert [x["id"] for x in items] == [1], f"SC-01~05 뒤 대기 카드는 SD-37(id 1) 1장이어야 함: {[(x['id'], x['kind']) for x in items]}"


def test_sc06_t1_pending_summary(stack, a04):
    out = turn(stack.owner, a04, "owner_conv", MSG["T1"])
    assert out["steps"] == ["list_pending_approvals", "get_approval"] and out["kinds"] == ["context", "tool"]
    assert out["done"]["llm_calls"] == 2
    a = out["answer"]
    assert "1건" in a and re.search(r"6시간 \d+분", a) and "단가" in a and "합계" in a, a
    assert ("open_approval", json.dumps({"approval_id": 1})) in action_set(out)
    assert ("open_inquiry", json.dumps({"inquiry_id": 1})) in action_set(out)
    # 새로고침 뒤 after=0으로 같은 이벤트 전체를 다시 받음
    again = stack.owner.get(f"/api/assistant/turns/{out['turn_id']}/events", params={"after": 0}).json()
    assert [e["seq"] for e in again["events"]] == [e["seq"] for e in out["events"]]


def test_sc06_t2_return_progress(stack, a04):
    out = turn(stack.owner, a04, "owner_conv", MSG["T2"])
    assert out["steps"] == ["search_orders", "get_return_request"]
    assert out["done"]["llm_calls"] == 3
    a = out["answer"]
    for w in ("ORD-20261204-0031", "회수 대기", "판매자", "12/10(목)"):
        assert w in a, (w, a)
    ret = [x for x in stack.owner.get("/api/returns", params={"status": "pickup_scheduled"}).json()["items"]
           if x.get("order_no") in (None, "ORD-20261204-0031")]
    assert ret and ret[0]["pickup_date"] == "2026-12-10"
    assert {t for t, _ in action_set(out)} == {"open_return", "open_order"}


def test_sc06_t3_delayed_shipments(stack, a04):
    out = turn(stack.owner, a04, "owner_conv", MSG["T3"])
    a04["t3_turn_id"] = out["turn_id"]
    assert out["steps"] == ["list_delayed_shipments"] and out["kinds"] == ["context"]
    assert out["done"]["llm_calls"] == 1
    a = out["answer"]
    assert "ORD-20261204-0052" in a and "ORD-20261207-0071" in a and "3영업일" in a and "대전HUB" in a, a
    assert "ORD-20261209-0044" not in a  # SC-04 주문은 지연 아님
    assert sorted(action_set(out)) == sorted([("open_order", json.dumps({"order_no": "ORD-20261204-0052"})),
                                              ("open_order", json.dumps({"order_no": "ORD-20261207-0071"}))])


def test_sc06_t4_card_draft_only(stack, a04):
    before = messages_count(stack)
    out = turn(stack.owner, a04, "owner_conv", MSG["T4"], page_context=T4_PAGE)
    assert out["steps"] == ["get_order", "create_approval"] and out["kinds"] == ["context", "tool"]
    assert out["done"]["llm_calls"] == 2
    assert len(out["approvals"]) == 1 and out["approvals"][0]["kind"] == "AP-06" and out["approvals"][0]["existing"] is False
    aid = out["approvals"][0]["approval_id"]
    a04["approval_id"] = aid
    card = stack.owner.get(f"/api/approvals/{aid}").json()
    assert card["status"] == "pending" and card["origin"] == "assistant" and card["created_by"] == "agent"
    assert card["requested_by"]["name"] == "한서윤" and card["requested_by"]["role"] == "owner"
    assert card["request_text"] == MSG["T4"]
    assert card.get("inquiry_id") is None and not card.get("inquiry")
    assert card["action"]["order_no"] == "ORD-20261204-0052"
    assert {"type": "date", "text": "12/10(목) 오전 출고"} in card["action"]["promises"]
    assert messages_count(stack) == before  # 승인 전 고객 메시지 0건
    assert not any(w in out["answer"] for w in DONE_WORDS), out["answer"]
    assert sorted(action_set(out)) == sorted([("open_approval", json.dumps({"approval_id": aid})),
                                              ("open_page", json.dumps({"page": "shipping_today"}))])


def test_sc06_t4_repeat_is_idempotent(stack, a04):
    out = turn(stack.owner, a04, "owner_conv", MSG["T4"], page_context=T4_PAGE)
    assert len(out["approvals"]) == 1 and out["approvals"][0]["existing"] is True
    assert out["approvals"][0]["approval_id"] == a04["approval_id"]


def test_sc06_unit_turn_scope_guards(stack, a04):
    """턴 범위 도구 경로 확인.

    api-spec 6-1 순서: 턴이 `running`이 아니면 먼저 409 PRECONDITION. 끝난 턴(T3)으로는 NOT_REQUESTED까지 가지 않으므로
    여기서는 "끝난 턴으로 카드·발송 불가"와 T3 `request_detected=0`만 본다. running 턴의 403 NOT_REQUESTED는
    backend/tests/test_assistant.py가 확인한다(가짜 LLM은 요청 표현 없는 턴에서 create_approval을 부르지 않아 E2E로 못 만듦).
    문의 범위(X-Inquiry-Id)로 비서 전용 도구 search_orders → 403 not_in_profile.
    """
    tid = a04["t3_turn_id"]
    svc = {"X-Service-Token": stack.service_token}
    with stack.db() as db:
        assert db.execute("SELECT request_detected FROM assistant_turns WHERE id = ?", (tid,)).fetchone()[0] == 0
        msgs_before = db.execute("SELECT COUNT(*) FROM messages").fetchone()[0]
        cards_before = db.execute("SELECT COUNT(*) FROM approvals").fetchone()[0]
    with httpx.Client(base_url=stack.backend_url, timeout=20.0) as c:
        r = c.post("/api/agent-tools/create_approval", headers={**svc, "X-Assistant-Turn-Id": str(tid)},
                   json={"kind": "AP-06", "summary": "x", "action": {"order_no": "ORD-20261204-0052", "reply_body": "x", "promises": []}})
        assert r.status_code == 409 and r.json()["error"]["code"] == "PRECONDITION", r.text
        r = c.post("/api/agent-tools/send_reply", headers={**svc, "X-Assistant-Turn-Id": str(tid)}, json={"body": "안내"})
        assert r.status_code in (403, 409), r.text
        iid = next(iter(stack.inquiry_ids.values()))
        r = c.post("/api/agent-tools/search_orders", headers={**svc, "X-Inquiry-Id": str(iid)}, json={"query": "이수아"})
        assert r.status_code == 403 and r.json()["error"]["details"].get("reason") == "not_in_profile", r.text
    with stack.db() as db:
        assert db.execute("SELECT COUNT(*) FROM messages").fetchone()[0] == msgs_before
        assert db.execute("SELECT COUNT(*) FROM approvals").fetchone()[0] == cards_before


def test_sc06_approve_assistant_card_sends_once(stack, a04):
    aid = a04["approval_id"]
    with stack.db() as c:
        last_id = c.execute("SELECT COALESCE(MAX(id), 0) FROM messages").fetchone()[0]
    r = stack.owner.post(f"/api/approvals/{aid}/decision", json={"decision": "approve"})
    assert r.status_code == 200, r.text
    assert stack.owner.get(f"/api/approvals/{aid}").json()["status"] == "approved"
    with stack.db() as c:
        rows = c.execute("""SELECT m.channel, m.sent_by, m.inquiry_id, cu.customer_code FROM messages m
                            JOIN customers cu ON cu.id = m.customer_id WHERE m.id > ?""", (last_id,)).fetchall()
    assert [tuple(r) for r in rows] == [("talktalk", "executor", None, "C-107")]


def test_sc06_staff_request_and_decision_forbidden(stack, a04):
    out = turn(stack.staff, a04, "staff_conv", MSG["T4"], page_context=T4_PAGE)
    assert len(out["approvals"]) == 1 and out["approvals"][0]["existing"] is False
    aid = out["approvals"][0]["approval_id"]
    card = stack.owner.get(f"/api/approvals/{aid}").json()
    assert card["requested_by"]["name"] == "민지호" and card["requested_by"]["role"] == "staff"
    r = stack.staff.post(f"/api/approvals/{aid}/decision", json={"decision": "approve"})
    assert r.status_code == 403
