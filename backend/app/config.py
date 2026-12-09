"""루트 .env 로드와 설정 값. 값은 호출 시점에 읽는다(테스트에서 환경변수로 바꿀 수 있게)."""
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = ROOT / "backend"
SCHEMA_PATH = Path(__file__).resolve().parent / "schema.sql"

# 이미 설정된 환경변수는 덮어쓰지 않는다(테스트가 먼저 넣은 값 우선).
load_dotenv(ROOT / ".env", override=False)


def env(name: str, default: str | None = None) -> str | None:
    v = os.getenv(name)
    if v is None or v.strip() == "":
        return default
    return v.strip()


def db_path() -> Path:
    p = Path(env("DB_PATH", "backend/data/shop.db"))
    return p if p.is_absolute() else ROOT / p


def jwt_secret() -> str:
    v = env("JWT_SECRET")
    if not v:
        raise RuntimeError("JWT_SECRET 환경변수가 비어 있습니다(.env).")
    return v


def service_token() -> str:
    v = env("SERVICE_TOKEN")
    if not v:
        raise RuntimeError("SERVICE_TOKEN 환경변수가 비어 있습니다(.env).")
    return v


def agent_url() -> str:
    return env("AGENT_URL", "http://localhost:8200").rstrip("/")


def app_now() -> str | None:
    return env("APP_NOW")


def check_required() -> None:
    """시작 시 비밀값이 비어 있으면 에러(아키텍처 12장)."""
    jwt_secret()
    service_token()
