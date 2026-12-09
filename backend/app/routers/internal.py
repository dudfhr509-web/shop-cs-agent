"""내부 API(agent → backend, X-Service-Token, api-spec 5장). 1차: context, agent-runs."""
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from .. import auth, clock, db, policy
from ..common import add_log, add_notification, items_summary, run_obj, set_status
from ..errors import not_found, precondition

router = APIRouter(prefix="/api/internal", tags=["internal"], dependencies=[Depends(auth.service)])


@router.get("/inquiries/{inquiry_id}/context")
def context(inquiry_id: int):
    with db.session() as conn:
        q = db.one(conn, "SELECT * FROM inquiries WHERE id = ?", (inquiry_id,))
        if not q:
            raise not_found("문의를 찾을 수 없습니다.")
        c = db.one(conn, "SELECT id, name FROM customers WHERE id = ?", (q["customer_id"],))
        parent_body = None
        if q["parent_inquiry_id"]:
            p = db.one(conn, "SELECT body FROM inquiries WHERE id = ?", (q["parent_inquiry_id"],))
            parent_body = p["body"] if p else None
        orders = db.all_(conn, "SELECT * FROM orders WHERE customer_id = ? ORDER BY paid_at DESC, id DESC LIMIT 3", (q["customer_id"],))
        now_dt = clock.now_kst(conn)
        paused = db.get_setting(conn, "agent_paused_date") == clock.real_now().date().isoformat()  # LLM 날짜는 실제 시각
        return {
            "inquiry": {"id": q["id"], "channel": q["channel"], "body": q["body"], "has_attachment": bool(q["has_attachment"]),
                        "attachment_note": q["attachment_note"], "received_at": q["received_at"],
                        "risk_flags": db.jloads(q["risk_flags_json"], []), "clarification_count": q["clarification_count"],
                        "parent_inquiry_id": q["parent_inquiry_id"], "parent_body": parent_body},
            "customer": {"id": c["id"], "name": c["name"]},
            "recent_orders": [
                {"order_no": o["order_no"], "status": o["status"], "items_summary": items_summary(conn, o["id"], detailed=True),
                 "total_amount": o["total_amount"], "paid_at": o["paid_at"], "shipped_at": o["shipped_at"],
                 "delivered_at": o["delivered_at"]} for o in orders
            ],
            "policy": policy.as_dict(),
            "now": clock.iso(now_dt),
            "clock": clock.clock_brief(now_dt),
            "agent_paused": paused,
        }


class RunPatch(BaseModel):
    status: Literal["running", "succeeded", "failed", "skipped"]
    llm_calls: int | None = None
    fake_mode: bool | None = None
    models_used: list[str] | None = None
    final_message: str | None = None
    error_code: str | None = None
    error_message: str | None = None


@router.patch("/agent-runs/{run_id}")
def patch_run(run_id: int, body: RunPatch):
    with db.session(write=True) as conn:
        r = db.one(conn, "SELECT * FROM agent_runs WHERE id = ?", (run_id,))
        if not r:
            raise not_found("run을 찾을 수 없습니다.")
        if r["status"] in ("succeeded", "failed", "skipped"):
            raise precondition("이미 끝난 run입니다.", {"run_status": r["status"]})
        now = clock.now_iso(conn)
        iid = r["inquiry_id"]
        sets = {"status": body.status}
        if body.llm_calls is not None:
            sets["llm_calls"] = body.llm_calls
        if body.fake_mode is not None:
            sets["fake_mode"] = int(body.fake_mode)
        if body.models_used is not None:
            sets["models_used"] = ",".join(body.models_used)
        for k in ("final_message", "error_code", "error_message"):
            v = getattr(body, k)
            if v is not None:
                sets[k] = v
        if body.status == "running":
            sets["started_at"] = r["started_at"] or now
        else:
            sets["finished_at"] = now
        conn.execute(f"UPDATE agent_runs SET {', '.join(f'{k} = ?' for k in sets)} WHERE id = ?", [*sets.values(), run_id])

        q = db.one(conn, "SELECT status FROM inquiries WHERE id = ?", (iid,))
        if body.status == "running":
            set_status(conn, iid, "processing", now, actor="system", reason=f"run {run_id} 시작")
            add_log(conn, iid, "system", "run_started", f"에이전트 처리 시작(run {run_id})", now, detail={"run_id": run_id})
        elif body.status == "succeeded":
            if q["status"] == "processing":
                set_status(conn, iid, "needs_human", now, actor="system", reason="처리 종료 시 상태 미정")
                add_notification(conn, "needs_human", f"문의 #{iid} 사람 확인 필요", now, severity="warn",
                                 body="에이전트가 상태를 정하지 않고 끝났습니다.", inquiry_id=iid, created_by="system")
            add_log(conn, iid, "system", "run_finished", f"에이전트 처리 끝(run {run_id}, LLM {body.llm_calls or 0}회)", now,
                    detail={"run_id": run_id, "status": "succeeded"})
        elif body.status == "failed":
            set_status(conn, iid, "needs_human", now, actor="system", reason=f"run 실패 {body.error_code or ''}".strip())
            add_notification(conn, "agent_failed", f"문의 #{iid} 에이전트 처리 실패", now, severity="warn",
                             body=f"{body.error_code or ''} {body.error_message or ''}".strip(), inquiry_id=iid, created_by="system")
            add_log(conn, iid, "system", "run_finished", f"에이전트 처리 실패(run {run_id}, {body.error_code})", now,
                    detail={"run_id": run_id, "status": "failed", "error_code": body.error_code})
        else:  # skipped
            set_status(conn, iid, "received", now, actor="system", reason=f"자동 처리 보류 {body.error_code or ''}".strip())
            d = clock.real_now().date().isoformat()
            add_notification(conn, "agent_paused", "오늘 자동 처리가 보류되었습니다", now, severity="critical",
                             body=body.error_code or "", inquiry_id=iid, created_by="system", dedupe_key=f"agent_paused:{d}")
            add_log(conn, iid, "system", "run_finished", f"에이전트 처리 보류(run {run_id})", now,
                    detail={"run_id": run_id, "status": "skipped"})
        r = db.one(conn, "SELECT * FROM agent_runs WHERE id = ?", (run_id,))
        q = db.one(conn, "SELECT status FROM inquiries WHERE id = ?", (iid,))
        return {"run": run_obj(r), "inquiry_status": q["status"]}


