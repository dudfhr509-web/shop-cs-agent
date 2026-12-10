"""고객 창 공개 API(api-spec '고객 창 API', D-048). 로그인 없음 — 데모 전용이라 노출 정보를 최소로 한다.

노출: 고객 이름·코드, 고객이 보낸 문의 본문, **실제 발송된**(status=sent) 답변. 전화번호·승인 초안·로그·도구 호출은 없음.
메시지 `id`는 그 고객 대화를 시간순으로 놓은 1부터의 순번(문의 본문과 답변이 서로 다른 테이블이라 합쳐서 매긴다).
`after`는 이 id보다 큰 것만 돌려준다.
"""
from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict, Field

from .. import clock, config, db
from ..common import items_summary
from ..errors import not_found, validation
from ..services.assistant import ORDER_STATUS_KO
from . import clock_api, inquiries

router = APIRouter(prefix="/api/customer", tags=["customer-window"])


class CustomerMessageIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    customer_id: int
    body: str = Field(min_length=1, max_length=2000)
    has_attachment: bool = False
    attachment_note: str | None = Field(default=None, max_length=300)
    demo_at: str | None = None
    order_no: str | None = None  # 내 주문 중 하나(/shop 문의하기). 남의 주문이면 422


def _order_row(conn, o):
    sh = db.one(conn, "SELECT tracking_no, estimated_delivery_date FROM shipments WHERE order_id = ?", (o["id"],))
    return {"order_no": o["order_no"], "ordered_at": o["paid_at"], "items_summary": items_summary(conn, o["id"]),
            "status": o["status"], "status_label": ORDER_STATUS_KO.get(o["status"], o["status"]),
            "tracking_no": sh["tracking_no"] if sh else None,
            "expected_arrival": sh["estimated_delivery_date"] if sh else None, "total_price": o["total_amount"]}


@router.get("/customers/{customer_id}/orders")
def customer_orders(customer_id: int):
    with db.session() as conn:
        if not db.one(conn, "SELECT id FROM customers WHERE id = ?", (customer_id,)):
            raise not_found("고객을 찾을 수 없습니다.", {"customer_id": customer_id})
        rows = db.all_(conn, "SELECT * FROM orders WHERE customer_id = ? ORDER BY paid_at DESC, id DESC", (customer_id,))
        return {"items": [_order_row(conn, o) for o in rows]}


class ClockSet(BaseModel):
    model_config = ConfigDict(extra="forbid")
    now: str | None = None  # None이면 데모 시각 해제


@router.post("/clock")
def set_demo_clock(body: ClockSet):
    """고객 창 데모 영역: 시나리오를 고르면 바로 시각을 맞추고, 되돌린다(D-059). 데모 전용."""
    if body.now:
        clock_api.put_clock(clock_api.ClockIn(now=body.now))
    else:
        clock_api.reset_clock()
    with db.session() as conn:
        info = clock.clock_info(conn)
    return {"now": info["now"], "source": info["source"]}


@router.get("/mode")
def mode():
    return {"fake_mode": config.env("LLM_FAKE") == "1"}


@router.get("/customers")
def customers():
    with db.session() as conn:
        rows = db.all_(conn, "SELECT c.id, c.customer_code, c.name, "
                             "(SELECT COUNT(*) FROM orders o WHERE o.customer_id = c.id) order_count "
                             "FROM customers c ORDER BY c.id")
    return {"items": [dict(r) for r in rows]}


