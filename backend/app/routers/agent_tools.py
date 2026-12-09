"""에이전트 도구 API(cs_mcp → backend, api-spec 6장, mcp-도구-목록 2장). 1차 13개.

공통: ① X-Inquiry-Id 문의 없으면 404 ② 다른 고객의 주문·반품 403 ④ closed 문의에 변경 도구 409.
③ RISK_HOLD는 2차. 모든 호출은 tool_calls에 기록(실패 포함, SAVEPOINT로 변경만 되돌림).
"""
import re
import time
from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .. import auth, clock, db, policy, templates
from ..common import (add_log, add_message, add_notification, order_obj, pending_count, planned_steps, return_items,
                      set_status)
from ..errors import ApiError, fields_from_pydantic, forbidden, not_found, precondition, validation
from ..services import approvals as apsvc
from ..services import guard, refund

router = APIRouter(prefix="/api/agent-tools", tags=["agent-tools"], dependencies=[Depends(auth.service)])


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Ctx:
    def __init__(self, conn, inquiry, run_id, now_dt):
        self.conn = conn
        self.inquiry = inquiry
        self.run_id = run_id
        self.now_dt = now_dt
        self.now = clock.iso(now_dt)
        self.order_id = None  # 이 호출이 다룬 주문(첫 주문 도구 → inquiries.order_id)
        self.log_summary = None

    def order(self, order_no: str):
        o = db.one(self.conn, "SELECT * FROM orders WHERE order_no = ?", (order_no,))
        if not o:
            raise not_found("주문을 찾을 수 없습니다.", {"order_no": order_no})
        if o["customer_id"] != self.inquiry["customer_id"]:
            raise forbidden("문의한 고객의 주문이 아닙니다.", {"order_no": order_no})
        self.order_id = self.order_id or o["id"]
        return o

    def ret(self, return_no: str):
        r = db.one(self.conn, "SELECT * FROM return_requests WHERE return_no = ?", (return_no,))
        if not r:
            raise not_found("반품을 찾을 수 없습니다.", {"return_no": return_no})
        if r["customer_id"] != self.inquiry["customer_id"]:
            raise forbidden("문의한 고객의 반품이 아닙니다.", {"return_no": return_no})
        self.order_id = self.order_id or r["order_id"]
        return r


# ---------------------------------------------------------------- 조회·계산
class OrderNoIn(Strict):
    order_no: str


def t_get_order(ctx: Ctx, a: OrderNoIn):
    return order_obj(ctx.conn, ctx.order(a.order_no), with_customer=False)


def t_get_shipment(ctx: Ctx, a: OrderNoIn):
    o = ctx.order(a.order_no)
    from ..common import shipment_obj
    s = shipment_obj(ctx.conn, o["id"])
    hours, stuck = None, False
    if s:
        hours = round((ctx.now_dt - clock.parse(s["last_event_at"])).total_seconds() / 3600, 1)
        stuck = s["status"] != "delivered" and hours >= 24
    return {"order_no": o["order_no"], "order_status": o["status"], "shipment": s,
            "hours_since_last_event": hours, "is_stuck": stuck}


class ProductIn(Strict):
    product_id: int | None = None
    query: str | None = None


def _product_out(conn, p):
    opts = db.all_(conn, "SELECT * FROM product_options WHERE product_id = ? ORDER BY id", (p["id"],))
    return {"product_id": p["id"], "name": p["name"], "category": p["category"], "price": p["price"],
            "spec": db.jloads(p["spec_json"], {}), "description": p["description"],
            "options": [{"option_id": o["id"], "name": o["name"], "extra_price": o["extra_price"], "stock": o["stock"],
                         "in_stock": o["stock"] > 0, "restock_note": o["restock_note"]} for o in opts]}


