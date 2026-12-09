"""A-03 상태 감시. 1차는 R5만(수동 POST /api/monitor/run). 다른 규칙은 0으로 둔다."""
from .. import clock, db, policy
from ..common import add_notification

RULES = ["R1_shipping_delay", "R2_shipment_stuck", "R3_pickup_missing", "R4_pickup_overdue",
         "R5_cutoff_summary", "R6_approval_reminder"]


def _r5(conn, now_dt) -> int:
    now = clock.iso(now_dt)
    d = now_dt.date().isoformat()
    hm = now_dt.hour * 60 + now_dt.minute
    made = 0
    # (a) 평일 15:30~16:00 마감 요약(D-027)
    if now_dt.weekday() < 5 and 15 * 60 + 30 <= hm < 16 * 60:
        cancelled = db.all_(conn, "SELECT order_no FROM orders WHERE status = 'cancelled' AND substr(cancelled_at,1,10) = ?", (d,))
        relabel = db.all_(conn, "SELECT order_no FROM orders WHERE relabel_required = 1 AND status IN "
                                f"({','.join('?' * len(policy.PRE_SHIP_STATUSES))})", policy.PRE_SHIP_STATUSES)
        parts = [f"오늘 취소 {len(cancelled)}건" + (f"({', '.join(r['order_no'] for r in cancelled)})" if cancelled else ""),
                 f"라벨 교체 필요 {len(relabel)}건" + (f"({', '.join(r['order_no'] for r in relabel)})" if relabel else "")]
        if add_notification(conn, "cutoff_summary", f"[출고 마감 전 요약] {d}", now, body=" / ".join(parts),
                            severity="warn" if relabel else "info", created_by="monitor", dedupe_key=f"cutoff_summary:{d}"):
            made += 1
    # (b) 16:30 이후 라벨 교체 미완료 재알림(critical)
    if hm >= 16 * 60 + 30:
        for o in db.all_(conn, "SELECT id, order_no FROM orders WHERE relabel_required = 1 AND status IN "
                               f"({','.join('?' * len(policy.PRE_SHIP_STATUSES))})", policy.PRE_SHIP_STATUSES):
            if add_notification(conn, "cutoff_summary", f"[라벨 교체 미완료] {o['order_no']}", now,
                                body=f"16:30이 지났는데 라벨 교체가 끝나지 않았습니다. {policy.PICKUP_TIME} 집하 전에 "
                                     "교체 후 '라벨 교체 완료'를 눌러 주세요.",
                                severity="critical", created_by="monitor", order_id=o["id"],
                                dedupe_key=f"relabel_late:{o['order_no']}"):
                made += 1
    return made


def run(conn) -> dict:
    now_dt = clock.now_kst(conn)
    now = clock.iso(now_dt)
    results = []
    for rule in RULES:
        n = _r5(conn, now_dt) if rule == "R5_cutoff_summary" else 0
        results.append({"rule": rule, "notifications": n, "approvals": 0, "actions": []})
    db.set_setting(conn, "monitor_last_run_at", now, now)
    return {"ran_at": now, "results": results}
