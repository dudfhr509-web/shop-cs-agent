"""agent → cs_mcp(MCP_MOCK=0) → 실제 backend 연결로 SC-01~05를 한 번씩 돌려 본다 (1차-범위 7장 중 agent 몫).

전제: 시드 직후 backend와 agent가 떠 있고 LLM_FAKE=1, MCP_MOCK=0. 로그인 비밀번호는 환경변수
SEED_PASSWORD에서 읽는다(값은 출력하지 않음). 실제 OpenRouter는 부르지 않는다.

    python agent/scripts/e2e_real_backend.py --backend http://localhost:8000

시나리오 순서는 1차-범위 7장 전제대로 SC-01 → 04 → 05 → 02 → 03 (시드를 다시 만들지 않고 이어서).
승인·검수·라벨 교체 같은 사람 동작은 하지 않는다(그건 qa 몫). 에이전트 처리 결과만 본다.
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


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--backend", default=os.getenv("BACKEND_URL", "http://localhost:8000"))
    ap.add_argument("--timeout", type=float, default=90.0)
    ap.add_argument("--only", nargs="*", default=None)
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
    for sc in a.only or ORDER:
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
    print("결과:", "모두 통과" if failures == 0 else f"실패 {failures}건")
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
