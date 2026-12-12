"""SQLite 연결. 요청마다 연결 1개, 쓰기는 BEGIN IMMEDIATE 트랜잭션."""
import json
import sqlite3
from contextlib import contextmanager

from . import config


def connect() -> sqlite3.Connection:
    path = config.db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=15, isolation_level=None, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 15000")
    return conn


def init_db() -> None:
    """schema.sql 적용(CREATE IF NOT EXISTS라 기존 데이터는 그대로)."""
    conn = connect()
    try:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.executescript(config.SCHEMA_PATH.read_text(encoding="utf-8"))
        migrate(conn)
    finally:
        conn.close()


def migrate(conn) -> None:
    """기존 DB에 없는 컬럼을 안전하게 추가한다(시드를 다시 돌리지 않아도 재시작만으로 맞춘다)."""
    cols = {r[1] for r in conn.execute("PRAGMA table_info(inquiries)")}
    if "risk_matches_json" not in cols:  # D-064
        conn.execute("ALTER TABLE inquiries ADD COLUMN risk_matches_json TEXT NOT NULL DEFAULT '[]'")


@contextmanager
def session(write: bool = False):
    conn = connect()
    try:
        if write:
            conn.execute("BEGIN IMMEDIATE")
        yield conn
        if write and conn.in_transaction:
            conn.execute("COMMIT")
    except BaseException:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    finally:
        conn.close()


def jdumps(obj) -> str:
    return json.dumps(obj, ensure_ascii=False)


def jloads(s, default=None):
    if s is None or s == "":
        return default
    try:
        return json.loads(s)
    except (TypeError, ValueError):
        return default


def one(conn, sql, params=()):
    return conn.execute(sql, params).fetchone()


def all_(conn, sql, params=()):
    return conn.execute(sql, params).fetchall()


def get_setting(conn, key):
    r = one(conn, "SELECT value FROM app_settings WHERE key = ?", (key,))
    return r["value"] if r else None


def set_setting(conn, key, value, now_iso):
    conn.execute(
        "INSERT INTO app_settings(key, value, updated_at) VALUES (?,?,?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
        (key, str(value), now_iso),
    )


def delete_setting(conn, key):
    conn.execute("DELETE FROM app_settings WHERE key = ?", (key,))
