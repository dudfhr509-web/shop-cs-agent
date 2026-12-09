"""알림·감시(api-spec 4장). 1차: 알림 목록, 지금 점검."""
from fastapi import APIRouter, Depends

from .. import auth, db
from ..common import csv, in_clause, notification_obj, page_params
from ..services import monitor

router = APIRouter(prefix="/api", tags=["notifications"], dependencies=[Depends(auth.seller)])


@router.get("/notifications")
def list_notifications(unread: int | None = None, kind: str | None = None, page: int = 1, size: int = 20):
    page, size, off = page_params(page, size)
    where, params = [], []
    if unread is not None:
        where.append("is_read = ?")
        params.append(0 if unread else 1)
    kinds = csv(kind)
    if kinds:
        w, p = in_clause("kind", kinds)
        where.append(w)
        params += p
    cond = (" WHERE " + " AND ".join(where)) if where else ""
    with db.session() as conn:
        total = db.one(conn, f"SELECT COUNT(*) n FROM notifications{cond}", params)["n"]
        unread_count = db.one(conn, "SELECT COUNT(*) n FROM notifications WHERE is_read = 0")["n"]
        rows = db.all_(conn, f"SELECT * FROM notifications{cond} ORDER BY created_at DESC, id DESC LIMIT ? OFFSET ?",
                       params + [size, off])
        items = [notification_obj(conn, n) for n in rows]
    return {"items": items, "total": total, "unread_count": unread_count, "page": page, "size": size}


@router.post("/monitor/run")
def monitor_run():
    with db.session(write=True) as conn:
        return monitor.run(conn)
