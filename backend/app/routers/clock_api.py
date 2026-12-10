"""데모 가상 시계(api-spec 4-1). 1차: GET, PUT."""
from datetime import timedelta

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from .. import auth, clock, db
from ..errors import validation

router = APIRouter(prefix="/api/clock", tags=["clock"], dependencies=[Depends(auth.seller)])


class ClockIn(BaseModel):
    now: str


@router.get("")
def get_clock():
    with db.session() as conn:
        return clock.clock_info(conn)


@router.put("")
def put_clock(body: ClockIn):
    try:
        from datetime import datetime
        dt = datetime.fromisoformat(body.now)
    except ValueError:
        raise validation("시각 형식이 올바르지 않습니다(예 2026-12-11T22:40:00+09:00).", {"now": "invalid"})
    if dt.utcoffset() != timedelta(hours=9):
        raise validation("시각에 +09:00(KST)를 붙여 주세요.", {"now": "timezone"})
    offset = int((dt - clock.real_now()).total_seconds())
    with db.session(write=True) as conn:
        db.set_setting(conn, "clock_offset_sec", offset, clock.iso(clock.real_now()))
    with db.session() as conn:
        return clock.clock_info(conn)


@router.delete("")
def delete_clock():
    reset_clock()
    with db.session() as conn:
        return clock.clock_info(conn)


def reset_clock() -> None:
    """데모 시각 해제. .env APP_NOW가 있으면 그 값, 없으면 실제 시각이 된다."""
    with db.session(write=True) as conn:
        db.delete_setting(conn, "clock_offset_sec")
