"""A-02 승인 실행기(api-spec 3장). 1차: AP-01 승인, AP-03·AP-06 승인/수정 후 승인. 반려는 2차(D-028).

실행 동작(confirm_return, execute_refund 등)은 이 모듈의 내부 함수뿐이다. HTTP·MCP 경로 없음(D-004).
"""
from .. import clock, templates
from ..common import add_log, add_message, add_notification, pending_count, reply_channel, set_status
from ..db import jdumps, jloads, one
from ..errors import ApiError, forbidden, validation

SUPPORTED = ("AP-01", "AP-03", "AP-06")
ALLOWED_EDITS = {"AP-01": set(), "AP-03": {"refund_amount", "reply_body", "edit_reason"}, "AP-06": {"reply_body"}}


def phase2(msg: str, **details):
    return validation(msg, details={"reason": "not_in_phase1", **details})


def validate(conn, a, user, decision: str, edits: dict | None):
    """순서: ALREADY_DECIDED → owner → 입력 검증(api-spec 3장 1~3)."""
    if a["status"] != "pending":
        raise ApiError(409, "ALREADY_DECIDED", "이미 결정된 승인 카드입니다.", {"status": a["status"]})
    if user["role"] != "owner":
        raise forbidden("승인 결정은 대표(owner)만 할 수 있습니다.")
    if decision != "approve":
        raise phase2("반려는 2차 범위입니다.", decision=decision)
    if a["kind"] not in SUPPORTED:
        raise phase2(f"{a['kind']} 실행은 2차 범위입니다.", kind=a["kind"])
    edits = edits or {}
    extra = set(edits) - ALLOWED_EDITS[a["kind"]]
    if extra:
        if a["kind"] == "AP-01":
            raise phase2("AP-01 수정 후 승인은 2차 범위입니다.", fields=sorted(extra))
        raise validation("수정할 수 없는 항목입니다.", {k: "not_editable" for k in sorted(extra)})
    if "reply_body" in edits:
        rb = edits["reply_body"]
        if not isinstance(rb, str) or not rb.strip() or len(rb) > 1000:
            raise validation("답변 문장은 1~1000자입니다.", {"edits.reply_body": "invalid"})
    if a["kind"] == "AP-03" and "refund_amount" in edits:
        action = jloads(a["action_json"], {})
        amt = edits["refund_amount"]
        if not isinstance(amt, int) or isinstance(amt, bool):
            raise validation("환불 금액은 정수입니다.", {"edits.refund_amount": "int"})
        order = one(conn, "SELECT total_amount FROM orders WHERE id = ?", (a["order_id"],))
        if amt < 0 or (order and amt > order["total_amount"]):
            raise validation("환불 금액은 0원 이상, 결제액 이하입니다.", {"edits.refund_amount": "range"},
                             details={"total_amount": order["total_amount"] if order else None})
        if amt != action.get("refund_amount"):
            reason = edits.get("edit_reason")
            if not isinstance(reason, str) or not reason.strip():
                raise validation("금액을 바꾸면 수정 사유(edit_reason)가 필요합니다.", {"edits.edit_reason": "required"})
    return edits


def recheck_state(conn, a) -> dict | None:
    """승인 시점 상태 재검사(E-06, api-spec 3장 4번). expected_state_json의 비어 있지 않은 키만 현재 상태와 비교한다.
    다르면 {expected, actual}(다른 키만), 같으면 None."""
    exp = jloads(a["expected_state_json"], {}) or {}
    checks = (("order_status", "orders", a["order_id"]), ("return_status", "return_requests", a["return_id"]))
    expected, actual = {}, {}
    for key, table, rid in checks:
        if exp.get(key) is None:
            continue
        row = one(conn, f"SELECT status FROM {table} WHERE id = ?", (rid,)) if rid else None
        cur = row["status"] if row else None
        if cur != exp[key]:
            expected[key], actual[key] = exp[key], cur
    return {"expected": expected, "actual": actual} if expected else None