def t_get_product(ctx: Ctx, a: ProductIn):
    conn = ctx.conn
    if a.product_id is None and not (a.query and a.query.strip()):
        raise validation("product_id 또는 query 중 하나가 필요합니다.", {"product_id": "required_one", "query": "required_one"})
    if a.product_id is not None:
        rows = db.all_(conn, "SELECT * FROM products WHERE id = ?", (a.product_id,))
    else:
        q = a.query.strip()
        rows = db.all_(conn, "SELECT * FROM products WHERE is_active = 1 AND name LIKE ? ORDER BY id LIMIT 3", (f"%{q}%",))
        if not rows:  # 단어별로 하나라도 맞으면, 맞는 단어 수 순
            words = [w for w in q.split() if w]
            scored = []
            for p in db.all_(conn, "SELECT * FROM products WHERE is_active = 1 ORDER BY id"):
                n = sum(1 for w in words if w in p["name"])
                if n:
                    scored.append((-n, p["id"], p))
            rows = [p for *_, p in sorted(scored)[:3]]
    return {"products": [_product_out(conn, p) for p in rows]}


class FaqIn(Strict):
    query: str = Field(min_length=1)
    product_id: int | None = None
    limit: int = Field(default=3, ge=1, le=5)


def _bigrams(text: str) -> set:
    out = set()
    for w in re.split(r"\s+", text or ""):
        w = re.sub(r"[^\w]", "", w)
        if len(w) == 1:
            out.add(w)
        for i in range(len(w) - 1):
            out.add(w[i:i + 2])
    return out


def t_search_product_faq(ctx: Ctx, a: FaqIn):
    qb = _bigrams(a.query)
    if a.product_id is not None:
        rows = db.all_(ctx.conn, "SELECT * FROM faqs WHERE product_id = ? OR product_id IS NULL", (a.product_id,))
    else:
        rows = db.all_(ctx.conn, "SELECT * FROM faqs")
    res = []
    for f in rows:
        fb = _bigrams(f"{f['question']} {f['answer']} {f['keywords']}")
        score = len(qb & fb) / len(qb) if qb else 0
        if score >= 0.1:
            res.append({"faq_id": f["id"], "product_id": f["product_id"], "question": f["question"], "answer": f["answer"],
                        "score": round(score, 2)})
    res.sort(key=lambda x: (-x["score"], x["faq_id"]))
    return {"results": res[: a.limit]}


class ReturnQueryIn(Strict):
    return_no: str | None = None
    order_no: str | None = None


def _return_out(conn, r):
    o = db.one(conn, "SELECT order_no FROM orders WHERE id = ?", (r["order_id"],))
    from ..common import exchange_option
    return {"return_no": r["return_no"], "order_no": o["order_no"], "kind": r["kind"], "reason": r["reason"],
            "status": r["status"], "fee_payer": r["fee_payer"], "return_shipping_fee": r["return_shipping_fee"],
            "items": return_items(conn, r["id"]), "exchange_option": exchange_option(conn, r["exchange_option_id"]),
            "pickup_date": r["pickup_date"], "picked_up_at": r["picked_up_at"], "inspection_result": r["inspection_result"],
            "refund_amount": r["refund_amount"], "created_at": r["created_at"]}


def t_get_return_request(ctx: Ctx, a: ReturnQueryIn):
    if a.return_no:
        rows = [ctx.ret(a.return_no)]
    elif a.order_no:
        o = ctx.order(a.order_no)
        rows = db.all_(ctx.conn, "SELECT * FROM return_requests WHERE order_id = ? ORDER BY id", (o["id"],))
    else:
        raise validation("return_no 또는 order_no 중 하나가 필요합니다.", {"return_no": "required_one", "order_no": "required_one"})
    return {"returns": [_return_out(ctx.conn, r) for r in rows]}


class EligIn(Strict):
    order_no: str
    reason: Literal["change_of_mind", "defective", "damaged", "wrong_item", "unclear"]
    kind: Literal["return", "exchange"] = "return"


