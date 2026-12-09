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
    profile: str = "inquiry"  # inquiry(A-01) | assistant(A-04), D-037
    assistant_turn_id: str = ""
    timeout_sec: float = 15.0

    def scope_error(self) -> str | None:
        """프로필과 범위 환경변수가 맞지 않으면 이유(시작 시 종료, mcp-도구-목록 1-2)."""
        if self.profile not in ("inquiry", "assistant"):
            return f"CS_MCP_PROFILE은 inquiry 또는 assistant여야 합니다: {self.profile!r}"
        if self.profile == "assistant" and not self.assistant_turn_id:
            return "CS_MCP_PROFILE=assistant인데 CS_ASSISTANT_TURN_ID가 없습니다."
        if self.profile == "inquiry" and not self.inquiry_id:
            return "CS_MCP_PROFILE=inquiry인데 CS_INQUIRY_ID가 없습니다."
        return None


def load_settings() -> Settings:
    return Settings(
        mock=os.environ.get("MCP_MOCK", "").strip() == "1",
        backend_url=(os.environ.get("BACKEND_URL", "").strip() or "http://localhost:8000").rstrip("/"),
        service_token=os.environ.get("SERVICE_TOKEN", "").strip(),
        inquiry_id=os.environ.get("CS_INQUIRY_ID", "").strip(),
        run_id=os.environ.get("CS_RUN_ID", "").strip(),
        profile=(os.environ.get("CS_MCP_PROFILE", "").strip() or "inquiry"),
        assistant_turn_id=os.environ.get("CS_ASSISTANT_TURN_ID", "").strip(),
    )
