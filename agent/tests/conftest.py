"""agent 테스트 공용. 실제 OpenRouter·실제 backend를 부르지 않는다."""
from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

import pytest

AGENT_DIR = Path(__file__).resolve().parent.parent
TESTS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(AGENT_DIR))

# .env보다 먼저 설정(config는 override=False로 .env를 읽는다)
os.environ["LLM_FAKE"] = "1"
os.environ["SERVICE_TOKEN"] = "test-service-token"
os.environ.pop("OPENROUTER_KEY", None)

from cs_agent.backend import BackendError  # noqa: E402
from cs_agent.config import Settings  # noqa: E402
from cs_agent.mcp_session import McpServerSpec  # noqa: E402

# 시나리오 원문(docs/00-기획/시나리오.md)과 1차 시드 기준 컨텍스트
SCENARIOS: dict[str, dict[str, Any]] = {
    "SC-01": {"customer": "김도윤", "order_no": "ORD-20261210-0087",
              "body": "안녕하세요 그제 주문한 식기세트 언제 오나요?? 일요일에 집들이라 토요일엔 꼭 받아야 되는데ㅠㅠ 아직 배송중으로만 떠서요"},
    "SC-02": {"customer": "이수아", "order_no": "ORD-20261204-0031",
              "body": "도마 받아서 두 번 썼는데 옆에 금이 쭉 갔어요 사진 보냅니다. 반품하고 환불받고 싶은데 이거 배송비 제가 내야 되나요? 제가 뭘 잘못 쓴 것도 아닌데..."},
    "SC-03": {"customer": "박준호", "order_no": "ORD-20261201-0012",
              "body": "반품한 거 어제 들어갔다고 뜨던데 환불은 언제 돼요? 그리고 얼마 돌려받는지도 알려주세요. 19000원 짜리였는데 다 들어오는 거 맞죠?"},
    "SC-04": {"customer": "최하린", "order_no": "ORD-20261209-0044",
              "body": "헉 주소를 회사로 해놨어요ㅠㅠ 오늘 연차라 집으로 받아야 해요. 경기도 ○○시 ○○로 12, 101동 1203호로 바꿔주실 수 있나요? 아직 안 보내셨죠??"},
    "SC-05": {"customer": "정민서", "order_no": "ORD-20261120-0058",
              "body": "지난번에 산 거 잘 쓰고 있어요~ 이 밀폐용기 식세기 돌려도 되나요? 뚜껑도요? 그리고 화이트 L 품절이던데 언제 다시 들어와요? 3개 더 사려고요"},
}

EXPECTED_ORDER: dict[str, list[tuple[int, str]]] = {
    "SC-01": [(1, "get_shipment"), (2, "send_reply"), (2, "add_inquiry_log"), (2, "set_inquiry_status")],
    "SC-02": [(1, "get_order"), (1, "check_return_eligibility"), (2, "create_approval"), (2, "send_reply"),
              (2, "set_inquiry_status")],
    "SC-03": [(1, "get_return_request"), (2, "calc_refund_amount"), (3, "send_reply"), (3, "notify_seller"),
              (3, "set_inquiry_status")],
    "SC-04": [(1, "get_order"), (2, "update_shipping_address"), (3, "send_reply"), (3, "add_inquiry_log"),
              (3, "set_inquiry_status")],
    "SC-05": [(1, "get_product"), (1, "search_product_faq"), (2, "send_reply"), (2, "create_approval"),
              (2, "set_inquiry_status")],
}
EXPECTED_LLM_CALLS = {"SC-01": 3, "SC-02": 3, "SC-03": 4, "SC-04": 4, "SC-05": 3}


def make_context(inquiry_id: int, body: str, customer: str = "김도윤", order_no: str | None = "ORD-20261210-0087") -> dict[str, Any]:
    return {
        "inquiry": {"id": inquiry_id, "channel": "talktalk", "body": body, "has_attachment": False,
                    "attachment_note": None, "received_at": "2026-12-09T10:20:00+09:00", "risk_flags": [],
                    "clarification_count": 0, "parent_inquiry_id": None, "parent_body": None},
        "customer": {"id": inquiry_id, "name": customer},
        "recent_orders": [{"order_no": order_no, "status": "delivered"}] if order_no else [],
        "policy": {"shipping_fee": 3000, "free_shipping_threshold": 30000, "return_fee_round_trip": 6000,
                   "return_window_days": 7, "shipping_cutoff": "16:00"},
        "now": "2026-12-09T10:20:00+09:00",
        "clock": {"now": "2026-12-09T10:20:00+09:00", "is_business_hours": True, "before_shipping_cutoff": True,
                  "weekday": "wed"},
        "agent_paused": False,
    }


class FakeBackend:
    """BackendClient 대역. 컨텍스트를 돌려주고 run 보고를 모은다."""

    def __init__(self, contexts: dict[int, dict[str, Any]] | None = None):
        self.contexts = contexts or {}
        self.patches: list[tuple[int, dict[str, Any]]] = []
        self.llm_reservations: list[tuple[int, str]] = []
        self.llm_results: list[tuple[int, str]] = []
        self.llm_actual_models: dict[int, str] = {}
        self.paused: list[tuple[str, str]] = []
        self.allow_llm = True

    async def get_context(self, inquiry_id: int) -> dict[str, Any]:
        if inquiry_id not in self.contexts:
            raise BackendError("NOT_FOUND", "문의 없음", 404)
        return self.contexts[inquiry_id]

    async def patch_run(self, run_id: int, body: dict[str, Any]) -> dict[str, Any]:
        self.patches.append((run_id, body))
        return {"run": {"id": run_id, **body}}

    async def reserve_llm_call(self, run_id: int | None, model: str, turn_id: int | None = None,
                               external: bool = False) -> dict[str, Any]:
        self.llm_reservations.append((("external", None) if external else (run_id if turn_id is None else ("turn", turn_id)), model))
        if not self.allow_llm:
            return {"allowed": False, "reason": "daily_limit"}
        return {"allowed": True, "call_id": len(self.llm_reservations)}

    async def finish_llm_call(self, call_id: int, result: str, model: str | None = None) -> None:
        self.llm_results.append((call_id, result))
        if model:
            self.llm_actual_models[call_id] = model

    async def pause_agent(self, reason: str, detail: str, scope: str | None = None) -> None:
        self.paused.append((reason, detail) if scope is None else (reason, detail, scope))

    async def aclose(self) -> None:
        pass


@pytest.fixture
def settings() -> Settings:
    s = Settings.from_env()
    s.fake = True
    s.max_llm_calls = 6
    s.validate()
    return s


def stub_spec(fail: str | None = None) -> McpServerSpec:
    extra = {"STUB_FAIL": fail} if fail else {}
    return McpServerSpec(command=sys.executable, args=[str(TESTS_DIR / "stub_mcp_server.py")], cwd=TESTS_DIR,
                         extra_env=extra)


@pytest.fixture
def stub_mcp() -> McpServerSpec:
    return stub_spec()
