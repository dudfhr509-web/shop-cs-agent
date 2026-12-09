"""가상 시계(D-012): PUT /api/clock 오프셋 > .env APP_NOW > 실제 시각."""
from datetime import date, datetime, timedelta, timezone

from . import config, db

KST = timezone(timedelta(hours=9))
WEEKDAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
WEEKDAY_KO = ["월", "화", "수", "목", "금", "토", "일"]


def real_now() -> datetime:
    return datetime.now(KST).replace(microsecond=0)


def parse(s: str) -> datetime:
    dt = datetime.fromisoformat(s)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=KST)
    return dt.astimezone(KST)


def iso(dt: datetime) -> str:
    return dt.astimezone(KST).replace(microsecond=0).isoformat()


def _offset(conn) -> int | None:
    v = db.get_setting(conn, "clock_offset_sec")
    if v is None:
        return None
    try:
        return int(float(v))
    except ValueError:
        return None


def now_with_source(conn=None) -> tuple[datetime, str, int]:
    own = conn is None
    if own:
        conn = db.connect()
    try:
        off = _offset(conn)
    finally:
        if own:
            conn.close()
    if off is not None:
        return real_now() + timedelta(seconds=off), "api", off
    fixed = config.app_now()
    if fixed:
        return parse(fixed), "env", 0
    return real_now(), "real", 0


def now_kst(conn=None) -> datetime:
    return now_with_source(conn)[0]


def now_iso(conn=None) -> str:
    return iso(now_kst(conn))


def today(conn=None) -> date:
    return now_kst(conn).date()


def is_business_hours(dt: datetime) -> bool:
    if dt.weekday() >= 5:
        return False
    hm = dt.hour * 60 + dt.minute
    return 600 <= hm < 1020 and not (720 <= hm < 780)


def before_shipping_cutoff(dt: datetime) -> bool:
    return dt.weekday() < 5 and (dt.hour * 60 + dt.minute) < 16 * 60


def next_business_day(d: date) -> date:
    n = d + timedelta(days=1)
    while n.weekday() >= 5:
        n += timedelta(days=1)
    return n


def clock_brief(dt: datetime) -> dict:
    return {
        "now": iso(dt),
        "is_business_hours": is_business_hours(dt),
        "before_shipping_cutoff": before_shipping_cutoff(dt),
        "weekday": WEEKDAYS[dt.weekday()],
    }


def clock_info(conn) -> dict:
    dt, source, off = now_with_source(conn)
    b = clock_brief(dt)
    return {
        "now": b["now"],
        "source": source,
        "real_now": iso(real_now()),
        "offset_sec": off,
        "is_business_hours": b["is_business_hours"],
        "before_shipping_cutoff": b["before_shipping_cutoff"],
        "weekday": b["weekday"],
    }


def ko_date(d: str | date) -> str:
    """'2026-12-10' → '12월 10일(목)'"""
    if isinstance(d, str):
        d = date.fromisoformat(d[:10])
    return f"{d.month}월 {d.day}일({WEEKDAY_KO[d.weekday()]})"