# ---------------------------------------------------------------- A-04 셀러 비서 (api-spec 5-2)
@router.get("/assistant-turns/{turn_id}/context")
def assistant_context(turn_id: int):
    from ..services import assistant as asvc

    with db.session() as conn:
        t = db.one(conn, "SELECT * FROM assistant_turns WHERE id = ?", (turn_id,))
        if not t:
            raise not_found("비서 턴을 찾을 수 없습니다.", {"turn_id": turn_id})
        if t["status"] not in ("queued", "running"):
            raise precondition("이미 끝난 비서 턴입니다.", {"turn_status": t["status"]})
        return asvc.context(conn, t)


class TurnPatch(BaseModel):
    status: Literal["running", "succeeded", "failed"]
    llm_calls: int | None = None
    fake_mode: bool | None = None
    models_used: list[str] | None = None
    answer: str | None = None
    actions: list | None = None
    error_code: str | None = None
    error_message: str | None = None


@router.patch("/assistant-turns/{turn_id}")
def patch_assistant_turn(turn_id: int, body: TurnPatch):
    from ..services import assistant as asvc

    with db.session(write=True) as conn:
        t = db.one(conn, "SELECT * FROM assistant_turns WHERE id = ?", (turn_id,))
        if not t:
            raise not_found("비서 턴을 찾을 수 없습니다.", {"turn_id": turn_id})
        if t["status"] in ("succeeded", "failed"):
            raise precondition("이미 끝난 비서 턴입니다.", {"turn_status": t["status"]})
        now = clock.now_iso(conn)
        llm = body.llm_calls if body.llm_calls is not None else t["llm_calls"]
        if body.status == "running":
            conn.execute("UPDATE assistant_turns SET status = 'running', started_at = COALESCE(started_at, ?) WHERE id = ?",
                         (now, turn_id))
        elif body.status == "succeeded" and body.answer is not None:
            actions = asvc.filter_actions(conn, t, body.actions)
            asvc.finish(conn, turn_id, status="succeeded", answer=body.answer, raw_answer=body.answer, actions=actions,
                        llm_calls=llm, models_used=body.models_used, error=None, now=now)
        elif body.status == "succeeded":  # answer 없음 = 턴 상한(MAX_LLM_CALLS) → 규칙 요약
            text, actions = asvc.max_calls_summary(conn, t)
            code = body.error_code or "MAX_LLM_CALLS"
            asvc.finish(conn, turn_id, status="succeeded", answer=text, raw_answer=None, actions=actions, llm_calls=llm,
                        models_used=body.models_used, now=now,
                        error={"code": code, "message": "이번 질문에 쓸 수 있는 호출 수를 모두 썼습니다.", "retryable": False})
        else:
            b = asvc.budget(conn, t["user_id"], t["role"])
            asvc.finish(conn, turn_id, status="failed", answer=None, raw_answer=None, actions=[], llm_calls=llm,
                        models_used=body.models_used, now=now,
                        error={"code": body.error_code or "INTERNAL",
                               "message": body.error_message or "비서 처리 중 오류가 났습니다.", "retryable": asvc.has_budget(b)})
        t = db.one(conn, "SELECT id, status FROM assistant_turns WHERE id = ?", (turn_id,))
        return {"turn": {"id": t["id"], "status": t["status"]}}
