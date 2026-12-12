"""문의·고객(api-spec 2장). 1차: 목록, 등록, 상세, 고객 목록."""
from typing import Literal

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, Field

from .. import auth, clock, db
from ..common import (approval_summary, csv, in_clause, inquiry_obj, log_obj, mask_phone, message_obj, order_obj,
                      page_params, return_obj, run_obj, tool_call_obj)
from ..errors import not_found
from ..services import agent_client, guard

router = APIRouter(prefix="/api", tags=["inquiries"], dependencies=[Depends(auth.seller)])


@router.get("/inquiries")
def list_inquiries(status: str | None = None, inquiry_type: str | None = None, channel: str | None = None,
                   q: str | None = None, has_pending_approval: int | None = None, page: int = 1, size: int = 20):
    page, size, off = page_params(page, size)
    where, params = [], []
    for col, v in (("i.status", status), ("i.inquiry_type", inquiry_type), ("i.channel", channel)):
        vals = csv(v)
        if vals:
            w, p = in_clause(col, vals)
            where.append(w)
            params += p
    if q:
        where.append("(i.body LIKE ? OR c.name LIKE ? OR o.order_no LIKE ?)")
        params += [f"%{q}%"] * 3
    if has_pending_approval is not None:
        op = "EXISTS" if has_pending_approval else "NOT EXISTS"
        where.append(f"{op} (SELECT 1 FROM approvals a WHERE a.inquiry_id = i.id AND a.status = 'pending')")
    sql_from = ("FROM inquiries i JOIN customers c ON c.id = i.customer_id LEFT JOIN orders o ON o.id = i.order_id"
                + (" WHERE " + " AND ".join(where) if where else ""))
    with db.session() as conn:
        total = db.one(conn, f"SELECT COUNT(*) n {sql_from}", params)["n"]
        rows = db.all_(conn, f"SELECT i.* {sql_from} ORDER BY i.received_at DESC, i.id DESC LIMIT ? OFFSET ?",
                       params + [size, off])
        items = [inquiry_obj(conn, r) for r in rows]
    return {"items": items, "total": total, "page": page, "size": size}


class InquiryIn(BaseModel):
    customer_id: int
    channel: Literal["talktalk", "qna", "phone"]
    body: str = Field(min_length=1, max_length=2000)
    has_attachment: bool = False
    attachment_note: str | None = Field(default=None, max_length=300)
    parent_inquiry_id: int | None = None
    auto_process: bool = True


@router.post("/inquiries", status_code=status.HTTP_201_CREATED)
def create_inquiry(body: InquiryIn):
    return create_inquiry_for(body)


def create_inquiry_for(body: InquiryIn, order_id: int | None = None):
    """문의 등록 본체. order_id는 고객 창(/shop)처럼 주문이 미리 정해진 경우 INSERT 때 같이 넣는다(agent가 먼저 읽는 경합 방지)."""
    with db.session(write=True) as conn:
        if not db.one(conn, "SELECT id FROM customers WHERE id = ?", (body.customer_id,)):
            raise not_found("고객을 찾을 수 없습니다.", {"customer_id": body.customer_id})
        if body.parent_inquiry_id and not db.one(conn, "SELECT id FROM inquiries WHERE id = ?", (body.parent_inquiry_id,)):
            raise not_found("앞 문의를 찾을 수 없습니다.", {"parent_inquiry_id": body.parent_inquiry_id})
        now = clock.now_iso(conn)
        cur = conn.execute(
            "INSERT INTO inquiries(customer_id, parent_inquiry_id, order_id, channel, body, has_attachment, attachment_note, "
            "status, risk_flags_json, risk_matches_json, received_at, updated_at) VALUES (?,?,?,?,?,?,?, 'received', ?, ?, ?, ?)",
            (body.customer_id, body.parent_inquiry_id, order_id, body.channel, body.body, int(body.has_attachment),
             body.attachment_note, db.jdumps(guard.detect_risks(body.body)), db.jdumps(guard.detect_risk_matches(body.body)), now, now),
        )
        iid = cur.lastrowid
        run_id = None
        if body.auto_process:
            run_id = conn.execute(
                "INSERT INTO agent_runs(inquiry_id, trigger, status, created_at) VALUES (?, 'auto', 'queued', ?)", (iid, now)
            ).lastrowid
    # COMMIT 뒤에 agent 호출(D-029)
    agent_error = None
    run = None
    if run_id:
        agent_error = agent_client.start_run(run_id, iid, "auto")
        run = {"id": run_id, "status": "queued"}
        if agent_error:
            with db.session(write=True) as conn:
                now = clock.now_iso(conn)
                conn.execute(
                    "UPDATE agent_runs SET status = 'failed', error_code = ?, error_message = ?, finished_at = ? WHERE id = ?",
                    (agent_error, "agent 서비스에 연결하지 못했습니다.", now, run_id),
                )
            run["status"] = "failed"
    with db.session() as conn:
        q = db.one(conn, "SELECT * FROM inquiries WHERE id = ?", (iid,))
        return {"inquiry": inquiry_obj(conn, q, detail=True), "run": run, "agent_error": agent_error}


