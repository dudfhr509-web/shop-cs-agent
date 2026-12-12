"""루트 .env 로드와 agent 설정값.

비밀값(OPENROUTER_KEY, SERVICE_TOKEN)은 기본값을 두지 않는다. 값은 절대 로그에 찍지 않는다.
"""
from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

AGENT_DIR = Path(__file__).resolve().parent.parent  # agent/
ROOT_DIR = AGENT_DIR.parent  # 레포 루트
MCP_DIR = ROOT_DIR / "mcp"

# 이미 설정된 환경변수(테스트 등)가 .env보다 우선
load_dotenv(ROOT_DIR / ".env", override=False)

log = logging.getLogger("cs_agent")

# HTTP 클라이언트 라이브러리는 요청마다 전체 URL을 INFO로 찍는다. custom: 엔드포인트·Agora 주소가 로그에 남지 않게 막는다(D-069).
for _name in ("httpx", "httpx2", "httpcore", "httpcore2", "openai"):
    logging.getLogger(_name).setLevel(logging.WARNING)

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"


class ConfigError(RuntimeError):
    pass


def _int(name: str, default: int) -> int:
    raw = (os.getenv(name) or "").strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError as e:
        raise ConfigError(f"{name}는 정수여야 합니다.") from e


def _float(name: str, default: float) -> float:
    raw = (os.getenv(name) or "").strip()
    if not raw:
        return default
    try:
        return float(raw)
    except ValueError as e:
        raise ConfigError(f"{name}는 숫자여야 합니다.") from e


def parse_models(raw: str | None) -> list[str]:
    return [m.strip() for m in (raw or "").split(",") if m.strip()]


# OpenRouter 공식 무료 라우터(D-021). 이름이 `:free`로 끝나지 않지만 무료로 인정한다.
FREE_ROUTER_IDS = frozenset({"openrouter/free"})


def is_free_model(model: str) -> bool:
    return model.endswith(":free") or model in FREE_ROUTER_IDS


CUSTOM_PREFIX = "custom:"


def is_custom_model(model: str) -> bool:
    """사용자 지정 개인 엔드포인트(D-069). `custom:이름` 형식."""
    return model.startswith(CUSTOM_PREFIX) and len(model) > len(CUSTOM_PREFIX)


@dataclass(frozen=True)
class CustomEndpoint:
    """`.env`의 LLM_CUSTOM_<이름>_BASE_URL/_API_KEY/_MODEL. repr·로그에 값이 나오지 않게 한다."""
    name: str
    base_url: str = field(repr=False)
    api_key: str = field(repr=False)
    model: str = field(repr=False)

    def __repr__(self) -> str:  # 값 마스킹
        return f"CustomEndpoint(name={self.name!r})"


def custom_env_prefix(name: str) -> str:
    return "LLM_CUSTOM_" + "".join(c if c.isalnum() else "_" for c in name).upper() + "_"


def load_custom_endpoint(model: str) -> CustomEndpoint:
    """`custom:qwen` → 환경변수에서 읽는다. 비어 있으면 ConfigError(메시지에는 변수 '이름'만, 값은 절대 넣지 않는다)."""
    name = model[len(CUSTOM_PREFIX):]
    prefix = custom_env_prefix(name)
    base = (os.getenv(prefix + "BASE_URL") or "").strip().rstrip("/")
    key = (os.getenv(prefix + "API_KEY") or "").strip()
    real = (os.getenv(prefix + "MODEL") or "").strip()
    missing = [n for n, v in (("BASE_URL", base), ("MODEL", real)) if not v]
    if missing:
        raise ConfigError(f"{model}: .env에 {', '.join(prefix + m for m in missing)} 값이 필요합니다.")
    if not base.startswith(("http://", "https://")):
        raise ConfigError(f"{model}: {prefix}BASE_URL은 http:// 또는 https://로 시작해야 합니다.")
    return CustomEndpoint(name=name, base_url=base, api_key=key, model=real)


