"""인증(api-spec 1장)."""
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from .. import auth, db
from ..errors import unauthorized

router = APIRouter(prefix="/api/auth", tags=["auth"])


class LoginIn(BaseModel):
    username: str = Field(min_length=1, max_length=50)
    password: str = Field(min_length=1, max_length=200)


@router.post("/login")
def login(body: LoginIn):
    with db.session() as conn:
        u = db.one(conn, "SELECT * FROM users WHERE username = ?", (body.username,))
    if not u or not auth.verify_password(body.password, u["password_hash"]):
        raise unauthorized("아이디 또는 비밀번호가 올바르지 않습니다.")
    return {"token": auth.create_token(u), "user": auth.user_public(u)}


@router.get("/me")
def me(user: dict = Depends(auth.seller)):
    return user
