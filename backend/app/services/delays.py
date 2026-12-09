"""지연 배송 판정(mcp-도구-목록 22번). A-04 list_delayed_shipments와 2차 A-03 R1·R2가 같은 함수를 쓴다."""
from datetime import date, timedelta

from .. import clock, db, policy
from ..common import items_brief

UNSHIPPED_BUSINESS_DAYS = 2
STUCK_HOURS = 24


def business_days_between(paid: date, today: date) -> int:
    """결제일 다음 날부터 오늘까지 영업일(토·일 제외) 수."""
    n, d = 0, paid + timedelta(days=1)
    while d <= today:
        if d.weekday() < 5:
            n += 1
        d += timedelta(days=1)
    return n


def unshipped(conn, now_dt) -> list[dict]:
    out = []
    marks = ",".join("?" * len(policy.PRE_SHIP_STATUSES))
    for o in db.all_(conn, f"SELECT o.*, c.name cname FROM orders o JOIN customers c ON c.id = o.customer_id "
                           f"WHERE o.status IN ({marks}) ORDER BY o.paid_at, o.id", policy.PRE_SHIP_STATUSES):
        paid = clock.parse(o["paid_at"])
        if paid > now_dt:
            continue
        bd = business_days_between(paid.date(), now_dt.date())
        if bd > UNSHIPPED_BUSINESS_DAYS:
            out.append({"rule": "unshipped", "order_no": o["order_no"], "customer_name": o["cname"],
                        "items_summary": items_brief(conn, o["id"]), "order_status": o["status"], "paid_at": o["paid_at"],
                        "business_days_since_paid": bd, "tracking_no": None, "current_location": None,
                        "last_event_at": None, "hours_since_last_event": None})
    return out


def stuck(conn, now_dt) -> list[dict]:
    out = []
    for o in db.all_(conn, "SELECT o.*, c.name cname, s.tracking_no, s.current_location, s.last_event_at, s.status sstatus "
                           "FROM orders o JOIN customers c ON c.id = o.customer_id JOIN shipments s ON s.order_id = o.id "
                           "WHERE o.status = 'shipped' AND s.status != 'delivered' ORDER BY s.last_event_at, o.id"):
        hours = (now_dt - clock.parse(o["last_event_at"])).total_seconds() / 3600
        if hours < 0 or hours < STUCK_HOURS:
            continue
        out.append({"rule": "stuck", "order_no": o["order_no"], "customer_name": o["cname"],
                    "items_summary": items_brief(conn, o["id"]), "order_status": o["status"], "paid_at": o["paid_at"],
                    "business_days_since_paid": None, "tracking_no": o["tracking_no"],
                    "current_location": o["current_location"], "last_event_at": o["last_event_at"],
                    "hours_since_last_event": round(hours, 1)})
    return out


def list_delayed(conn, now_dt, limit: int = 10) -> dict:
    u, s = unshipped(conn, now_dt), stuck(conn, now_dt)
    return {"checked_at": clock.iso(now_dt), "counts": {"unshipped": len(u), "stuck": len(s)}, "items": (u + s)[:limit]}