@router.get("/inquiries/{inquiry_id}")
def get_inquiry(inquiry_id: int):
    with db.session() as conn:
        q = db.one(conn, "SELECT * FROM inquiries WHERE id = ?", (inquiry_id,))
        if not q:
            raise not_found("문의를 찾을 수 없습니다.")
        now = clock.now_kst(conn)
        c = db.one(conn, "SELECT * FROM customers WHERE id = ?", (q["customer_id"],))
        order = None
        if q["order_id"]:
            o = db.one(conn, "SELECT * FROM orders WHERE id = ?", (q["order_id"],))
            order = order_obj(conn, o) if o else None
        runs = db.all_(conn, "SELECT * FROM agent_runs WHERE inquiry_id = ? ORDER BY id DESC", (inquiry_id,))
        if runs:
            tcs = db.all_(conn, "SELECT * FROM tool_calls WHERE inquiry_id = ? AND run_id = ? ORDER BY id",
                          (inquiry_id, runs[0]["id"]))
        else:
            tcs = db.all_(conn, "SELECT * FROM tool_calls WHERE inquiry_id = ? ORDER BY id", (inquiry_id,))
        msgs = db.all_(conn, "SELECT * FROM messages WHERE inquiry_id = ? ORDER BY created_at, id", (inquiry_id,))
        logs = db.all_(conn, "SELECT * FROM inquiry_logs WHERE inquiry_id = ? ORDER BY created_at, id", (inquiry_id,))
        aps = db.all_(conn, "SELECT * FROM approvals WHERE inquiry_id = ? ORDER BY id", (inquiry_id,))
        # D-026: 이 문의의 반품 + 이 문의 주문의 반품
        rets = db.all_(conn, "SELECT * FROM return_requests WHERE inquiry_id = ? OR (? IS NOT NULL AND order_id = ?) ORDER BY id",
                       (inquiry_id, q["order_id"], q["order_id"]))
        return {
            "inquiry": inquiry_obj(conn, q, detail=True),
            "customer": {"id": c["id"], "name": c["name"], "phone": mask_phone(c["phone"]), "talktalk_id": c["talktalk_id"]},
            "order": order,
            "runs": [run_obj(r) for r in runs],
            "tool_calls": [tool_call_obj(t) for t in tcs],
            "messages": [message_obj(m) for m in msgs],
            "logs": [log_obj(l) for l in logs],
            "approvals": [approval_summary(conn, a, now) for a in aps],
            "returns": [return_obj(conn, r) for r in rets],
        }


@router.get("/customers")
def list_customers(q: str | None = None):
    sql = ("SELECT c.*, (SELECT COUNT(*) FROM orders o WHERE o.customer_id = c.id) order_count FROM customers c")
    params = []
    if q:
        sql += " WHERE c.name LIKE ? OR c.customer_code LIKE ? OR c.talktalk_id LIKE ? OR c.store_account_id LIKE ?"
        params = [f"%{q}%"] * 4
    sql += " ORDER BY c.id LIMIT 100"
    with db.session() as conn:
        rows = db.all_(conn, sql, params)
    return {"items": [
        {"id": r["id"], "customer_code": r["customer_code"], "name": r["name"], "phone": mask_phone(r["phone"]),
         "talktalk_id": r["talktalk_id"], "store_account_id": r["store_account_id"], "order_count": r["order_count"]}
        for r in rows
    ]}