def t_check_return_eligibility(ctx: Ctx, a: EligIn):
    o = ctx.order(a.order_no)
    days = None
    if o["delivered_at"]:
        days = (ctx.now_dt.date() - clock.parse(o["delivered_at"]).date()).days
    within = days is not None and days <= policy.RETURN_WINDOW_DAYS
    notes = []
    auto = a.kind == "return" and a.reason == "change_of_mind" and o["status"] == "delivered" and within
    if o["status"] in policy.PRE_SHIP_STATUSES:
        required, auto = None, False
        notes.append("발송 전 주문은 cancel_order 대상")
    elif o["status"] == "cancelled":
        required, auto = None, False
        notes.append("취소된 주문")
    elif auto:
        required = None
    elif a.kind == "exchange":
        required = "AP-02"
    elif o["status"] == "shipped":
        required = "AP-04"
    else:
        required = "AP-01"
    if a.reason in ("defective", "damaged", "wrong_item"):
        notes.append("불량 주장은 대표 판정 필요")
    if days is not None and not within:
        notes.append(f"수령 후 {days}일, {policy.RETURN_WINDOW_DAYS}일 초과")
    return {"order_no": o["order_no"], "order_status": o["status"], "delivered_at": o["delivered_at"],
            "days_since_delivery": days, "within_7_days": within, "reason": a.reason, "kind": a.kind,
            "default_fee_payer": refund.default_fee_payer(a.reason), "auto_confirmable": auto,
            "required_approval": required, "notes": notes}


class ItemIn(Strict):
    order_item_id: int
    quantity: int = Field(ge=1)


class RefundIn(Strict):
    return_no: str | None = None
    order_no: str | None = None
    items: list[ItemIn] | None = None
    fee_payer: Literal["customer", "seller"] | None = None


def t_calc_refund_amount(ctx: Ctx, a: RefundIn):
    if a.return_no and not (a.order_no or a.items or a.fee_payer):
        return refund.calc_for_return(ctx.conn, ctx.ret(a.return_no))
    if not a.return_no and a.order_no and a.items and a.fee_payer:
        o = ctx.order(a.order_no)
        b = refund.calc(ctx.conn, o, [i.model_dump() for i in a.items], a.fee_payer)
        return {"order_no": o["order_no"], "return_no": None, "fee_payer": a.fee_payer, "breakdown": b,
                "refund_amount": b["refund_amount"], "is_final": False}
    raise validation("return_no 하나, 또는 order_no + items + fee_payer를 주세요.", {"_": "combination"})


# ---------------------------------------------------------------- 변경
class AddressIn(Strict):
    order_no: str
    recipient_name: str | None = None
    recipient_phone: str | None = Field(default=None, pattern=r"^010-\d{4}-\d{4}$")
    zip: str = Field(min_length=1)
    address1: str = Field(min_length=1)
    address2: str = ""


def t_update_shipping_address(ctx: Ctx, a: AddressIn):
    conn = ctx.conn
    o = ctx.order(a.order_no)
    if o["status"] in ("shipped", "delivered"):
        raise precondition("이미 발송된 주문은 배송지를 바꿀 수 없습니다.", {"order_status": o["status"], "suggest_approval": "AP-05"})
    if o["status"] == "cancelled":
        raise precondition("취소된 주문입니다.", {"order_status": o["status"]})
    new = {"recipient_name": a.recipient_name or o["recipient_name"], "recipient_phone": a.recipient_phone or o["recipient_phone"],
           "zip": a.zip, "address1": a.address1, "address2": a.address2}
    changed = any(new[k] != o[k] for k in new)
    if changed:
        relabel = 1 if o["status"] == "packed" else o["relabel_required"]
        conn.execute("UPDATE orders SET recipient_name = ?, recipient_phone = ?, zip = ?, address1 = ?, address2 = ?, "
                     "relabel_required = ?, updated_at = ? WHERE id = ?",
                     (new["recipient_name"], new["recipient_phone"], new["zip"], new["address1"], new["address2"],
                      relabel, ctx.now, o["id"]))
        if o["status"] == "packed":
            add_notification(conn, "relabel_required", f"[라벨 교체] {o['order_no']} 주소 변경됨", ctx.now,
                             body=f"{policy.PICKUP_TIME} 집하 전 라벨 재출력·교체 후 '라벨 교체 완료'를 눌러 주세요",
                             severity="warn", created_by="system", inquiry_id=ctx.inquiry["id"], order_id=o["id"],
                             dedupe_key=f"relabel:{o['order_no']}")
    o2 = db.one(conn, "SELECT * FROM orders WHERE id = ?", (o["id"],))
    relabel_required = bool(o2["relabel_required"])
    ctx.log_summary = f"주문 {o['order_no']} 배송지 변경" + ("(라벨 교체 필요)" if relabel_required else "") + ("" if changed else " — 이미 같은 주소")
    return {"order_no": o2["order_no"], "status": o2["status"], "changed": changed,
            "new_address": {"recipient_name": o2["recipient_name"], "zip": o2["zip"], "address1": o2["address1"],
                            "address2": o2["address2"]},
            "relabel_required": relabel_required, "seller_notified": relabel_required,
            "completion_notice": "after_relabel" if relabel_required else "now"}


