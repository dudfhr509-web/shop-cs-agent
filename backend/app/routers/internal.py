"""내부 API(agent → backend, X-Service-Token, api-spec 5장). 1차: context, agent-runs."""
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from .. import auth, clock, config, db, policy
from ..common import add_log, add_notification, items_summary, run_obj, set_status
from ..errors import not_found, precondition, validation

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


# ---------------------------------------------------------------- 실제 LLM 호출 예약·결과·중지 (api-spec 5장, D-037)
class LlmReserveIn(BaseModel):
    run_id: int | None = None
    turn_id: int | None = None
    external: bool = False  # A-05 외부 응대(문의·비서 턴이 아님)
    model: str = Field(min_length=1, max_length=200)


def _limit(name: str, default: int) -> int:
    try:
        return int(config.env(name, str(default)))
    except ValueError:
        return default


@router.post("/llm-calls")
def reserve_llm_call(body: LlmReserveIn):
    """실제 LLM 호출 1회 예약. KST 실제 날짜 기준, 예약하면 결과와 무관하게 1회로 센다. 몫끼리 빌려 쓰지 않는다."""
    if (body.run_id is not None) + (body.turn_id is not None) + bool(body.external) != 1:
        raise validation("run_id, turn_id, external 중 하나만 보내 주세요.",
                         {"run_id": "one_of", "turn_id": "one_of", "external": "one_of"})
    real = clock.real_now()
    today = real.date().isoformat()
    with db.session(write=True) as conn:
        user_id = inquiry_id = None
        if body.run_id is not None:
            r = db.one(conn, "SELECT * FROM agent_runs WHERE id = ?", (body.run_id,))
            if not r:
                raise not_found("run을 찾을 수 없습니다.", {"run_id": body.run_id})
            agent, is_reserve, inquiry_id = "A-01", r["trigger"] == "reprocess", r["inquiry_id"]
        elif body.turn_id is not None:
            t = db.one(conn, "SELECT * FROM assistant_turns WHERE id = ?", (body.turn_id,))
            if not t:
                raise not_found("비서 턴을 찾을 수 없습니다.", {"turn_id": body.turn_id})
            agent, is_reserve, user_id = "A-04", False, t["user_id"]
        else:
            agent, is_reserve = "A-05", False
        custom = body.model.startswith("custom:")  # 개인 엔드포인트는 OpenRouter 한도와 따로 센다(D-074)

        total_limit = _limit("LLM_DAILY_LIMIT", 45)
        agent_limit = _limit("AGENT_DAILY_LIMIT", 30)
        assistant_limit = _limit("ASSISTANT_DAILY_LIMIT", 12)
        staff_limit = _limit("ASSISTANT_STAFF_DAILY_LIMIT", 6)
        reserve_limit = max(total_limit - agent_limit - assistant_limit, 0)

        def count(where: str = "", params: tuple = (), provider: str = "openrouter"):
            return db.one(conn, f"SELECT COUNT(*) n FROM llm_calls WHERE kst_date = ? AND provider = ?{where}",
                          (today, provider, *params))["n"]

        if custom:
            custom_limit = _limit("LLM_CUSTOM_DAILY_LIMIT", 200)
            used = count(provider="custom")
            if used >= custom_limit:
                return {"allowed": False, "reason": "custom_daily_limit", "used_today": used, "limit": custom_limit}
            checks, total, total_limit = [], used, custom_limit
        else:
            total = count()
            checks = [("daily_limit", total, total_limit)]
        if custom:
            pass  # 개인 엔드포인트는 custom 한도만 본다
        elif agent == "A-05":
            checks.append(("external_limit", count(" AND agent = 'A-05'"), _limit("EXTERNAL_DAILY_LIMIT", 10)))
        elif agent == "A-01" and not is_reserve:
            checks.append(("agent_limit", count(" AND agent = 'A-01' AND is_reserve = 0"), agent_limit))
        elif agent == "A-01":
            checks.append(("reserve_limit", count(" AND agent = 'A-01' AND is_reserve = 1"), reserve_limit))
        else:
            checks.append(("assistant_limit", count(" AND agent = 'A-04'"), assistant_limit))
            if t["role"] == "staff":
                checks.append(("staff_limit", count(" AND agent = 'A-04' AND user_id = ?", (user_id,)), staff_limit))
        for reason, used, limit in checks:
            if used >= limit:
                return {"allowed": False, "reason": reason, "used_today": used, "limit": limit}
        paused_key = "agent_paused_date" if agent == "A-01" else "assistant_paused_date"
        if agent != "A-05" and not custom and db.get_setting(conn, paused_key) == today:
            return {"allowed": False, "reason": "paused", "used_today": total, "limit": total_limit}

        now = clock.iso(real)
        cid = conn.execute(
            "INSERT INTO llm_calls(agent, is_reserve, run_id, inquiry_id, turn_id, user_id, model, provider, kst_date, result, "
            "created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?, 'reserved', ?, ?)",
            (agent, int(is_reserve), body.run_id, inquiry_id, body.turn_id, user_id, body.model,
             "custom" if custom else "openrouter", today, now, now)).lastrowid
        return {"allowed": True, "call_id": cid, "agent": agent, "is_reserve": is_reserve, "used_today": total + 1,
                "limit": total_limit}


class LlmResultIn(BaseModel):
    result: Literal["ok", "error", "rate_limited"]
    model: str | None = Field(default=None, min_length=1, max_length=200)


@router.patch("/llm-calls/{call_id}")
def finish_llm_call(call_id: int, body: LlmResultIn):
    with db.session(write=True) as conn:
        if not db.one(conn, "SELECT id FROM llm_calls WHERE id = ?", (call_id,)):
            raise not_found("LLM 호출 기록을 찾을 수 없습니다.", {"call_id": call_id})
        conn.execute("UPDATE llm_calls SET result = ?, model = COALESCE(?, model), updated_at = ? WHERE id = ?",
                     (body.result, body.model, clock.iso(clock.real_now()), call_id))
        return {"id": call_id, "result": body.result}


class PauseIn(BaseModel):
    reason: str = Field(min_length=1, max_length=100)
    detail: str | None = Field(default=None, max_length=300)
    scope: Literal["agent", "assistant"] = "agent"


@router.post("/agent-pause")
def agent_pause(body: PauseIn):
    """오늘 자동 처리 중지(E-02). 다음 날 자동 해제(저장한 날짜가 오늘이 아니면 중지 아님)."""
    today = clock.real_now().date().isoformat()
    with db.session(write=True) as conn:
        now = clock.now_iso(conn)
        if body.scope == "assistant":
            db.set_setting(conn, "assistant_paused_date", today, now)
            add_notification(conn, "agent_paused", "셀러 비서 규칙 모드 전환", now, severity="warn",
                             body=f"{body.reason} {body.detail or ''}".strip(), created_by="system",
                             dedupe_key=f"assistant_paused:{today}")
        else:
            db.set_setting(conn, "agent_paused_date", today, now)
            add_notification(conn, "agent_paused", "오늘 자동 처리가 중지되었습니다", now, severity="critical",
                             body=f"{body.reason} {body.detail or ''}".strip(), created_by="system",
                             dedupe_key=f"agent_paused:{today}")
    return {"paused_date": today}
