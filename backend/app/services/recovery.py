"""서버를 다시 띄울 때: 멈춘 에이전트 실행·비서 턴 정리(D-057). 에이전트의 대기열은 메모리라 재시작하면 사라진다."""
from .. import clock, db
from ..common import add_log, add_notification, set_status

MESSAGE = "서버 재시작으로 중단됨"


def recover_interrupted() -> list[int]:
    """queued·running인 실행을 failed로, 해당 문의(closed 제외)는 needs_human으로. 반환: run id 목록."""
    with db.session(write=True) as conn:
        now = clock.now_iso(conn)
        runs = db.all_(conn, "SELECT id, inquiry_id FROM agent_runs WHERE status IN ('queued','running') ORDER BY id")
        for r in runs:
            conn.execute("UPDATE agent_runs SET status = 'failed', error_code = 'SERVER_RESTART', error_message = ?, "
                         "finished_at = ? WHERE id = ?", (MESSAGE, now, r["id"]))
            iid = r["inquiry_id"]
            add_log(conn, iid, "system", "run_finished", f"에이전트 처리 실패(run {r['id']}, SERVER_RESTART)", now,
                    detail={"run_id": r["id"], "status": "failed", "error_code": "SERVER_RESTART"})
            q = db.one(conn, "SELECT status FROM inquiries WHERE id = ?", (iid,))
            if q["status"] != "closed":
                set_status(conn, iid, "needs_human", now, actor="system", reason=MESSAGE)
                add_notification(conn, "agent_failed", f"문의 #{iid} 에이전트 처리 중단", now, severity="warn",
                                 body=MESSAGE, inquiry_id=iid, created_by="system")
        conn.execute("UPDATE assistant_turns SET status = 'failed' WHERE status IN ('queued','running')")
    return [r["id"] for r in runs]