def mark_stale(conn, a, user, diff: dict, now_iso: str) -> None:
    """상태가 바뀐 카드를 stale로 저장한다(실행 없음). 호출한 쪽이 이 변경을 커밋한 뒤 409를 돌려준다."""
    note = "상태 변경으로 자동 취소: " + ", ".join(
        f"{k} 기대 {diff['expected'][k]} → 현재 {diff['actual'][k]}" for k in diff["expected"])
    warnings = jloads(a["warnings_json"], [])
    if "state_changed" not in warnings:
        warnings.append("state_changed")
    conn.execute("UPDATE approvals SET status = 'stale', decision = 'approve', decision_note = ?, decided_by = ?, "
                 "decided_at = ?, warnings_json = ? WHERE id = ? AND status = 'pending'",
                 (note, user["id"], now_iso, jdumps(warnings), a["id"]))
    if a["inquiry_id"]:
        add_log(conn, a["inquiry_id"], "system", "approval_decided",
                f"APV-{a['id']}({a['kind']}) 상태가 바뀌어 승인 카드 자동 취소: {note}", now_iso,
                detail={"approval_id": a["id"], "auto_cancelled": True, "state_changed": diff})
        q = one(conn, "SELECT status FROM inquiries WHERE id = ?", (a["inquiry_id"],))
        if q["status"] == "awaiting_approval" and pending_count(conn, a["inquiry_id"]) == 0:
            set_status(conn, a["inquiry_id"], "processing", now_iso, actor="system", reason="상태 변경으로 승인 카드 취소")
    # 자동 재처리는 하지 않는다(D-061). 사장님이 상태가 바뀐 이유를 보고 "에이전트 재처리"를 직접 누른다.
    add_notification(conn, "seller_alert", f"승인 카드 APV-{a['id']} 자동 취소: 상태가 바뀌었습니다", now_iso,
                     body=(f"문의 #{a['inquiry_id']} " if a["inquiry_id"] else "") +
                          f"상태가 바뀌어 승인 카드 APV-{a['id']}가 취소됐습니다. 에이전트 재처리가 필요합니다. ({note})",
                     severity="warn", inquiry_id=a["inquiry_id"], order_id=a["order_id"], approval_id=a["id"],
                     return_id=a["return_id"], created_by="system", dedupe_key=f"state_changed:{a['id']}")


def _customer(conn, a):
    if a["inquiry_id"]:
        q = one(conn, "SELECT customer_id FROM inquiries WHERE id = ?", (a["inquiry_id"],))
        cid = q["customer_id"]
    elif a["order_id"]:
        cid = one(conn, "SELECT customer_id FROM orders WHERE id = ?", (a["order_id"],))["customer_id"]
    else:
        return None
    return one(conn, "SELECT * FROM customers WHERE id = ?", (cid,))


def _send(conn, a, cust, steps, now, *, body, template_id, kind="reply", purpose="notice", user=None):
    if cust is None:
        return
    channel = "sms" if kind == "sms" else reply_channel(conn, a["inquiry_id"], cust["id"])
    mid = add_message(conn, inquiry_id=a["inquiry_id"], customer_id=cust["id"], kind=kind, channel=channel, body=body,
                      now_iso=now, purpose=purpose, template_id=template_id, sent_by="executor", approval_id=a["id"])
    add_log(conn, a["inquiry_id"], "executor", "message_sent",
            f"{'문자' if kind == 'sms' else '답변'} 발송" + (f"({template_id})" if template_id else ""), now,
            detail={"message_id": mid, "template_id": template_id})
    steps.append({"action": "send_sms" if kind == "sms" else "send_reply", "ok": True,
                  "detail": {"message_id": mid, "template_id": template_id}})


def _schedule_pickup(conn, ret, now_dt, now) -> dict:
    """회수 접수(내부). pickup_date = 시계 기준 다음 영업일."""
    pickup_date = clock.next_business_day(now_dt.date()).isoformat()
    tail = ret["return_no"][3:] if ret["return_no"].startswith("RT-") else ret["return_no"]
    tracking = f"HB-7000-{tail}"
    conn.execute("UPDATE return_requests SET status = 'pickup_scheduled', pickup_date = ?, pickup_tracking_no = ?, "
                 "updated_at = ? WHERE id = ?", (pickup_date, tracking, now, ret["id"]))
    return {"return_no": ret["return_no"], "pickup_date": pickup_date, "pickup_tracking_no": tracking}


