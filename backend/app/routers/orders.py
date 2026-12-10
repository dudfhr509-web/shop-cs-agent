"""주문·반품·상품·당일 출고(api-spec 4장). 1차 7개."""
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from .. import auth, clock, db, policy, templates
from ..common import (add_log, add_message, approval_summary, csv, in_clause, items_summary, mask_name, order_obj,
                      page_params, pending_count, return_obj, set_status)
from ..errors import not_found, precondition
from ..services import approvals as apsvc
from ..services.executor import phase2

router = APIRouter(prefix="/api", tags=["orders"])


@router.get("/orders/{order_no}")
def get_order(order_no: str, user: dict = Depends(auth.seller)):
    with db.session() as conn:
        o = db.one(conn, "SELECT * FROM orders WHERE order_no = ?", (order_no,))
        if not o:
            raise not_found("주문을 찾을 수 없습니다.")
        out = order_obj(conn, o)
        out["returns"] = [return_obj(conn, r) for r in
                          db.all_(conn, "SELECT * FROM return_requests WHERE order_id = ? ORDER BY id", (o["id"],))]
        out["inquiries"] = [
            {"id": q["id"], "status": q["status"], "inquiry_type": q["inquiry_type"], "received_at": q["received_at"]}
            for q in db.all_(conn, "SELECT * FROM inquiries WHERE order_id = ? ORDER BY received_at DESC, id DESC", (o["id"],))
        ]
        return out


@router.post("/orders/{order_no}/relabel-done")
def relabel_done(order_no: str, user: dict = Depends(auth.seller)):
    """라벨 교체 완료 → TPL_ADDRESS_CHANGED 완료 답변, Q-05 문의 closed(D-017). owner·staff 모두."""
    with db.session(write=True) as conn:
        o = db.one(conn, "SELECT * FROM orders WHERE order_no = ?", (order_no,))
        if not o:
            raise not_found("주문을 찾을 수 없습니다.")
        if not o["relabel_required"] or o["status"] != "packed":
            raise precondition("라벨 교체가 필요한 포장완료 주문이 아닙니다.",
                               {"relabel_required": bool(o["relabel_required"]), "order_status": o["status"]})
        now = clock.now_iso(conn)
        conn.execute("UPDATE orders SET relabel_required = 0, updated_at = ? WHERE id = ?", (now, o["id"]))
        cust = db.one(conn, "SELECT * FROM customers WHERE id = ?", (o["customer_id"],))
        address_text = f"{o['address1']} {o['address2']}".strip()
        closed, msgs = [], []
        for q in db.all_(conn, "SELECT * FROM inquiries WHERE order_id = ? AND status IN ('in_progress','awaiting_approval') "
                               "AND inquiry_type = 'Q-05' ORDER BY id", (o["id"],)):
            body = templates.render("TPL_ADDRESS_CHANGED", customer_name=cust["name"], order_no=order_no,
                                    address_text=address_text)
            mid = add_message(conn, inquiry_id=q["id"], customer_id=cust["id"], kind="reply", channel=q["channel"],
                              body=body, now_iso=now, purpose="notice", template_id="TPL_ADDRESS_CHANGED", sent_by="seller")
            add_log(conn, q["id"], "seller", "message_sent", "라벨 교체 완료 → 배송지 변경 완료 안내 발송", now,
                    actor_name=user["username"], detail={"message_id": mid, "template_id": "TPL_ADDRESS_CHANGED"})
            # 완료 안내가 나갔으니 남은 답변 확인 카드는 필요 없다. 환불·반품 등 다른 카드는 남기고 문의도 열어 둔다(D-056).
            for ap in db.all_(conn, "SELECT * FROM approvals WHERE inquiry_id = ? AND kind = 'AP-06' AND status = 'pending'",
                              (q["id"],)):
                apsvc.void(conn, ap, "라벨 교체 완료 안내가 발송됨", now)
            if pending_count(conn, q["id"]) == 0:
                set_status(conn, q["id"], "closed", now, actor="seller", actor_name=user["username"], reason="라벨 교체 완료")
                closed.append(q["id"])
            msgs.append({"inquiry_id": q["id"], "message_id": mid, "template_id": "TPL_ADDRESS_CHANGED"})
        conn.execute("UPDATE notifications SET is_read = 1 WHERE order_id = ? AND kind = 'relabel_required'", (o["id"],))
    return {"order_no": order_no, "relabel_required": False, "closed_inquiry_ids": closed, "messages": msgs}


@router.get("/returns")
def list_returns(status: str | None = None, kind: str | None = None, page: int = 1, size: int = 20,
                 user: dict = Depends(auth.seller)):
    page, size, off = page_params(page, size)
    where, params = [], []
    for col, v in (("status", status), ("kind", kind)):
        vals = csv(v)
        if vals:
            w, p = in_clause(col, vals)
            where.append(w)
            params += p
    cond = (" WHERE " + " AND ".join(where)) if where else ""
    with db.session() as conn:
        total = db.one(conn, f"SELECT COUNT(*) n FROM return_requests{cond}", params)["n"]
        rows = db.all_(conn, f"SELECT * FROM return_requests{cond} ORDER BY created_at DESC, id DESC LIMIT ? OFFSET ?",
                       params + [size, off])
        items = [return_obj(conn, r) for r in rows]
    return {"items": items, "total": total, "page": page, "size": size}


class InspectionIn(BaseModel):
    result: Literal["ok", "defect_confirmed", "customer_damage"]
    note: str | None = Field(default=None, max_length=500)


