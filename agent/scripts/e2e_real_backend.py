"""agent → cs_mcp(MCP_MOCK=0) → 실제 backend 연결로 SC-01~05를 한 번씩 돌려 본다 (1차-범위 7장 중 agent 몫).

전제: 시드 직후 backend와 agent가 떠 있고 LLM_FAKE=1, MCP_MOCK=0. 로그인 비밀번호는 환경변수
SEED_PASSWORD에서 읽는다(값은 출력하지 않음). 실제 OpenRouter는 부르지 않는다.

    python agent/scripts/e2e_real_backend.py --backend http://localhost:8000

시나리오 순서는 1차-범위 7장 전제대로 SC-01 → 04 → 05 → 02 → 03 (시드를 다시 만들지 않고 이어서).
승인·검수·라벨 교체 같은 사람 동작은 하지 않는다(그건 qa 몫). 에이전트 처리 결과만 본다.

`--sc06`: 셀러 비서(A-04) SC-06 T1~T4. T2가 회수 대기 반품을 보도록 SC-02 문의를 등록하고 AP-01만 승인한 뒤
(사람 동작은 이것 하나) 시계 12/09 16:10에서 4턴을 보낸다. 이벤트(단계·답변·버튼·turn_done)로 확인한다.
    python agent/scripts/e2e_real_backend.py --backend http://localhost:8000 --only --sc06
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[2]
DEMO = ROOT / "backend" / "seed" / "demo_inquiries.json"

EXPECTED = {
    "SC-01": (["get_shipment", "send_reply", "add_inquiry_log", "set_inquiry_status"], "answered", "Q-01", 3),
    "SC-02": (["get_order", "check_return_eligibility", "create_approval", "send_reply", "set_inquiry_status"],
              "awaiting_approval", "Q-02", 3),
    "SC-03": (["get_return_request", "calc_refund_amount", "send_reply", "notify_seller", "set_inquiry_status"],
              "in_progress", "Q-03", 4),
    "SC-04": (["get_order", "update_shipping_address", "send_reply", "add_inquiry_log", "set_inquiry_status"],
              "in_progress", "Q-05", 4),
    "SC-05": (["get_product", "search_product_faq", "send_reply", "create_approval", "set_inquiry_status"],
              "awaiting_approval", "Q-04", 3),
}
ORDER = ["SC-01", "SC-04", "SC-05", "SC-02", "SC-03"]


# ---------------------------------------------------------------- SC-06 셀러 비서 (A-04, 1차-범위 7장)
SC06_TURNS = [
    # (이름, 메시지, page_context, context 단계, tool 단계, llm_calls, 답변에 있어야 할 말, 버튼 type)
    ("T1", "오늘 승인 대기 요약해줘", None, ["list_pending_approvals"], ["get_approval"], 2,
     ["1건", "단가·합계", "6시간"], ["open_approval", "open_inquiry"]),
    ("T2", "이수아 고객 도마 반품 어디까지 됐어?", None, [], ["search_orders", "get_return_request"], 3,
     ["ORD-20261204-0031", "회수 대기", "판매자 부담", "12/10(목)"], ["open_return", "open_order"]),
    ("T3", "지연 배송 있는지 봐줘", None, ["list_delayed_shipments"], [], 1,
     ["ORD-20261204-0052", "3영업일", "ORD-20261207-0071", "대전HUB"], ["open_order", "open_order"]),
    ("T4", "이 고객한테 출고 늦어서 죄송하다고, 내일 오전에 출고한다고 답 보내줘",
     {"page": "order_detail", "order_no": "ORD-20261204-0052", "inquiry_id": None, "approval_id": None,
      "return_no": None, "product_id": None},
     ["get_order"], ["create_approval"], 2, ["승인 카드(AP-06)", "12/10(목) 오전 출고"], ["open_approval", "open_page"]),
]


def approve_sc02(c: httpx.Client) -> bool:
    """SC-02 문의의 AP-01 카드를 10:35에 승인(1차-범위 2-3). SC-06-T2가 회수 대기 반품을 보게."""
    c.put("/api/clock", json={"now": "2026-12-09T10:35:00+09:00"}).raise_for_status()
    items = c.get("/api/approvals", params={"status": "pending", "kind": "AP-01"}).json()["items"]
    if not items:
        print("[SC-06 준비] FAIL 대기 중인 AP-01 카드 없음")
        return False
    r = c.post(f"/api/approvals/{items[0]['id']}/decision", json={"decision": "approve", "note": ""})
    print(f"[SC-06 준비] SC-02 AP-01(id {items[0]['id']}) 승인 → {r.status_code}")
    return r.status_code == 200


def run_sc06(c: httpx.Client, timeout: float) -> int:
    c.put("/api/clock", json={"now": "2026-12-09T16:10:00+09:00"}).raise_for_status()
    failures, conv = 0, None
    for name, msg, page, exp_ctx, exp_tools, exp_calls, words, act_types in SC06_TURNS:
        r = c.post("/api/assistant/turns", json={"message": msg, "page_context": page, "conversation_id": conv})
        if r.status_code != 202:
            print(f"[SC-06-{name}] FAIL 턴 생성 {r.status_code} {r.text[:300]}")
            failures += 1
            continue
        tid, conv = r.json()["turn_id"], r.json()["conversation_id"]
        events: list[dict] = []
        after, end = 0, time.monotonic() + timeout
        while time.monotonic() < end:
            ev = c.get(f"/api/assistant/turns/{tid}/events", params={"after": after}).json()
            events += ev["events"]
            after = ev["next_after"]
            if ev["done"]:
                break
            time.sleep(0.5)
        steps = {}
        for e in events:
            if e["type"] == "step":
                steps[e["data"]["n"]] = e["data"]
        ctx_steps = [s["tool"] for _, s in sorted(steps.items()) if s["kind"] == "context"]
        tool_steps = [s["tool"] for _, s in sorted(steps.items()) if s["kind"] == "tool"]
        bad_steps = [(s["tool"], s.get("error_code")) for s in steps.values() if s["status"] != "done"]
        answer = next((e["data"]["text"] for e in events if e["type"] == "answer"), "")
        actions = next((e["data"]["items"] for e in events if e["type"] == "actions"), [])
        done = next((e["data"] for e in events if e["type"] == "turn_done"), {})
        errors = [e["data"] for e in events if e["type"] == "error"]
        checks = {
            "turn_done succeeded": done.get("status") == "succeeded",
            f"llm_calls={exp_calls}": done.get("llm_calls") == exp_calls,
            f"context 단계 {exp_ctx}": ctx_steps == exp_ctx,
            f"tool 단계 {exp_tools}": tool_steps == exp_tools,
            "단계 모두 done": not bad_steps,
            "error 이벤트 없음": not errors,
            "답변 단어": all(w in answer for w in words),
            "실행 완료 표현 없음": not any(w in answer for w in ("보냈습니다", "발송했습니다", "처리했습니다")),
            f"버튼 {act_types}": [x["type"] for x in actions] == act_types,
        }
        if name == "T4":
            created = [e["data"] for e in events if e["type"] == "approval_created"]
            checks["approval_created 1건"] = len(created) == 1
            if created:
                ap = c.get(f"/api/approvals/{created[0]['approval_id']}").json()
                ap = ap.get("approval", ap)
                checks["카드 AP-06 pending origin=assistant"] = (ap.get("kind"), ap.get("status"), ap.get("origin")) == \
                    ("AP-06", "pending", "assistant")
                checks["카드 약속 12/10(목) 오전 출고"] = any(p.get("text") == "12/10(목) 오전 출고"
                                                     for p in (ap.get("action") or {}).get("promises", []))
        ok = all(checks.values())
        failures += 0 if ok else 1
        print(f"[SC-06-{name}] {'PASS' if ok else 'FAIL'} turn={tid} llm_calls={done.get('llm_calls')} "
              f"context={ctx_steps} tools={tool_steps} 버튼={[x['type'] for x in actions]}")
        print(f"       답변={answer[:160]!r}")
        if not ok:
            print(f"       실패 항목={[k for k, v in checks.items() if not v]} bad_steps={bad_steps} errors={errors}")
    return failures


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--backend", default=os.getenv("BACKEND_URL", "http://localhost:8000"))
    ap.add_argument("--timeout", type=float, default=90.0)
    ap.add_argument("--only", nargs="*", default=None, help="A-01 시나리오만(빈 목록이면 A-01 없음)")
    ap.add_argument("--sc06", action="store_true", help="A-04 SC-06 T1~T4도 확인")
    a = ap.parse_args()

    pw = os.getenv("SEED_PASSWORD", "")
    if not pw:
        print("SEED_PASSWORD 환경변수가 필요합니다.")
        return 2
    c = httpx.Client(base_url=a.backend.rstrip("/"), timeout=15.0)
    r = c.post("/api/auth/login", json={"username": "owner", "password": pw})
    if r.status_code != 200:
        print(f"로그인 실패: {r.status_code} {r.text[:200]}")
        return 2
    c.headers["Authorization"] = f"Bearer {r.json()['token']}"
    customers = {x["customer_code"]: x["id"] for x in c.get("/api/customers").json()["items"]}
    demos = {d["scenario"]: d for d in json.loads(DEMO.read_text(encoding="utf-8"))}

    failures = 0
    scenarios = ORDER if a.only is None else a.only
    if a.sc06 and "SC-02" not in scenarios:
        scenarios = [*scenarios, "SC-02"]  # SC-06-T2 준비
    for sc in scenarios:
        d = demos[sc]
        exp_tools, exp_status, exp_type, exp_calls = EXPECTED[sc]
        c.put("/api/clock", json={"now": d["clock"]}).raise_for_status()
        r = c.post("/api/inquiries", json={
            "customer_id": customers[d["customer_code"]], "channel": d["channel"], "body": d["body"],
            "has_attachment": d["has_attachment"], "attachment_note": d["attachment_note"],
            "parent_inquiry_id": None, "auto_process": True})
        if r.status_code != 201:
            print(f"[{sc}] FAIL 문의 등록 {r.status_code} {r.text[:300]}")
            failures += 1
            continue
        created = r.json()
        iid = created["inquiry"]["id"]
        if created.get("agent_error"):
            print(f"[{sc}] FAIL agent_error={created['agent_error']}")
            failures += 1
            continue
        end = time.monotonic() + a.timeout
        detail = None
        while time.monotonic() < end:
            detail = c.get(f"/api/inquiries/{iid}").json()
            runs = detail.get("runs") or []
            if runs and runs[0]["status"] in ("succeeded", "failed", "skipped"):
                break
            time.sleep(0.5)
        run = (detail or {}).get("runs", [{}])[0]
        tools = [t["tool_name"] for t in detail.get("tool_calls", [])]
        bad_tools = [(t["tool_name"], t.get("error_code")) for t in detail.get("tool_calls", []) if not t.get("ok")]
        inq = detail["inquiry"]
        msgs = [(m.get("status"), (m.get("body") or "")[:40]) for m in detail.get("messages", [])]
        checks = {
            "run succeeded": run.get("status") == "succeeded",
            "fake_mode": run.get("fake_mode") is True,
            f"llm_calls={exp_calls}": run.get("llm_calls") == exp_calls,
            "tool order": tools == exp_tools,
            "all ok": not bad_tools,
            f"status={exp_status}": inq.get("status") == exp_status,
            f"type={exp_type}": inq.get("inquiry_type") == exp_type,
        }
        ok = all(checks.values())
        failures += 0 if ok else 1
        print(f"[{sc}] {'PASS' if ok else 'FAIL'} inquiry={iid} run={run.get('id')} status={inq.get('status')} "
              f"type={inq.get('inquiry_type')} llm_calls={run.get('llm_calls')}")
        print(f"       tools={tools}")
        if not ok:
            print(f"       실패 항목={[k for k, v in checks.items() if not v]} bad_tools={bad_tools} "
                  f"run_error={run.get('error_code')}:{(run.get('error_message') or '')[:200]}")
        print(f"       messages={msgs} approvals={[x.get('kind') for x in detail.get('approvals', [])]}")
    if a.sc06:
        if approve_sc02(c):
            failures += run_sc06(c, a.timeout)
        else:
            failures += 1
    print("결과:", "모두 통과" if failures == 0 else f"실패 {failures}건")
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
