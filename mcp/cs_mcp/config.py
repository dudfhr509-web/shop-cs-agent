"""환경변수 로드. 루트 .env를 python-dotenv로 읽되, 이미 있는 환경변수(부모 agent가 넘긴 값)가 우선."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env", override=False)


@dataclass(frozen=True)
class Settings:
    mock: bool
    backend_url: str
    service_token: str
    inquiry_id: str
    run_id: str
    timeout_sec: float = 15.0


def load_settings() -> Settings:
    return Settings(
        mock=os.environ.get("MCP_MOCK", "").strip() == "1",
        backend_url=(os.environ.get("BACKEND_URL", "").strip() or "http://localhost:8000").rstrip("/"),
        service_token=os.environ.get("SERVICE_TOKEN", "").strip(),
        inquiry_id=os.environ.get("CS_INQUIRY_ID", "").strip(),
        run_id=os.environ.get("CS_RUN_ID", "").strip(),
    )