@router.post("/returns/{return_id}/inspection")
def inspection(return_id: int, body: InspectionIn, user: dict = Depends(auth.seller)):
    with db.session(write=True) as conn:
        r = db.one(conn, "SELECT * FROM return_requests WHERE id = ?", (return_id,))
        if not r:
            raise not_found("반품을 찾을 수 없습니다.")
        if r["kind"] != "return" or body.result == "customer_damage":
            raise phase2("교환 검수·customer_damage는 2차 범위입니다.", kind=r["kind"], result=body.result)
        if r["status"] != "picked_up":
            raise precondition("회수 완료(picked_up) 상태가 아닙니다.", {"return_status": r["status"]})
        now = clock.now_iso(conn)
        conn.execute("UPDATE return_requests SET inspection_result = ?, inspection_note = ?, inspected_at = ?, "
                     "status = 'refund_pending', updated_at = ? WHERE id = ?", (body.result, body.note, now, now, r["id"]))
        r = db.one(conn, "SELECT * FROM return_requests WHERE id = ?", (return_id,))
        inquiry_id = r["inquiry_id"]
        if not inquiry_id:  # api-spec 4장: 이 주문의 가장 최근 미종료 문의
            q = db.one(conn, "SELECT id FROM inquiries WHERE order_id = ? AND status != 'closed' "
                             "ORDER BY received_at DESC, id DESC LIMIT 1", (r["order_id"],))
            inquiry_id = q["id"] if q else None
        if inquiry_id:
            add_log(conn, inquiry_id, "seller", "note", f"{r['return_no']} 검수 결과 입력: {body.result}", now,
                    actor_name=user["username"], detail={"return_no": r["return_no"], "result": body.result, "note": body.note})
        existing = db.one(conn, "SELECT * FROM approvals WHERE return_id = ? AND kind = 'AP-03' AND status = 'pending'", (r["id"],))
        aid = existing["id"] if existing else apsvc.create_ap03(conn, r, inquiry_id, "system", now)
        a = db.one(conn, "SELECT * FROM approvals WHERE id = ?", (aid,))
        return {"return": return_obj(conn, r), "approval": approval_summary(conn, a, clock.now_kst(conn))}


@router.get("/products")
def list_products(category: str | None = None, q: str | None = None, user: dict = Depends(auth.seller)):
    where, params = [], []
    if category:
        where.append("p.category = ?")
        params.append(category)
    if q:
        where.append("p.name LIKE ?")
        params.append(f"%{q}%")
    cond = (" WHERE " + " AND ".join(where)) if where else ""
    with db.session() as conn:
        rows = db.all_(conn, "SELECT p.*, (SELECT COALESCE(SUM(stock),0) FROM product_options o WHERE o.product_id = p.id) total_stock "
                             f"FROM products p{cond} ORDER BY p.id", params)
    return {"items": [{"id": r["id"], "sku_code": r["sku_code"], "name": r["name"], "category": r["category"],
                       "price": r["price"], "is_active": bool(r["is_active"]), "total_stock": r["total_stock"]} for r in rows]}


@router.get("/products/{product_id}")
def get_product(product_id: int, user: dict = Depends(auth.seller)):
    with db.session() as conn:
        p = db.one(conn, "SELECT * FROM products WHERE id = ?", (product_id,))
        if not p:
            raise not_found("상품을 찾을 수 없습니다.")
        opts = db.all_(conn, "SELECT * FROM product_options WHERE product_id = ? ORDER BY id", (product_id,))
        faqs = db.all_(conn, "SELECT * FROM faqs WHERE product_id = ? ORDER BY id", (product_id,))
    return {
        "id": p["id"], "sku_code": p["sku_code"], "name": p["name"], "category": p["category"], "price": p["price"],
        "spec": db.jloads(p["spec_json"], {}), "description": p["description"],
        "options": [{"id": o["id"], "name": o["name"], "extra_price": o["extra_price"], "stock": o["stock"],
                     "restock_note": o["restock_note"]} for o in opts],
        "faqs": [{"id": f["id"], "question": f["question"], "answer": f["answer"]} for f in faqs],
    }


@router.get("/shipping/today")
def shipping_today(user: dict = Depends(auth.seller)):
    with db.session() as conn:
        now = clock.now_kst(conn)
        d = now.date().isoformat()
        cutoff_iso = f"{d}T{policy.SHIPPING_CUTOFF}:00+09:00"
        to_ship = []
        for o in db.all_(conn, "SELECT * FROM orders WHERE status IN ('paid','preparing','packed') AND paid_at < ? "
                               "ORDER BY paid_at, id", (cutoff_iso,)):
            to_ship.append({"order_no": o["order_no"], "status": o["status"], "recipient_name": mask_name(o["recipient_name"]),
                            "address1": o["address1"], "items_summary": items_summary(conn, o["id"]),
                            "relabel_required": bool(o["relabel_required"])})
        excluded = [{"order_no": o["order_no"], "reason": "cancelled", "cancelled_at": o["cancelled_at"]}
                    for o in db.all_(conn, "SELECT * FROM orders WHERE status = 'cancelled' AND shipped_at IS NULL "
                                           "AND substr(cancelled_at, 1, 10) = ? ORDER BY cancelled_at", (d,))]
    return {"date": d, "cutoff": policy.SHIPPING_CUTOFF, "to_ship": to_ship, "excluded": excluded}
