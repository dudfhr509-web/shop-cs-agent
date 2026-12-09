"""승인 카드 생성(도구 create_approval, 검수→AP-03, 답변 가드→AP-06 공용)."""
from .. import clock, templates
from ..common import add_log, planned_steps, set_status
from ..db import jdumps, jloads, one
from . import refund

RISK_WARN = {"injection": "injection_suspected", "legal_threat": "legal_threat"}


def find_pending(conn, inquiry_id, kind):
    if inquiry_id is None:
        return None
    return one(conn, "SELECT * FROM approvals WHERE inquiry_id = ? AND kind = ? AND status = 'pending'", (inquiry_id, kind))


def create(conn, *, kind, inquiry_id, order_id, return_id, title, summary, evidence, action, draft_reply,
           warnings, expected_state, created_by, now_iso, log_actor=None) -> int:
    if inquiry_id:
        q = one(conn, "SELECT risk_flags_json FROM inquiries WHERE id = ?", (inquiry_id,))
        for f in jloads(q["risk_flags_json"], []) if q else []:
            w = RISK_WARN.get(f)
            if w and w not in warnings:
                warnings.append(w)
    cur = conn.execute(
        "INSERT INTO approvals(kind, status, inquiry_id, order_id, return_id, title, summary, evidence_json, action_json, "
        "draft_reply, warnings_json, expected_state_json, created_by, created_at) VALUES (?, 'pending', ?,?,?,?,?,?,?,?,?,?,?,?)",
        (kind, inquiry_id, order_id, return_id, title, summary, jdumps(evidence or {}), jdumps(action or {}),
         draft_reply or "", jdumps(warnings or []), jdumps(expected_state or {}), created_by, now_iso),
    )
    aid = cur.lastrowid
    if inquiry_id:
        add_log(conn, inquiry_id, log_actor or created_by if (log_actor or created_by) in ("agent", "system", "monitor") else "system",
                "approval_created", f"승인 카드 APV-{aid}({kind}) 생성: {title}", now_iso,
                detail={"approval_id": aid, "kind": kind})
        q = one(conn, "SELECT status FROM inquiries WHERE id = ?", (inquiry_id,))
        if q and q["status"] != "closed":
            set_status(conn, inquiry_id, "awaiting_approval", now_iso, actor="system", reason=f"승인 카드 APV-{aid}")
    return aid


def create_ap03(conn, ret, inquiry_id, created_by, now_iso, summary=None) -> int:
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
        created_by=created_by, now_iso=now_iso,
    )


def expected_pickup(conn) -> str:
    return clock.next_business_day(clock.today(conn)).isoformat()


def steps_for(kind, action):
    return planned_steps(kind, action)