def check_free_models(models: list[str]) -> list[str]:
    """무료가 아닌 모델 ID 목록을 돌려준다(CLAUDE.md 6번: `:free`로 끝나거나 `openrouter/free`).
    `custom:` 항목만 검사에서 뺀다(D-069 예외). OpenRouter 모델은 그대로 무료만."""
    return [m for m in models if not is_custom_model(m) and not is_free_model(m)]


@dataclass
class Settings:
    fake: bool = True
    models: list[str] = field(default_factory=list)
    openrouter_key: str = ""
    service_token: str = ""
    backend_url: str = "http://localhost:8000"
    max_llm_calls: int = 6
    assistant_max_llm_calls: int = 3  # A-04 턴당 상한(ASSISTANT_MAX_LLM_CALLS)
    min_interval_sec: float = 3.0
    mcp_mock: str = ""
    custom_daily_limit: int = 200  # custom: 전용 일일 상한(LLM_CUSTOM_DAILY_LIMIT, OpenRouter 한도와 별개)

    @classmethod
    def from_env(cls) -> "Settings":
        fake_raw = (os.getenv("LLM_FAKE") or "1").strip()
        s = cls(
            fake=fake_raw != "0",
            models=parse_models(os.getenv("LLM_MODELS")),
            openrouter_key=(os.getenv("OPENROUTER_KEY") or "").strip(),
            service_token=(os.getenv("SERVICE_TOKEN") or "").strip(),
            backend_url=((os.getenv("BACKEND_URL") or "").strip() or "http://localhost:8000").rstrip("/"),
            max_llm_calls=_int("AGENT_MAX_LLM_CALLS", 6),
            assistant_max_llm_calls=_int("ASSISTANT_MAX_LLM_CALLS", 3),
            min_interval_sec=_float("LLM_MIN_INTERVAL_SEC", 3.0),
            mcp_mock=(os.getenv("MCP_MOCK") or "").strip(),
            custom_daily_limit=_int("LLM_CUSTOM_DAILY_LIMIT", 200),
        )
        return s

    def validate(self) -> None:
        """시작 시 검사. 문제가 있으면 ConfigError."""
        if not self.service_token:
            raise ConfigError("SERVICE_TOKEN이 비어 있습니다(.env).")
        if self.max_llm_calls < 1:
            raise ConfigError("AGENT_MAX_LLM_CALLS는 1 이상이어야 합니다.")
        if self.assistant_max_llm_calls < 1:
            raise ConfigError("ASSISTANT_MAX_LLM_CALLS는 1 이상이어야 합니다.")
        bad = check_free_models(self.models)
        if self.fake:
            # 가짜 모드에서는 모델을 부르지 않으므로 경고만 하고, 무료 아닌 모델은 목록에서 뺀다.
            if bad:
                log.warning("LLM_MODELS에 무료가 아닌(':free'·openrouter/free 외) 모델 %d개가 있어 제외합니다(가짜 모드라 계속 진행).", len(bad))
                self.models = [m for m in self.models if m not in bad]
            return
        if bad:
            raise ConfigError(f"LLM_MODELS에는 ':free' 모델과 openrouter/free만 쓸 수 있습니다. 무료가 아닌 모델 {len(bad)}개: {bad}")
        if not self.models:
            raise ConfigError("LLM_FAKE=0인데 LLM_MODELS가 비어 있습니다.")
        for m in self.models:
            if is_custom_model(m):
                load_custom_endpoint(m)  # 값이 비어 있으면 여기서 실패(변수 이름만 알림)
        if any(not is_custom_model(m) for m in self.models) and not self.openrouter_key:
            raise ConfigError("LLM_FAKE=0인데 OPENROUTER_KEY가 비어 있습니다(.env).")
        if self.custom_daily_limit < 1:
            raise ConfigError("LLM_CUSTOM_DAILY_LIMIT는 1 이상이어야 합니다.")
