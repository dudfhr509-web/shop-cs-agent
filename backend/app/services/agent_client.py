"""agent 서비스 호출(api-spec 7장 POST /runs). 테스트에서 start_run을 바꿔 끼운다."""
import httpx

from .. import config

TIMEOUT_SEC = 3.0


def start_run(run_id: int, inquiry_id: int, trigger: str = "auto") -> str | None:
    """성공(202 또는 200 duplicate)이면 None, 실패면 에러 코드."""
    try:
        r = httpx.post(
            f"{config.agent_url()}/runs",
            json={"run_id": run_id, "inquiry_id": inquiry_id, "trigger": trigger},
            headers={"X-Service-Token": config.service_token()},
            timeout=TIMEOUT_SEC,
        )
    except httpx.HTTPError:
        return "AGENT_UNAVAILABLE"
    if r.status_code in (200, 202):
        return None
    return "AGENT_UNAVAILABLE"


def start_assistant_turn(turn_id: int) -> str | None:
    """A-04 턴 실행 요청(api-spec 7장 POST /assistant-turns). 성공이면 None, 실패면 에러 코드."""
    try:
        r = httpx.post(
            f"{config.agent_url()}/assistant-turns",
            json={"turn_id": turn_id},
            headers={"X-Service-Token": config.service_token()},
            timeout=TIMEOUT_SEC,
        )
    except httpx.HTTPError:
        return "AGENT_UNAVAILABLE"
    if r.status_code in (200, 202):
        return None
    return "AGENT_UNAVAILABLE"


COMPARE_TIMEOUT_SEC = 150.0  # agent는 모델별 120초 제한이라 그보다 길게


def compare(message: str, thinking_budget: int) -> dict | None:
    """개발용 모델 비교 전달(api-spec 7장 POST /compare). agent 응답 JSON을 그대로, 실패하면 None."""
    try:
        r = httpx.post(
            f"{config.agent_url()}/compare",
            json={"message": message, "thinking_budget": thinking_budget},
            headers={"X-Service-Token": config.service_token()},
            timeout=COMPARE_TIMEOUT_SEC,
        )
        if r.status_code != 200:
            return None
        data = r.json()
    except (httpx.HTTPError, ValueError):
        return None
    return data if isinstance(data, dict) else None
