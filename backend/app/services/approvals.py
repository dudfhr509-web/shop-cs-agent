"""승인 카드 생성(도구 create_approval, 검수→AP-03, 답변 가드→AP-06 공용)."""
from .. import clock, templates
from ..common import add_log, planned_steps, set_status
from ..db import all_, jdumps, jloads, one
from . import refund

RISK_WARN = {"injection": "injection_suspected", "legal_threat": "legal_threat"}


def find_pending(conn, inquiry_id, kind):
    if inquiry_id is None:
        return None
    return one(conn, "SELECT * FROM approvals WHERE inquiry_id = ? AND kind = ? AND status = 'pending'", (inquiry_id, kind))


def void(conn, a, note, now_iso) -> None:
    """필요 없어진 pending 카드를 무효(stale)로 만든다. 실행·발송 없음."""
    conn.execute("UPDATE approvals SET status = 'stale', decision_note = ?, decided_at = ? WHERE id = ? AND status = 'pending'",
                 (note, now_iso, a["id"]))
    add_log(conn, a["inquiry_id"], "system", "approval_decided", f"APV-{a['id']}({a['kind']}) 자동 취소: {note}", now_iso,
            detail={"approval_id": a["id"], "auto_cancelled": True})


def guard_cards(conn, inquiry_id, status) -> list:
    """답변 가드가 막힌 초안으로 만든 AP-06 카드(에이전트·비서가 직접 만든 카드는 제외)."""
    rows = all_(conn, "SELECT * FROM approvals WHERE inquiry_id = ? AND kind = 'AP-06' AND created_by = 'system' "
                      "AND status = ? ORDER BY id", (inquiry_id, status))
    return [r for r in rows if "blocked_reasons" in jloads(r["evidence_json"], {})]


def create(conn, *, kind, inquiry_id, order_id, return_id, title, summary, evidence, action, draft_reply,
           warnings, expected_state, created_by, now_iso, log_actor=None, origin=None, requested_by=None,
           request_text=None, assistant_turn_id=None) -> int:
    if origin is None:
        origin = created_by if created_by in ("system", "monitor") else "agent"
    if inquiry_id:
        q = one(conn, "SELECT risk_flags_json, risk_matches_json FROM inquiries WHERE id = ?", (inquiry_id,))
        matches = jloads(q["risk_matches_json"], []) if q else []
        if matches:  # 서버 값이 에이전트가 준 값보다 우선(D-064)
            evidence = {**(evidence or {}), "risk_matches": matches}
        for f in jloads(q["risk_flags_json"], []) if q else []:
            w = RISK_WARN.get(f)
            if w and w not in warnings:
                warnings.append(w)
    cur = conn.execute(
        "INSERT INTO approvals(kind, status, inquiry_id, order_id, return_id, title, summary, evidence_json, action_json, "
        "draft_reply, warnings_json, expected_state_json, created_by, origin, requested_by, request_text, assistant_turn_id, "
        "created_at) VALUES (?, 'pending', ?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (kind, inquiry_id, order_id, return_id, title, summary, jdumps(evidence or {}), jdumps(action or {}),
         draft_reply or "", jdumps(warnings or []), jdumps(expected_state or {}), created_by, origin, requested_by,
         request_text, assistant_turn_id, now_iso),
    )
    aid = cur.lastrowid
    if inquiry_id:
        actor = log_actor or created_by
        if actor not in ("agent", "system", "monitor", "assistant"):
            actor = "system"
        add_log(conn, inquiry_id, actor, "approval_created", f"승인 카드 APV-{aid}({kind}) 생성: {title}", now_iso,
                detail={"approval_id": aid, "kind": kind})
        q = one(conn, "SELECT status FROM inquiries WHERE id = ?", (inquiry_id,))
        if q and q["status"] != "closed":
            set_status(conn, inquiry_id, "awaiting_approval", now_iso, actor="system", reason=f"승인 카드 APV-{aid}")
    return aid