def _run_ap01(conn, a, edits, cust, steps, now_dt, now):
    action = jloads(a["action_json"], {})
    ret = one(conn, "SELECT * FROM return_requests WHERE id = ?", (a["return_id"],))
    if not ret or ret["status"] != "pending_approval":
        raise RuntimeError(f"반품 상태가 pending_approval이 아님: {ret['status'] if ret else None}")
    fee_payer = action.get("fee_payer") or "seller"
    fee = 6000 if fee_payer == "customer" else 0
    conn.execute("UPDATE return_requests SET status = 'requested', fee_payer = ?, return_shipping_fee = ?, updated_at = ? "
                 "WHERE id = ?", (fee_payer, fee, now, ret["id"]))
    steps.append({"action": "confirm_return", "ok": True, "detail": {"return_no": ret["return_no"], "fee_payer": fee_payer}})
    add_log(conn, a["inquiry_id"], "executor", "executed", f"반품 {ret['return_no']} 확정(배송비 {fee_payer})", now,
            detail={"action": "confirm_return", "return_no": ret["return_no"], "fee_payer": fee_payer})
    p = _schedule_pickup(conn, ret, now_dt, now)
    steps.append({"action": "schedule_pickup", "ok": True, "detail": {"pickup_date": p["pickup_date"]}})
    add_log(conn, a["inquiry_id"], "executor", "executed", f"회수 접수(예정일 {p['pickup_date']})", now,
            detail={"action": "schedule_pickup", **p})
    order = one(conn, "SELECT order_no FROM orders WHERE id = ?", (ret["order_id"],))
    body = edits.get("reply_body") or templates.render(
        "TPL_RETURN_CONFIRMED", customer_name=cust["name"], order_no=order["order_no"],
        fee_text=templates.fee_text(fee_payer), pickup_date=p["pickup_date"])
    _send(conn, a, cust, steps, now, body=body, template_id=None if edits.get("reply_body") else "TPL_RETURN_CONFIRMED")
    sms = templates.render("SMS_PICKUP_SCHEDULED", order_no=order["order_no"], pickup_date=p["pickup_date"])
    _send(conn, a, cust, steps, now, body=sms, template_id="SMS_PICKUP_SCHEDULED", kind="sms")
    return "in_progress"


def _run_ap03(conn, a, edits, cust, steps, user, now):
    action = jloads(a["action_json"], {})
    ret = one(conn, "SELECT * FROM return_requests WHERE id = ?", (a["return_id"],))
    if not ret or ret["status"] != "refund_pending":
        raise RuntimeError(f"반품 상태가 refund_pending이 아님: {ret['status'] if ret else None}")
    amount = edits.get("refund_amount", action.get("refund_amount"))
    breakdown = dict(action.get("breakdown") or {})
    if amount != action.get("refund_amount"):
        breakdown["edited"] = {"from": action.get("refund_amount"), "to": amount, "reason": edits.get("edit_reason")}
    rid = conn.execute("INSERT INTO refunds(return_id, order_id, approval_id, amount, breakdown_json, executed_by, executed_at) "
                       "VALUES (?,?,?,?,?,?,?)",
                       (ret["id"], ret["order_id"], a["id"], amount, jdumps(breakdown), user["id"], now)).lastrowid
    conn.execute("UPDATE return_requests SET status = 'completed', refund_amount = ?, updated_at = ? WHERE id = ?",
                 (amount, now, ret["id"]))
    steps.append({"action": "execute_refund", "ok": True,
                  "detail": {"refund_id": rid, "return_no": ret["return_no"], "refund_amount": amount}})
    add_log(conn, a["inquiry_id"], "executor", "executed", f"환불 {amount:,}원 실행({ret['return_no']} 완료)", now,
            detail={"action": "execute_refund", "refund_id": rid, "amount": amount})
    order = one(conn, "SELECT order_no FROM orders WHERE id = ?", (ret["order_id"],))
    body = edits.get("reply_body") or templates.render(
        "TPL_REFUND_DONE", customer_name=cust["name"], order_no=order["order_no"], refund_amount=amount)
    _send(conn, a, cust, steps, now, body=body, template_id=None if edits.get("reply_body") else "TPL_REFUND_DONE")
    sms = templates.render("SMS_REFUND_DONE", order_no=order["order_no"], refund_amount=amount)
    _send(conn, a, cust, steps, now, body=sms, template_id="SMS_REFUND_DONE", kind="sms")
    return "closed"


