"""여러 라우터가 같이 쓰는 직렬화·기록 함수(api-spec 0-4 공통 객체)."""
from datetime import datetime

from . import clock
from .db import all_, jdumps, jloads, one
from .errors import validation


# ---------- 마스킹 ----------
def mask_name(name: str | None) -> str | None:
    if not name:
        return name
    if len(name) == 1:
        return name
    if len(name) == 2:
        return name[0] + "*"
    return name[0] + "*" * (len(name) - 2) + name[-1]


def mask_phone(phone: str | None) -> str | None:
    if not phone:
        return phone
    if len(phone) <= 4:
        return "*" * len(phone)
    return phone[:-4] + "**" + phone[-2:]


# ---------- 목록 ----------
def page_params(page: int, size: int) -> tuple[int, int, int]:
    if page < 1 or size < 1 or size > 100:
        raise validation("page는 1 이상, size는 1~100입니다.", {"page": "invalid", "size": "invalid"})
    return page, size, (page - 1) * size


def csv(v: str | None) -> list[str]:
    if not v:
        return []
    return [x.strip() for x in v.split(",") if x.strip()]


def in_clause(col: str, values: list) -> tuple[str, list]:
    return f"{col} IN ({','.join('?' * len(values))})", list(values)


def minutes_between(a: str | None, b: datetime) -> int:
    if not a:
        return 0
    return max(0, int((b - clock.parse(a)).total_seconds() // 60))


# ---------- 주문·배송 ----------
def items_of_order(conn, order_id: int) -> list[dict]:
    rows = all_(conn, "SELECT * FROM order_items WHERE order_id = ? ORDER BY id", (order_id,))
    return [
        {
            "order_item_id": r["id"], "product_id": r["product_id"], "option_id": r["option_id"],
            "product_name": r["product_name"], "option_name": r["option_name"],
            "unit_price": r["unit_price"], "quantity": r["quantity"], "line_total": r["line_total"],
        }
        for r in rows
    ]


def items_summary(conn, order_id: int, detailed: bool = False) -> str:
    rows = all_(conn, "SELECT product_name, option_name, quantity FROM order_items WHERE order_id = ? ORDER BY id", (order_id,))
    if not rows:
        return ""
    if detailed:
        return ", ".join(f"{r['product_name']}({r['option_name']}) {r['quantity']}개" for r in rows)
    first = rows[0]["product_name"]
    return first if len(rows) == 1 else f"{first} 외 {len(rows) - 1}건"


def shipment_obj(conn, order_id: int) -> dict | None:
    s = one(conn, "SELECT * FROM shipments WHERE order_id = ?", (order_id,))
    if not s:
        return None
    ev = all_(conn, "SELECT occurred_at, location, description FROM shipment_events WHERE shipment_id = ? ORDER BY occurred_at, id", (s["id"],))
    return {
        "carrier": s["carrier"], "tracking_no": s["tracking_no"], "status": s["status"],
        "current_location": s["current_location"], "last_event_at": s["last_event_at"],
        "estimated_delivery_date": s["estimated_delivery_date"], "address_change_status": s["address_change_status"],
        "events": [dict(e) for e in ev],
    }


def order_obj(conn, o, with_customer: bool = True) -> dict:
    out = {"order_no": o["order_no"], "status": o["status"]}
    if with_customer:
        c = one(conn, "SELECT id, name FROM customers WHERE id = ?", (o["customer_id"],))
        out["customer"] = {"id": c["id"], "name": c["name"]} if c else None
    out.update({
        "items": items_of_order(conn, o["id"]),
        "items_total": o["items_total"], "shipping_fee": o["shipping_fee"], "remote_area_fee": o["remote_area_fee"],
        "total_amount": o["total_amount"],
        "recipient": {
            "name": o["recipient_name"], "phone": mask_phone(o["recipient_phone"]),
            "zip": o["zip"], "address1": o["address1"], "address2": o["address2"],
        },
        "is_remote_area": bool(o["is_remote_area"]), "relabel_required": bool(o["relabel_required"]),
        "paid_at": o["paid_at"], "packed_at": o["packed_at"], "shipped_at": o["shipped_at"],
        "delivered_at": o["delivered_at"], "cancelled_at": o["cancelled_at"],
        "shipment": shipment_obj(conn, o["id"]),
    })
    return out


# ---------- 반품 ----------
def return_items(conn, return_id: int) -> list[dict]:
    rows = all_(
        conn,
        "SELECT ri.order_item_id, ri.quantity, oi.product_name, oi.option_name, oi.unit_price "
        "FROM return_items ri JOIN order_items oi ON oi.id = ri.order_item_id WHERE ri.return_id = ? ORDER BY ri.id",
        (return_id,),
    )
    return [
        {"order_item_id": r["order_item_id"], "product_name": r["product_name"], "option_name": r["option_name"],
         "unit_price": r["unit_price"], "quantity": r["quantity"]}
        for r in rows
    ]


def exchange_option(conn, option_id):
    if not option_id:
        return None
    o = one(conn, "SELECT id, name FROM product_options WHERE id = ?", (option_id,))
    return {"option_id": o["id"], "name": o["name"]} if o else None


def return_obj(conn, r) -> dict:
    o = one(conn, "SELECT order_no FROM orders WHERE id = ?", (r["order_id"],))
    return {
        "id": r["id"], "return_no": r["return_no"], "order_no": o["order_no"] if o else None,
        "inquiry_id": r["inquiry_id"], "kind": r["kind"], "reason": r["reason"],
        "status": r["status"], "fee_payer": r["fee_payer"], "return_shipping_fee": r["return_shipping_fee"],
        "items": return_items(conn, r["id"]),
        "exchange_option": exchange_option(conn, r["exchange_option_id"]),
        "pickup_date": r["pickup_date"], "pickup_tracking_no": r["pickup_tracking_no"], "picked_up_at": r["picked_up_at"],
        "inspection_result": r["inspection_result"], "inspection_note": r["inspection_note"], "inspected_at": r["inspected_at"],
        "refund_amount": r["refund_amount"], "created_by": r["created_by"],
        "created_at": r["created_at"], "updated_at": r["updated_at"],
    }


# ---------- 문의 ----------
def pending_count(conn, inquiry_id: int) -> int:
    return one(conn, "SELECT COUNT(*) n FROM approvals WHERE inquiry_id = ? AND status = 'pending'", (inquiry_id,))["n"]


def inquiry_obj(conn, q, detail: bool = False) -> dict:
    c = one(conn, "SELECT id, name FROM customers WHERE id = ?", (q["customer_id"],))
    o = one(conn, "SELECT order_no FROM orders WHERE id = ?", (q["order_id"],)) if q["order_id"] else None
    out = {
        "id": q["id"], "channel": q["channel"], "status": q["status"], "inquiry_type": q["inquiry_type"],
        "customer": {"id": c["id"], "name": c["name"]} if c else None,
        "order_no": o["order_no"] if o else None,
    }
    if detail:
        out["body"] = q["body"]
    else:
        body = q["body"] or ""
        out["body_preview"] = body if len(body) <= 40 else body[:40] + "…"
    out.update({
        "has_attachment": bool(q["has_attachment"]), "risk_flags": jloads(q["risk_flags_json"], []),
        "risk_matches": jloads(q["risk_matches_json"], []),
        "pending_approval_count": pending_count(conn, q["id"]),
        "received_at": q["received_at"], "updated_at": q["updated_at"],
    })
    if detail:
        out.update({
            "attachment_note": q["attachment_note"], "parent_inquiry_id": q["parent_inquiry_id"],
            "clarification_count": q["clarification_count"], "closed_at": q["closed_at"],
        })
    return out


def run_obj(r) -> dict:
    models = [m for m in (r["models_used"] or "").split(",") if m]
    return {
        "id": r["id"], "trigger": r["trigger"], "status": r["status"], "fake_mode": bool(r["fake_mode"]),
        "llm_calls": r["llm_calls"], "models_used": models, "final_message": r["final_message"],
        "error_code": r["error_code"], "error_message": r["error_message"],
        "created_at": r["created_at"], "started_at": r["started_at"], "finished_at": r["finished_at"],
    }


def tool_call_obj(r) -> dict:
    return {
        "id": r["id"], "run_id": r["run_id"], "tool_name": r["tool_name"], "args": jloads(r["args_json"], {}),
        "ok": bool(r["ok"]), "result": jloads(r["result_json"], {}), "error_code": r["error_code"],
        "duration_ms": r["duration_ms"], "created_at": r["created_at"],
    }


def message_obj(m) -> dict:
    return {
        "id": m["id"], "kind": m["kind"], "channel": m["channel"], "purpose": m["purpose"], "template_id": m["template_id"],
        "body": m["body"], "status": m["status"], "blocked_reasons": jloads(m["blocked_reasons_json"], []),
        "sent_by": m["sent_by"], "approval_id": m["approval_id"], "created_at": m["created_at"],
    }


def log_obj(l) -> dict:
    return {
        "id": l["id"], "actor": l["actor"], "actor_name": l["actor_name"], "action": l["action"],
        "tool_name": l["tool_name"], "summary": l["summary"], "detail": jloads(l["detail_json"], {}),
        "created_at": l["created_at"],
    }


def notification_obj(conn, n) -> dict:
    o = one(conn, "SELECT order_no FROM orders WHERE id = ?", (n["order_id"],)) if n["order_id"] else None
    return {
        "id": n["id"], "kind": n["kind"], "severity": n["severity"], "title": n["title"], "body": n["body"],
        "inquiry_id": n["inquiry_id"], "order_no": o["order_no"] if o else None,
        "approval_id": n["approval_id"], "return_id": n["return_id"], "created_by": n["created_by"],
        "is_read": bool(n["is_read"]), "created_at": n["created_at"],
    }


# ---------- 승인 카드 ----------
def approval_customer(conn, a):
    cid = None
    if a["inquiry_id"]:
        q = one(conn, "SELECT customer_id FROM inquiries WHERE id = ?", (a["inquiry_id"],))
        cid = q["customer_id"] if q else None
    if cid is None and a["order_id"]:
        o = one(conn, "SELECT customer_id FROM orders WHERE id = ?", (a["order_id"],))
        cid = o["customer_id"] if o else None
    if cid is None and a["return_id"]:
        r = one(conn, "SELECT customer_id FROM return_requests WHERE id = ?", (a["return_id"],))
        cid = r["customer_id"] if r else None
    if cid is None:
        return None
    c = one(conn, "SELECT id, name FROM customers WHERE id = ?", (cid,))
    return {"id": c["id"], "name": mask_name(c["name"])} if c else None


def waiting_minutes(a, now: datetime) -> int:
    if a["status"] == "pending" or not a["decided_at"]:
        return minutes_between(a["created_at"], now)
    return minutes_between(a["created_at"], clock.parse(a["decided_at"]))


def requested_by_obj(conn, user_id):
    if not user_id:
        return None
    u = one(conn, "SELECT id, name, role FROM users WHERE id = ?", (user_id,))
    return {"id": u["id"], "name": u["name"], "role": u["role"]} if u else None


BLANK_RE = __import__("re").compile(r"\[[^\]]{1,30}\]")


def draft_blanks(text: str | None) -> list[str]:
    out = []
    for m in BLANK_RE.findall(text or ""):
        if m not in out:
            out.append(m)
    return out


def approval_summary(conn, a, now: datetime) -> dict:
    o = one(conn, "SELECT order_no FROM orders WHERE id = ?", (a["order_id"],)) if a["order_id"] else None
    return {
        "id": a["id"], "kind": a["kind"], "status": a["status"], "title": a["title"],
        "inquiry_id": a["inquiry_id"], "order_no": o["order_no"] if o else None,
        "customer": approval_customer(conn, a), "warnings": jloads(a["warnings_json"], []),
        "created_by": a["created_by"], "origin": a["origin"], "requested_by": requested_by_obj(conn, a["requested_by"]),
        "created_at": a["created_at"], "waiting_minutes": waiting_minutes(a, now),
    }


def planned_steps(kind: str, action: dict) -> list[str]:
    if kind == "AP-01":
        payer = "판매자" if action.get("fee_payer") == "seller" else "고객"
        return [f"반품 {action.get('return_no', '')} 확정(배송비 {payer} 부담)".replace("  ", " "), "회수 접수",
                "고객 답변 발송(TPL_RETURN_CONFIRMED)", "문자 발송(SMS_PICKUP_SCHEDULED)"]
    if kind == "AP-03":
        amt = action.get("refund_amount")
        amt_s = f"{amt:,}원" if isinstance(amt, int) else ""
        return [f"환불 {amt_s} 실행", f"반품 {action.get('return_no', '')} 완료 처리",
                "고객 답변 발송(TPL_REFUND_DONE)", "문자 발송(SMS_REFUND_DONE)"]
    if kind == "AP-06":
        return ["고객 답변 발송(대표가 확인한 문장)"]
    return []


# 1차 범위: AP-01은 승인만(수정 후 승인은 2차), AP-03·AP-06은 승인·수정 후 승인. 반려는 2차.
EDITABLE = {"AP-01": [], "AP-03": ["refund_amount", "reply_body"], "AP-06": ["reply_body"]}


# ---------- 기록 ----------
def items_brief(conn, order_id: int) -> str:
    rows = all_(conn, "SELECT product_name, quantity FROM order_items WHERE order_id = ? ORDER BY id", (order_id,))
    return ", ".join(f"{r['product_name']} {r['quantity']}개" for r in rows)


def add_log(conn, inquiry_id, actor, action, summary, now_iso, actor_name=None, tool_name=None, detail=None) -> int | None:
    if not inquiry_id:
        return None
    cur = conn.execute(
        "INSERT INTO inquiry_logs(inquiry_id, actor, actor_name, action, tool_name, summary, detail_json, created_at) "
        "VALUES (?,?,?,?,?,?,?,?)",
        (inquiry_id, actor, actor_name, action, tool_name, summary, jdumps(detail or {}), now_iso),
    )
    return cur.lastrowid


def set_status(conn, inquiry_id, status, now_iso, actor="system", actor_name=None, reason=None, inquiry_type=None):
    """문의 상태 변경 + 이력. 상태가 같으면 이력 없이 유형만 바꾼다."""
    q = one(conn, "SELECT status, inquiry_type FROM inquiries WHERE id = ?", (inquiry_id,))
    if not q:
        return
    new_type = inquiry_type or q["inquiry_type"]
    if q["status"] == status:
        if new_type != q["inquiry_type"]:
            conn.execute("UPDATE inquiries SET inquiry_type = ?, updated_at = ? WHERE id = ?", (new_type, now_iso, inquiry_id))
        return
    closed_at = now_iso if status == "closed" else None
    conn.execute(
        "UPDATE inquiries SET status = ?, inquiry_type = ?, updated_at = ?, closed_at = COALESCE(?, closed_at) WHERE id = ?",
        (status, new_type, now_iso, closed_at, inquiry_id),
    )
    summary = f"상태 {q['status']} → {status}" + (f" ({reason})" if reason else "")
    add_log(conn, inquiry_id, actor, "status_change", summary, now_iso, actor_name=actor_name,
            detail={"from": q["status"], "to": status, "reason": reason, "inquiry_type": new_type})
    if status == "needs_human":
        send_handoff_ack(conn, inquiry_id, now_iso)


def send_handoff_ack(conn, inquiry_id, now_iso):
    """사람 확인(needs_human)으로 넘어가는 모든 경로에서 고객에게 접수 안내를 한 번만(정해진 문구, LLM·가드 무관).
    이미 고객에게 발송된 답변이 이 문의에 있으면(접수 안내 포함) 보내지 않는다."""
    from . import clock, templates

    if one(conn, "SELECT 1 FROM messages WHERE inquiry_id = ? AND status = 'sent' AND kind = 'reply'", (inquiry_id,)):
        return None
    q = one(conn, "SELECT customer_id FROM inquiries WHERE id = ?", (inquiry_id,))
    now_dt = clock.parse(now_iso)
    if clock.is_business_hours(now_dt):
        contact = "영업시간(평일 10~17시) 내에 연락드립니다."
    else:
        nb = clock.next_business_day(now_dt.date())
        contact = f"접수 시각이 영업시간 밖이라 다음 영업일({clock.ko_date(nb)})에 연락드립니다."
    body = templates.render("TPL_HANDOFF_ACK", contact_text=contact)
    mid = add_message(conn, inquiry_id=inquiry_id, customer_id=q["customer_id"], kind="reply",
                      channel=reply_channel(conn, inquiry_id, q["customer_id"]), body=body, now_iso=now_iso,
                      purpose="notice", template_id="TPL_HANDOFF_ACK", sent_by="executor")
    add_log(conn, inquiry_id, "system", "message_sent", "사람 확인 전 접수 안내 자동 발송(TPL_HANDOFF_ACK)", now_iso,
            detail={"message_id": mid, "template_id": "TPL_HANDOFF_ACK"})
    return mid


def add_notification(conn, kind, title, now_iso, body="", severity="info", created_by="system",
                     inquiry_id=None, order_id=None, approval_id=None, return_id=None, dedupe_key=None) -> int | None:
    """dedupe_key가 이미 있으면 만들지 않고 None."""
    cur = conn.execute(
        "INSERT OR IGNORE INTO notifications(kind, severity, title, body, inquiry_id, order_id, approval_id, return_id, "
        "created_by, dedupe_key, is_read, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,0,?)",
        (kind, severity, title, body, inquiry_id, order_id, approval_id, return_id, created_by, dedupe_key, now_iso),
    )
    return cur.lastrowid if cur.rowcount else None


def add_message(conn, *, inquiry_id, customer_id, kind, channel, body, now_iso, purpose="answer", template_id=None,
                status="sent", blocked_reasons=None, sent_by="agent", approval_id=None) -> int:
    cur = conn.execute(
        "INSERT INTO messages(inquiry_id, customer_id, kind, channel, purpose, template_id, body, status, "
        "blocked_reasons_json, sent_by, approval_id, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
        (inquiry_id, customer_id, kind, channel, purpose, template_id, body, status,
         jdumps(blocked_reasons or []), sent_by, approval_id, now_iso),
    )
    return cur.lastrowid


def reply_channel(conn, inquiry_id, customer_id) -> str:
    if inquiry_id:
        q = one(conn, "SELECT channel FROM inquiries WHERE id = ?", (inquiry_id,))
        if q:
            return q["channel"]
    c = one(conn, "SELECT talktalk_id FROM customers WHERE id = ?", (customer_id,))
    return "talktalk" if c and c["talktalk_id"] else "qna"