def create_ap03(conn, ret, inquiry_id, created_by, now_iso, summary=None, **extra) -> int:
    """반품(refund_pending) 1건에 대한 AP-03 카드. 금액은 backend 계산."""
    calc = refund.calc_for_return(conn, ret)
    amt = calc["refund_amount"]
    order = one(conn, "SELECT * FROM orders WHERE id = ?", (ret["order_id"],))
    cust = one(conn, "SELECT name FROM customers WHERE id = ?", (ret["customer_id"],))
    action = {"return_no": ret["return_no"], "refund_amount": amt, "breakdown": calc["breakdown"]}
    draft = templates.render("TPL_REFUND_DONE", customer_name=cust["name"], order_no=order["order_no"], refund_amount=amt)
    if summary is None:
        summary = (f"{ret['return_no']} 검수 결과 {ret['inspection_result'] or '-'}. 계산 환불액 {amt:,}원"
                   f"({' / '.join(f'{l['label']} {l['amount']:,}' for l in calc['breakdown']['lines'])}).")
    return create(
        conn, kind="AP-03", inquiry_id=inquiry_id, order_id=order["id"], return_id=ret["id"],
        title=f"환불 {amt:,}원 실행", summary=summary,
        evidence={"return_status": ret["status"], "inspection_result": ret["inspection_result"], "fee_payer": calc["fee_payer"]},
        action=action, draft_reply=draft, warnings=[],
        expected_state={"order_status": order["status"], "return_status": "refund_pending"},
        created_by=created_by, now_iso=now_iso, **extra,
    )


def expected_pickup(conn) -> str:
    return clock.next_business_day(clock.today(conn)).isoformat()


def steps_for(kind, action):
    return planned_steps(kind, action)


def detail(conn, a, now) -> dict:
    """Approval 상세(api-spec 0-4)."""
    from ..common import EDITABLE, approval_summary, draft_blanks, items_of_order, return_obj

    s = approval_summary(conn, a, now)
    inquiry = None
    if a["inquiry_id"]:
        q = one(conn, "SELECT * FROM inquiries WHERE id = ?", (a["inquiry_id"],))
        if q:
            inquiry = {"id": q["id"], "channel": q["channel"], "body": q["body"], "received_at": q["received_at"],
                       "has_attachment": bool(q["has_attachment"]), "attachment_note": q["attachment_note"]}
    order = None
    if a["order_id"]:
        o = one(conn, "SELECT * FROM orders WHERE id = ?", (a["order_id"],))
        if o:
            order = {"order_no": o["order_no"], "status": o["status"], "items": items_of_order(conn, o["id"]),
                     "total_amount": o["total_amount"], "paid_at": o["paid_at"], "shipped_at": o["shipped_at"],
                     "delivered_at": o["delivered_at"]}
    ret = None
    if a["return_id"]:
        r = one(conn, "SELECT * FROM return_requests WHERE id = ?", (a["return_id"],))
        ret = return_obj(conn, r) if r else None
    action = jloads(a["action_json"], {})
    return {
        "id": a["id"], "kind": a["kind"], "status": a["status"], "title": a["title"], "summary": a["summary"],
        "inquiry": inquiry, "customer": s["customer"], "order": order, "return": ret,
        "evidence": jloads(a["evidence_json"], {}), "action": action,
        "planned_steps": planned_steps(a["kind"], action), "draft_reply": a["draft_reply"],
        "warnings": jloads(a["warnings_json"], []),
        "editable_fields": EDITABLE.get(a["kind"], []),
        "reject_reasons": [],  # 반려는 2차(D-028)
        "created_by": a["created_by"], "origin": a["origin"], "requested_by": s["requested_by"],
        "request_text": a["request_text"], "assistant_turn_id": a["assistant_turn_id"],
        "draft_blanks": draft_blanks(a["draft_reply"]),
        "created_at": a["created_at"], "waiting_minutes": s["waiting_minutes"],
        "decision": a["decision"], "edits": jloads(a["edits_json"], None), "reject_reason": a["reject_reason"],
        "decision_note": a["decision_note"], "decided_by": a["decided_by"], "decided_at": a["decided_at"],
        "execution_result": jloads(a["execution_result_json"], None),
    }