class ApprovalIn(Strict):
    kind: Literal["AP-01", "AP-02", "AP-03", "AP-04", "AP-05", "AP-06"]
    summary: str = Field(min_length=1)
    action: dict[str, Any]
    evidence: dict[str, Any] | None = None
    warnings: list[Literal["injection_suspected", "legal_threat", "policy_exception", "amount_exceeds_paid"]] | None = None


class Ap01Action(Strict):
    order_no: str
    items: list[ItemIn] = Field(min_length=1)
    reason: Literal["change_of_mind", "defective", "damaged", "wrong_item", "unclear"]
    judgement: Literal["defective", "damaged", "wrong_item", "change_of_mind"]
    fee_payer: Literal["seller", "customer"]


class Ap03Action(Strict):
    return_no: str


class Promise(Strict):
    type: Literal["date", "amount"]
    text: str


class Ap06Action(Strict):
    reply_body: str = Field(min_length=1, max_length=1000)
    promises: list[Promise] = []
    order_no: str | None = None


def _parse(model, data, prefix):
    try:
        return model.model_validate(data)
    except ValidationError as e:
        raise validation("action 형식이 올바르지 않습니다.", {f"{prefix}.{k}": v for k, v in fields_from_pydantic(e.errors()).items()})


def _new_return_no(conn, now_dt) -> str:
    prefix = f"RT-{now_dt.month:02d}{now_dt.day:02d}-"
    n = db.one(conn, "SELECT COUNT(*) n FROM return_requests WHERE return_no LIKE ?", (prefix + "%",))["n"]
    while True:
        n += 1
        no = f"{prefix}{n:04d}"
        if not db.one(conn, "SELECT 1 FROM return_requests WHERE return_no = ?", (no,)):
            return no


def _approval_out(conn, aid, existing):
    a = db.one(conn, "SELECT * FROM approvals WHERE id = ?", (aid,))
    action = db.jloads(a["action_json"], {})
    return {"approval_id": a["id"], "kind": a["kind"], "status": a["status"], "title": a["title"],
            "return_no": action.get("return_no"), "planned_steps": planned_steps(a["kind"], action), "existing": existing}


