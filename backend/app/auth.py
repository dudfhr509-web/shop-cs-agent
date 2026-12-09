"""셀러 JWT / 서비스 토큰 인증(api-spec 0-1)."""
import hmac
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt
from fastapi import Request

from . import config, db
from .errors import unauthorized

TOKEN_HOURS = 12


def hash_password(pw: str) -> str:
    return bcrypt.hashpw(pw.encode("utf-8"), bcrypt.gensalt()).decode("ascii")


def verify_password(pw: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(pw.encode("utf-8"), hashed.encode("ascii"))
    except ValueError:
        return False


def create_token(user) -> str:
    # 만료는 실제 시각 기준(가상 시계와 무관)
    exp = datetime.now(timezone.utc) + timedelta(hours=TOKEN_HOURS)
    payload = {"sub": str(user["id"]), "username": user["username"], "role": user["role"], "exp": exp}
    return jwt.encode(payload, config.jwt_secret(), algorithm="HS256")


def user_public(u) -> dict:
    return {"id": u["id"], "username": u["username"], "name": u["name"], "role": u["role"]}


def seller(request: Request) -> dict:
    """셀러 API 의존성. 서비스 토큰만 있으면 401."""
    h = request.headers.get("authorization", "")
    if not h.lower().startswith("bearer "):
        raise unauthorized()
    token = h[7:].strip()
    try:
        payload = jwt.decode(token, config.jwt_secret(), algorithms=["HS256"])
    except jwt.PyJWTError:
        raise unauthorized("토큰이 없거나 만료되었습니다.")
    conn = db.connect()
    try:
        u = db.one(conn, "SELECT * FROM users WHERE id = ?", (int(payload.get("sub", 0)),))
    finally:
        conn.close()
    if not u:
        raise unauthorized("사용자를 찾을 수 없습니다.")
    return user_public(u)


def service(request: Request) -> None:
    """내부·도구 API 의존성. 셀러 JWT로는 401(D-004)."""
    tok = request.headers.get("x-service-token", "")
    if not tok or not hmac.compare_digest(tok, config.service_token()):
        raise unauthorized("서비스 토큰이 필요합니다.")
