"""A-04 셀러 비서(api-spec 4-2). 턴 만들기 + 이벤트 폴링(D-036)."""
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field

from .. import auth, clock, db
from ..errors import ApiError, not_found, validation
from ..services import agent_client
from ..services import assistant as asvc

router = APIRouter(prefix="/api/assistant", tags=["assistant"])

Page = Literal["inquiries", "inquiry_detail", "approvals", "approval_detail", "order_detail", "returns", "products",
               "notifications", "shipping_today"]


class PageContext(BaseModel):
    model_config = ConfigDict(extra="forbid")
    page: Page
    order_no: str | None = None
    inquiry_id: int | None = None
    approval_id: int | None = None
    return_no: str | None = None
    product_id: int | None = None


class TurnIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    message: str = Field(min_length=1, max_length=500)
    page_context: PageContext | None = None
    conversation_id: int | None = None


@router.post("/turns", status_code=202)
def create_turn(body: TurnIn, user: dict = Depends(auth.seller)):
    message = body.message.strip()
    if not message:
        raise validation("메시지를 입력해 주세요.", {"message": "required"})
    with db.session(write=True) as conn:
        now = clock.now_iso(conn)
        if body.conversation_id is not None:
            cv = db.one(conn, "SELECT * FROM assistant_conversations WHERE id = ? AND user_id = ?",
                        (body.conversation_id, user["id"]))
            if not cv:
                raise not_found("대화를 찾을 수 없습니다.", {"conversation_id": body.conversation_id})
            cid = cv["id"]
        else:
            cid = None
        busy = db.one(conn, "SELECT id FROM assistant_turns WHERE user_id = ? AND status IN ('queued','running')", (user["id"],))
        if busy:
            raise ApiError(409, "CONFLICT", "이전 질문을 처리하고 있습니다. 끝난 뒤 다시 보내 주세요.", {"turn_id": busy["id"]})
        if cid is None:
            cid = conn.execute("INSERT INTO assistant_conversations(user_id, created_at, last_turn_at) VALUES (?,?,?)",
                               (user["id"], now, now)).lastrowid
        else:
            conn.execute("UPDATE assistant_conversations SET last_turn_at = ? WHERE id = ?", (now, cid))
        pc = asvc.clean_page_context(conn, body.page_context.model_dump() if body.page_context else None)
        b = asvc.budget(conn, user["id"], user["role"])
        mode = asvc.decide_mode(conn, b)
        tid = conn.execute(
            "INSERT INTO assistant_turns(conversation_id, user_id, role, message, page_context_json, request_detected, mode, "
            "status, created_at) VALUES (?,?,?,?,?,?,?, 'queued', ?)",
            (cid, user["id"], user["role"], message, db.jdumps(pc) if pc else None, int(asvc.request_detected(message)),
             mode, now)).lastrowid
        asvc.add_event(conn, tid, "turn_started", {"turn_id": tid, "mode": mode, "budget": b}, now)
        asvc.run_prefetch(conn, tid, pc, message)
        if mode == "rule":
            conn.execute("UPDATE assistant_turns SET started_at = ? WHERE id = ?", (now, tid))
            asvc.rule_answer(conn, db.one(conn, "SELECT * FROM assistant_turns WHERE id = ?", (tid,)), now)
    if mode != "rule":
        code = agent_client.start_assistant_turn(tid)
        if code:
            with db.session(write=True) as conn:
                t = db.one(conn, "SELECT * FROM assistant_turns WHERE id = ?", (tid,))
                if t["status"] in ("queued", "running"):  # agent가 이미 끝냈으면 그대로
                    b = asvc.budget(conn, t["user_id"], t["role"])
                    asvc.finish(conn, tid, status="failed", answer=None, raw_answer=None, actions=[], llm_calls=t["llm_calls"],
                                models_used=None, now=clock.now_iso(conn),
                                error={"code": code, "message": "비서 서비스에 연결하지 못했습니다. 잠시 후 다시 시도해 주세요.",
                                       "retryable": asvc.has_budget(b)})
    with db.session() as conn:
        t = db.one(conn, "SELECT id, conversation_id, mode, status FROM assistant_turns WHERE id = ?", (tid,))
    return {"turn_id": t["id"], "conversation_id": t["conversation_id"], "mode": t["mode"], "status": t["status"]}


@router.get("/turns/{turn_id}/events")
def events(turn_id: int, after: int = 0, user: dict = Depends(auth.seller)):
    with db.session() as conn:
        t = db.one(conn, "SELECT * FROM assistant_turns WHERE id = ? AND user_id = ?", (turn_id, user["id"]))
        if not t:
            raise not_found("비서 턴을 찾을 수 없습니다.", {"turn_id": turn_id})
        rows = db.all_(conn, "SELECT seq, type, data_json, created_at FROM assistant_events WHERE turn_id = ? AND seq > ? ORDER BY seq",
                       (turn_id, max(after, 0)))
        done = db.one(conn, "SELECT 1 FROM assistant_events WHERE turn_id = ? AND type = 'turn_done'", (turn_id,)) is not None
        last = db.one(conn, "SELECT COALESCE(MAX(seq), 0) n FROM assistant_events WHERE turn_id = ?", (turn_id,))["n"]
    return {"turn_id": t["id"], "status": t["status"], "mode": t["mode"], "done": done,
            "next_after": max(last, after) if not rows else rows[-1]["seq"],
            "events": [{"seq": r["seq"], "type": r["type"], "data": db.jloads(r["data_json"], {}), "created_at": r["created_at"]}
                       for r in rows]}