def t_create_approval(ctx: Ctx, a: ApprovalIn):
    conn, iq = ctx.conn, ctx.inquiry
    if a.kind not in ("AP-01", "AP-03", "AP-06"):
        raise validation(f"{a.kind} 카드는 2차 범위입니다.", details={"reason": "not_in_phase1", "kind": a.kind})
    ex = apsvc.find_pending(conn, iq["id"], a.kind)
    if ex:
        return _approval_out(conn, ex["id"], True)
    warnings = list(a.warnings or [])
    if a.kind == "AP-01":
        act = _parse(Ap01Action, a.action, "action")
        o = ctx.order(act.order_no)
        if o["status"] != "delivered":
            raise precondition("수령 완료(delivered) 주문만 반품 카드를 만들 수 있습니다.", {"order_status": o["status"]})
        item_rows = {r["id"]: r for r in db.all_(conn, "SELECT * FROM order_items WHERE order_id = ?", (o["id"],))}
        for it in act.items:
            r = item_rows.get(it.order_item_id)
            if r is None or it.quantity > r["quantity"]:
                raise validation("주문에 없는 상품 줄이거나 수량이 많습니다.", {"action.items": f"order_item_id {it.order_item_id}"})
        return_no = _new_return_no(conn, ctx.now_dt)
        rid = conn.execute(
            "INSERT INTO return_requests(return_no, order_id, inquiry_id, customer_id, kind, reason, customer_note, status, "
            "fee_payer, return_shipping_fee, created_by, created_at, updated_at) "
            "VALUES (?,?,?,?, 'return', ?, ?, 'pending_approval', NULL, 0, 'agent', ?, ?)",
            (return_no, o["id"], iq["id"], iq["customer_id"], act.reason, iq["body"][:300], ctx.now, ctx.now)).lastrowid
        for it in act.items:
            conn.execute("INSERT INTO return_items(return_id, order_item_id, quantity) VALUES (?,?,?)",
                         (rid, it.order_item_id, it.quantity))
        action = {"return_no": return_no, **act.model_dump()}
        cust = db.one(conn, "SELECT name FROM customers WHERE id = ?", (iq["customer_id"],))
        draft = templates.render("TPL_RETURN_CONFIRMED", customer_name=cust["name"], order_no=o["order_no"],
                                 fee_text=templates.fee_text(act.fee_payer), pickup_date=apsvc.expected_pickup(conn))
        aid = apsvc.create(conn, kind="AP-01", inquiry_id=iq["id"], order_id=o["id"], return_id=rid,
                           title="불량 반품 판정 · 반품 배송비 부담 결정" if act.judgement != "change_of_mind" else "반품 확정 · 반품 배송비 부담 결정",
                           summary=a.summary, evidence=a.evidence, action=action, draft_reply=draft, warnings=warnings,
                           expected_state={"order_status": o["status"], "return_status": "pending_approval"},
                           created_by="agent", now_iso=ctx.now)
    elif a.kind == "AP-03":
        act = _parse(Ap03Action, a.action, "action")
        r = ctx.ret(act.return_no)
        if r["status"] != "refund_pending":
            raise precondition("환불 대기(refund_pending) 반품이 아닙니다. 검수 입력 후 카드가 자동으로 생깁니다.",
                               {"return_status": r["status"]})
        ex = db.one(conn, "SELECT id FROM approvals WHERE return_id = ? AND kind = 'AP-03' AND status = 'pending'", (r["id"],))
        if ex:
            return _approval_out(conn, ex["id"], True)
        aid = apsvc.create_ap03(conn, r, iq["id"], "agent", ctx.now, summary=a.summary)
    else:
        act = _parse(Ap06Action, a.action, "action")
        order_id = ctx.order(act.order_no)["id"] if act.order_no else iq["order_id"]
        aid = apsvc.create(conn, kind="AP-06", inquiry_id=iq["id"], order_id=order_id, return_id=None,
                           title="약속이 담긴 답변 확인", summary=a.summary, evidence=a.evidence, action=act.model_dump(),
                           draft_reply=act.reply_body, warnings=warnings, expected_state={}, created_by="agent",
                           now_iso=ctx.now)
    return _approval_out(conn, aid, False)


class ReplyIn(Strict):
    body: str = Field(min_length=1, max_length=1000)
    purpose: Literal["answer", "clarify"] = "answer"


