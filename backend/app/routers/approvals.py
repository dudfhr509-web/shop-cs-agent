"""승인 카드(api-spec 3장)."""
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from .. import auth, clock, db
from ..common import approval_summary, csv, in_clause, page_params
from ..errors import ApiError, not_found
from ..services import approvals as apsvc
from ..services import executor

router = APIRouter(prefix="/api/approvals", tags=["approvals"])


@router.get("")
def list_approvals(status: str = "pending", kind: str | None = None, page: int = 1, size: int = 20,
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
        now = clock.now_kst(conn)
        total = db.one(conn, f"SELECT COUNT(*) n FROM approvals{cond}", params)["n"]
        rows = db.all_(conn, f"SELECT * FROM approvals{cond} ORDER BY created_at, id LIMIT ? OFFSET ?", params + [size, off])
        items = [approval_summary(conn, a, now) for a in rows]
    return {"items": items, "total": total, "page": page, "size": size}


@router.get("/{approval_id}")
def get_approval(approval_id: int, user: dict = Depends(auth.seller)):
    with db.session() as conn:
        a = db.one(conn, "SELECT * FROM approvals WHERE id = ?", (approval_id,))
        if not a:
            raise not_found("승인 카드를 찾을 수 없습니다.")
        return apsvc.detail(conn, a, clock.now_kst(conn))


class DecisionIn(BaseModel):
    decision: Literal["approve", "reject"]
    edits: dict | None = None
    note: str | None = None
    reject_reason: str | None = None
    reply_body: str | None = None


@router.post("/{approval_id}/decision")
def decide(approval_id: int, body: DecisionIn, user: dict = Depends(auth.seller)):
    with db.session(write=True) as conn:
        a = db.one(conn, "SELECT * FROM approvals WHERE id = ?", (approval_id,))
        if not a:
            raise not_found("승인 카드를 찾을 수 없습니다.")
        edits = executor.validate(conn, a, user, body.decision, body.edits)
        diff = executor.recheck_state(conn, a)
        if diff:  # E-06: stale 저장은 커밋하고(세션 정상 종료), 409는 세션 밖에서 돌려준다
            executor.mark_stale(conn, a, user, diff, clock.iso(clock.now_kst(conn)))
            out = None
        else:
            out = executor.execute(conn, a, user, edits, body.note)
    if diff:
        raise ApiError(409, "STATE_CHANGED", "승인 대기 중 주문·반품 상태가 바뀌어 카드를 취소했습니다. 실행하지 않았습니다.",
                       {"approval_id": approval_id, **diff})
    with db.session() as conn:
        a = db.one(conn, "SELECT * FROM approvals WHERE id = ?", (approval_id,))
        return {"approval": apsvc.detail(conn, a, clock.now_kst(conn)), **out}