def _run_ap06(conn, a, edits, cust, steps, now):
    action = jloads(a["action_json"], {})
    body = edits.get("reply_body") or action.get("reply_body") or a["draft_reply"]
    if not body:
        raise RuntimeError("보낼 답변 문장이 없음")
    # 문의 없는 카드(A-04 비서 요청)는 먼저 보내는 안내(notice), 문의 답변이면 answer
    _send(conn, a, cust, steps, now, body=body, template_id=None, purpose="answer" if a["inquiry_id"] else "notice")
    return "closed"


def execute(conn, a, user, edits: dict, note: str | None) -> dict:
    """한 트랜잭션 안에서 호출(conn은 BEGIN IMMEDIATE 상태). 반환: {inquiry, execution_result}."""
    now_dt = clock.now_kst(conn)
    now = clock.iso(now_dt)
    cust = _customer(conn, a)
    steps: list[dict] = []
    conn.execute("SAVEPOINT exec")
    try:
        if a["kind"] == "AP-01":
            target = _run_ap01(conn, a, edits, cust, steps, now_dt, now)
        elif a["kind"] == "AP-03":
            target = _run_ap03(conn, a, edits, cust, steps, user, now)
        else:
            target = _run_ap06(conn, a, edits, cust, steps, now)
        conn.execute("RELEASE exec")
        new_status = "approved"
    except Exception as e:  # 실행 예외 → 롤백, 카드 failed, 200(api-spec 3장 6번)
        conn.execute("ROLLBACK TO exec")
        conn.execute("RELEASE exec")
        steps = steps + [{"action": "error", "ok": False, "detail": {"message": str(e)}}]
        for s in steps[:-1]:
            s["ok"] = False
            s["detail"] = {**s["detail"], "rolled_back": True}
        new_status = "failed"
        target = "needs_human"
    result = {"steps": steps}
    conn.execute(
        "UPDATE approvals SET status = ?, decision = 'approve', edits_json = ?, decision_note = ?, decided_by = ?, "
        "decided_at = ?, execution_result_json = ? WHERE id = ?",
        (new_status, jdumps(edits) if edits else None, note, user["id"], now, jdumps(result), a["id"]),
    )
    inquiry = None
    if a["inquiry_id"]:
        add_log(conn, a["inquiry_id"], "seller", "approval_decided",
                f"APV-{a['id']}({a['kind']}) {'수정 후 ' if edits else ''}승인" + (" — 실행 실패" if new_status == "failed" else ""),
                now, actor_name=user["username"], detail={"approval_id": a["id"], "edits": edits or None, "note": note})
        q = one(conn, "SELECT status FROM inquiries WHERE id = ?", (a["inquiry_id"],))
        if q and q["status"] != "closed":
            if new_status == "approved" and pending_count(conn, a["inquiry_id"]) > 0:
                target = "awaiting_approval"  # 다른 pending 카드가 남아 있으면 유지
            set_status(conn, a["inquiry_id"], target, now, actor="executor", reason=f"APV-{a['id']} 실행")
            if target == "needs_human":
                add_notification(conn, "needs_human", f"승인 실행 실패: APV-{a['id']}", now, severity="warn",
                                 body="실행 중 오류로 되돌렸습니다. 사람이 확인해 주세요.", inquiry_id=a["inquiry_id"],
                                 approval_id=a["id"], created_by="system")
        q = one(conn, "SELECT id, status FROM inquiries WHERE id = ?", (a["inquiry_id"],))
        inquiry = {"id": q["id"], "status": q["status"]}
    return {"inquiry": inquiry, "execution_result": result}