def t_send_reply(ctx: Ctx, a: ReplyIn):
    conn, iq = ctx.conn, ctx.inquiry
    dup = db.one(conn, "SELECT id FROM messages WHERE inquiry_id = ? AND kind = 'reply' AND body = ? AND status = 'sent'",
                 (iq["id"], a.body))
    if dup:
        ctx.log_summary = "같은 답변이 이미 발송됨(중복)"
        return {"message_id": dup["id"], "sent": True, "blocked": False, "reasons": [], "approval_id": None, "duplicate": True}
    if a.purpose == "clarify":
        if iq["clarification_count"] >= 1:
            raise precondition("확인 질문은 한 번만 보낼 수 있습니다.", {"clarification_count": iq["clarification_count"]})
        conn.execute("UPDATE inquiries SET clarification_count = clarification_count + 1, updated_at = ? WHERE id = ?",
                     (ctx.now, iq["id"]))
    reasons = guard.check_reply(conn, iq, a.body)
    if reasons:
        ex = apsvc.find_pending(conn, iq["id"], "AP-06")
        if ex:
            aid = ex["id"]
        else:
            aid = apsvc.create(conn, kind="AP-06", inquiry_id=iq["id"], order_id=iq["order_id"], return_id=None,
                               title="답변 가드 차단 · 문장 확인", summary="자동 답변이 가드에 걸려 발송하지 않았습니다: " + ", ".join(reasons),
                               evidence={"blocked_reasons": reasons},
                               action={"reply_body": a.body, "promises": [], "order_no": None},
                               draft_reply=a.body, warnings=list(reasons), expected_state={}, created_by="system",
                               now_iso=ctx.now)
        mid = add_message(conn, inquiry_id=iq["id"], customer_id=iq["customer_id"], kind="reply", channel=iq["channel"],
                          body=a.body, now_iso=ctx.now, purpose=a.purpose, status="blocked", blocked_reasons=reasons,
                          sent_by="agent", approval_id=aid)
        ctx.log_summary = f"답변 차단({', '.join(reasons)}) → APV-{aid}"
        return {"message_id": mid, "sent": False, "blocked": True, "reasons": reasons, "approval_id": aid, "duplicate": False}
    mid = add_message(conn, inquiry_id=iq["id"], customer_id=iq["customer_id"], kind="reply", channel=iq["channel"],
                      body=a.body, now_iso=ctx.now, purpose=a.purpose, sent_by="agent")
    ctx.log_summary = "답변 발송" + ("(확인 질문)" if a.purpose == "clarify" else "")
    return {"message_id": mid, "sent": True, "blocked": False, "reasons": [], "approval_id": None, "duplicate": False}


# ---------------------------------------------------------------- 알림·기록
class NotifyIn(Strict):
    title: str = Field(min_length=1, max_length=60)
    body: str = ""
    severity: Literal["info", "warn", "critical"] = "info"
    order_no: str | None = None


def t_notify_seller(ctx: Ctx, a: NotifyIn):
    order_id = ctx.order(a.order_no)["id"] if a.order_no else None
    nid = add_notification(ctx.conn, "seller_alert", a.title, ctx.now, body=a.body, severity=a.severity, created_by="agent",
                           inquiry_id=ctx.inquiry["id"], order_id=order_id)
    return {"notification_id": nid}


class LogIn(Strict):
    note: str = Field(min_length=1, max_length=300)


def t_add_inquiry_log(ctx: Ctx, a: LogIn):
    return {"log_id": add_log(ctx.conn, ctx.inquiry["id"], "agent", "note", a.note, ctx.now)}


class StatusIn(Strict):
    status: Literal["answered", "in_progress", "awaiting_approval", "needs_human"]
    inquiry_type: Literal["Q-01", "Q-02", "Q-03", "Q-04", "Q-05", "Q-06", "Q-07"] | None = None
    reason: str | None = None


def t_set_inquiry_status(ctx: Ctx, a: StatusIn):
    conn, iq = ctx.conn, ctx.inquiry
    if iq["status"] not in ("processing", "awaiting_approval"):
        raise precondition("처리 중(processing·awaiting_approval)인 문의만 상태를 정할 수 있습니다.", {"inquiry_status": iq["status"]})
    target = a.status
    if target in ("answered", "in_progress") and pending_count(conn, iq["id"]) > 0:
        target = "awaiting_approval"
    set_status(conn, iq["id"], target, ctx.now, actor="agent", reason=a.reason, inquiry_type=a.inquiry_type)
    if target == "needs_human":
        add_notification(conn, "needs_human", f"문의 #{iq['id']} 사람 확인 필요", ctx.now, severity="warn",
                         body=a.reason or "", inquiry_id=iq["id"], created_by="system")
    q = db.one(conn, "SELECT status, inquiry_type FROM inquiries WHERE id = ?", (iq["id"],))
    return {"inquiry_id": iq["id"], "status": q["status"], "inquiry_type": q["inquiry_type"]}


