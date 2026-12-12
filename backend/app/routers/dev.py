"""개발용 API(D-076). 모델 비교는 agent `POST /compare`로 전달만 한다(owner 전용)."""
import logging

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from .. import auth
from ..errors import ApiError, forbidden
from ..services import agent_client

router = APIRouter(prefix="/api/dev", tags=["dev"])
log = logging.getLogger("dev")


class CompareIn(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    thinking_budget: int = Field(default=1024, ge=0, le=8192, strict=True)


@router.post("/compare")
def compare(body: CompareIn, user: dict = Depends(auth.seller)):
    if user["role"] != "owner":
        raise forbidden("모델 비교는 대표(owner)만 쓸 수 있습니다.")
    log.info("model compare: %d chars, thinking_budget=%d, head=%r", len(body.message), body.thinking_budget, body.message[:50])
    out = agent_client.compare(body.message, body.thinking_budget)
    if out is None:
        raise ApiError(503, "AGENT_UNAVAILABLE", "에이전트 서비스에 연결하지 못했습니다. 잠시 뒤 다시 시도해 주세요.")
    return out