def _timeline(conn, customer_id: int) -> list[dict]:
    items = []
    for q in db.all_(conn, "SELECT id, body, has_attachment, attachment_note, received_at FROM inquiries WHERE customer_id = ?",
                     (customer_id,)):
        items.append({"_rank": 0, "_key": q["id"], "inquiry_id": q["id"], "sent_by": "customer", "body": q["body"],
                      "has_attachment": bool(q["has_attachment"]), "attachment_note": q["attachment_note"],
                      "created_at": q["received_at"]})
    for m in db.all_(conn, "SELECT id, inquiry_id, sent_by, body, created_at FROM messages "
                           "WHERE customer_id = ? AND status = 'sent'", (customer_id,)):
        items.append({"_rank": 1, "_key": m["id"], "inquiry_id": m["inquiry_id"], "sent_by": m["sent_by"], "body": m["body"],
                      "has_attachment": False, "attachment_note": None, "created_at": m["created_at"]})
    items.sort(key=lambda i: (i["created_at"], i["_rank"], i["_key"]))
    for n, i in enumerate(items, start=1):
        i["id"] = n
    return items


def _order_card(conn, order_id, cache: dict):
    """고객에게 이미 보이는 주문 정보만(전화번호·메모 제외). 없으면 None."""
    if not order_id:
        return None
    if order_id not in cache:
        o = db.one(conn, "SELECT id, order_no, status FROM orders WHERE id = ?", (order_id,))
        sh = db.one(conn, "SELECT tracking_no, estimated_delivery_date FROM shipments WHERE order_id = ?", (order_id,))
        cache[order_id] = None if not o else {
            "order_no": o["order_no"], "items_summary": items_summary(conn, o["id"]), "status": o["status"],
            "status_label": ORDER_STATUS_KO.get(o["status"], o["status"]),
            "tracking_no": sh["tracking_no"] if sh else None,
            "expected_arrival": sh["estimated_delivery_date"] if sh else None}
    return cache[order_id]


def _clean(i: dict) -> dict:
    return {k: v for k, v in i.items() if not k.startswith("_")}


@router.post("/messages", status_code=201)
def send_message(body: CustomerMessageIn):
    with db.session() as conn:
        c = db.one(conn, "SELECT id, talktalk_id FROM customers WHERE id = ?", (body.customer_id,))
        if not c:
            raise not_found("고객을 찾을 수 없습니다.", {"customer_id": body.customer_id})
        order_id = None
        if body.order_no:
            o = db.one(conn, "SELECT id FROM orders WHERE order_no = ? AND customer_id = ?", (body.order_no, c["id"]))
            if not o:
                raise validation("이 고객의 주문이 아닙니다.", {"order_no": "not_customers_order"})
            order_id = o["id"]
    if body.demo_at:
        clock_api.put_clock(clock_api.ClockIn(now=body.demo_at))  # 형식 오류는 422
    out = inquiries.create_inquiry_for(inquiries.InquiryIn(
        customer_id=c["id"], channel="talktalk" if c["talktalk_id"] else "qna", body=body.body,
        has_attachment=body.has_attachment, attachment_note=body.attachment_note), order_id=order_id)
    iid = out["inquiry"]["id"]
    with db.session() as conn:
        mid = next(i["id"] for i in _timeline(conn, c["id"]) if i["sent_by"] == "customer" and i["inquiry_id"] == iid)
    return {"inquiry_id": iid, "message_id": mid}


@router.get("/conversations/{customer_id}/messages")
def conversation(customer_id: int, after: int = Query(0, ge=0)):
    with db.session() as conn:
        if not db.one(conn, "SELECT id FROM customers WHERE id = ?", (customer_id,)):
            raise not_found("고객을 찾을 수 없습니다.", {"customer_id": customer_id})
        items = _timeline(conn, customer_id)
        order_of = {r["id"]: r["order_id"] for r in db.all_(conn, "SELECT id, order_id FROM inquiries WHERE customer_id = ?", (customer_id,))}
        cache: dict = {}
        for i in items:
            i["order"] = _order_card(conn, order_of.get(i["inquiry_id"]), cache)
        last = db.one(conn, "SELECT status FROM inquiries WHERE customer_id = ? ORDER BY id DESC LIMIT 1", (customer_id,))
    return {"items": [_clean(i) for i in items if i["id"] > after], "inquiry_status": last["status"] if last else None}