# 이름 → (입력 모델, 함수, 변경 도구 여부)
TOOLS = {
    "get_order": (OrderNoIn, t_get_order, False),
    "get_shipment": (OrderNoIn, t_get_shipment, False),
    "get_product": (ProductIn, t_get_product, False),
    "search_product_faq": (FaqIn, t_search_product_faq, False),
    "get_return_request": (ReturnQueryIn, t_get_return_request, False),
    "check_return_eligibility": (EligIn, t_check_return_eligibility, False),
    "calc_refund_amount": (RefundIn, t_calc_refund_amount, False),
    "update_shipping_address": (AddressIn, t_update_shipping_address, True),
    "create_approval": (ApprovalIn, t_create_approval, False),
    "send_reply": (ReplyIn, t_send_reply, True),
    "notify_seller": (NotifyIn, t_notify_seller, False),
    "add_inquiry_log": (LogIn, t_add_inquiry_log, False),
    "set_inquiry_status": (StatusIn, t_set_inquiry_status, False),
}


@router.post("/{tool_name}")
async def call_tool(tool_name: str, request: Request):
    if tool_name not in TOOLS:
        raise not_found("알 수 없는 도구입니다.", {"tool_name": tool_name})
    raw_iid = request.headers.get("x-inquiry-id", "")
    if not raw_iid.strip().isdigit():
        raise validation("X-Inquiry-Id 헤더가 필요합니다.", {"X-Inquiry-Id": "required"})
    raw_run = request.headers.get("x-run-id", "").strip()
    run_id = int(raw_run) if raw_run.isdigit() else None
    try:
        args = await request.json()
    except ValueError:
        args = None
    if args is None:
        args = {}
    if not isinstance(args, dict):
        raise validation("요청 본문은 JSON 객체입니다.", {"_": "object"})
    return await run_in_threadpool(_run_tool, tool_name, int(raw_iid), run_id, args)


def _run_tool(tool_name: str, inquiry_id: int, run_id: int | None, args: dict):
    model, fn, mutating = TOOLS[tool_name]
    err: ApiError | None = None
    result = None
    started = time.perf_counter()
    with db.session(write=True) as conn:
        iq = db.one(conn, "SELECT * FROM inquiries WHERE id = ?", (inquiry_id,))
        if not iq:
            raise not_found("문의를 찾을 수 없습니다.", {"inquiry_id": inquiry_id})
        if run_id is not None and not db.one(conn, "SELECT 1 FROM agent_runs WHERE id = ? AND inquiry_id = ?", (run_id, inquiry_id)):
            run_id = None  # 다른 문의의 run이면 연결하지 않음
        ctx = Ctx(conn, iq, run_id, clock.now_kst(conn))
        conn.execute("SAVEPOINT tool")
        try:
            if mutating and iq["status"] == "closed":
                raise precondition("종료된 문의입니다.", {"inquiry_status": "closed"})
            try:
                parsed = model.model_validate(args)
            except ValidationError as e:
                raise validation("입력 형식이 올바르지 않습니다.", fields_from_pydantic(e.errors()))
            result = fn(ctx, parsed)
            conn.execute("RELEASE tool")
        except Exception as e:
            conn.execute("ROLLBACK TO tool")
            conn.execute("RELEASE tool")
            err = e if isinstance(e, ApiError) else ApiError(500, "INTERNAL", "도구 처리 중 서버 오류", {"type": type(e).__name__})
        ms = int((time.perf_counter() - started) * 1000)
        conn.execute(
            "INSERT INTO tool_calls(run_id, inquiry_id, tool_name, args_json, ok, result_json, error_code, duration_ms, created_at) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            (run_id, inquiry_id, tool_name, db.jdumps(args), 0 if err else 1, db.jdumps(err.body() if err else result),
             err.code if err else None, ms, ctx.now),
        )
        if not err:
            if mutating:
                add_log(conn, inquiry_id, "agent", "tool_call", ctx.log_summary or tool_name, ctx.now, tool_name=tool_name,
                        detail={"args": args})
            if ctx.order_id and not iq["order_id"]:
                conn.execute("UPDATE inquiries SET order_id = ?, updated_at = ? WHERE id = ? AND order_id IS NULL",
                             (ctx.order_id, ctx.now, inquiry_id))
    if err:
        raise err
    return result
