"""가짜 LLM (LLM_FAKE=1, E-09). OpenRouter를 부르지 않는다.

문의 본문 키워드로 시나리오를 고르고(1차-범위 5-2), 시나리오별 고정 도구 호출 순서(5-3)를
실제 LLM과 같은 모양(LLMTurn)으로 돌려준다. 이전 라운드의 도구 결과는 대화 메시지
(`role: tool`, `<tool_result>`)에서 읽는다 — 실제 LLM과 같은 입력만 쓴다.

- 도구 결과가 ok:false면 남은 순서를 멈추고 set_inquiry_status(needs_human, reason=<code>) 후 종료.
- 시나리오 미매칭: add_inquiry_log + set_inquiry_status(needs_human, Q-07) 후 종료.
"""
from __future__ import annotations

import json
import re
from typing import Any, Callable

from .turns import LLMTurn, ToolCall

# 순위대로, 처음 맞는 것 (1차-범위 5-2). SC-02 원문에도 "환불"이 있어 SC-02를 SC-03보다 먼저 본다.
SCENARIO_KEYWORDS: list[tuple[str, tuple[str, ...]]] = [
    ("SC-02", ("금이", "갈라", "불량", "깨져")),
    ("SC-04", ("주소",)),
    ("SC-05", ("식세기", "식기세척기", "재입고", "품절")),
    ("SC-03", ("환불",)),
    ("SC-01", ("언제 오", "배송", "도착")),
]

SC04_ADDRESS = {"zip": "00000", "address1": "경기도 ○○시 ○○로 12", "address2": "101동 1203호"}


def pick_scenario(body: str) -> str | None:
    for sc, words in SCENARIO_KEYWORDS:
        if any(w in body for w in words):
            return sc
    return None


class _NeedHuman(Exception):
    def __init__(self, reason: str):
        self.reason = reason


_RESULT_RE = re.compile(r'^<tool_result name="([^"]+)">(.*)</tool_result>$', re.DOTALL)


def _collect_results(messages: list[dict[str, Any]]) -> list[tuple[str, dict[str, Any]]]:
    """대화에서 (도구 이름, 결과 dict) 목록을 순서대로 뽑는다."""
    out: list[tuple[str, dict[str, Any]]] = []
    for m in messages:
        if m.get("role") != "tool":
            continue
        content = m.get("content") or ""
        mt = _RESULT_RE.match(content.strip())
        if not mt:
            continue
        try:
            data = json.loads(mt.group(2))
        except json.JSONDecodeError:
            data = {"ok": False, "code": "UNPARSABLE", "message": "결과 해석 실패"}
        out.append((mt.group(1), data))
    return out


def _md(date_str: str | None) -> str:
    """'2026-12-12' → '12/12'."""
    if not date_str:
        raise _NeedHuman("FAKE_DATA_MISSING")
    m = re.match(r"^\d{4}-(\d{2})-(\d{2})", date_str)
    if not m:
        raise _NeedHuman("FAKE_DATA_MISSING")
    return f"{int(m.group(1))}/{int(m.group(2))}"


def _get(d: Any, *path: Any) -> Any:
    for p in path:
        try:
            d = d[p]
        except (KeyError, IndexError, TypeError):
            raise _NeedHuman("FAKE_DATA_MISSING")
    return d


class FakeLLM:
    """문의 1건(run 1개)마다 새로 만든다."""

    model = "fake"

    def __init__(self, ctx: dict[str, Any]):
        self.ctx = ctx
        body = str(_get_opt(ctx, "inquiry", "body") or "")
        self.scenario = pick_scenario(body)
        self.name = _get_opt(ctx, "customer", "name") or "고객"
        orders = ctx.get("recent_orders") or []
        self.order_no = orders[0].get("order_no") if orders else None
        self._seq = 0
        self._handoff_reason: str | None = None

    # --- 공통 ---
    def _call(self, name: str, args: dict[str, Any]) -> ToolCall:
        self._seq += 1
        return ToolCall(id=f"fake_{self._seq}", name=name, arguments=args)

    def _turn(self, *calls: ToolCall, content: str | None = None) -> LLMTurn:
        return LLMTurn(content=content, tool_calls=list(calls), model=self.model)

    def _final(self, text: str) -> LLMTurn:
        return LLMTurn(content=text, tool_calls=[], model=self.model)

    async def chat(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> LLMTurn:
        round_no = sum(1 for m in messages if m.get("role") == "assistant") + 1  # 이번이 몇 번째 응답인지
        results = _collect_results(messages)
        res = {name: data for name, data in results}  # 같은 이름이면 마지막 결과

        # 이전 라운드에서 needs_human으로 넘겼으면 종료 메시지
        if self._handoff_reason:
            return self._final(f"도구 결과 확인이 필요해 사람 처리로 넘겼습니다({self._handoff_reason}).")

        # ok:false가 하나라도 있으면 남은 순서를 멈추고 needs_human
        failed = [(n, d) for n, d in results if not d.get("ok", False)]
        if failed:
            return self._handoff(failed[0][1].get("code") or "TOOL_ERROR")

        if self.scenario is None:
            return self._unmatched(round_no)
        if not self.order_no and self.scenario != "SC-05":
            return self._handoff("NO_ORDER_IN_CONTEXT")

        step: Callable[[int, dict[str, Any]], LLMTurn] = getattr(self, "_" + self.scenario.replace("-", "").lower())
        try:
            return step(round_no, res)
        except _NeedHuman as e:
            return self._handoff(e.reason)

    def _handoff(self, reason: str) -> LLMTurn:
        self._handoff_reason = reason
        return self._turn(self._call("set_inquiry_status", {"status": "needs_human", "reason": reason}))

    def _unmatched(self, round_no: int) -> LLMTurn:
        if round_no == 1:
            return self._turn(
                self._call("add_inquiry_log", {"note": "가짜 LLM: 시나리오 미매칭"}),
                self._call("set_inquiry_status", {"status": "needs_human", "inquiry_type": "Q-07",
                                                  "reason": "가짜 LLM: 시나리오 미매칭"}),
            )
        return self._final("가짜 LLM이 문의 유형을 정하지 못해 사람 처리로 넘겼습니다.")

    # --- SC-01 배송조회 (llm_calls 3) ---
    def _sc01(self, r: int, res: dict[str, Any]) -> LLMTurn:
        if r == 1:
            return self._turn(self._call("get_shipment", {"order_no": self.order_no}))
        if r == 2:
            sh = _get(res, "get_shipment", "data", "shipment")
            if sh is None:
                raise _NeedHuman("NO_SHIPMENT")
            body = (f"{self.name} 고객님, 문의 감사합니다. 주문하신 상품은 현재 {_get(sh, 'carrier')} "
                    f"{_get(sh, 'current_location')}에서 이동 중이며, {_md(sh.get('estimated_delivery_date'))} 도착 예정입니다. "
                    f"택배사 사정에 따라 하루 정도 달라질 수 있는 점 양해 부탁드립니다. 송장번호: {_get(sh, 'tracking_no')}")
            return self._turn(
                self._call("send_reply", {"body": body}),
                self._call("add_inquiry_log", {"note": "배송조회 – 예상 도착 안내"}),
                self._call("set_inquiry_status", {"status": "answered", "inquiry_type": "Q-01"}),
            )
        return self._final("배송 위치와 예상 도착일을 안내했습니다.")

    # --- SC-02 불량 반품 (llm_calls 3) ---
    def _sc02(self, r: int, res: dict[str, Any]) -> LLMTurn:
        if r == 1:
            return self._turn(
                self._call("get_order", {"order_no": self.order_no}),
                self._call("check_return_eligibility", {"order_no": self.order_no, "reason": "defective"}),
            )
        if r == 2:
            el = _get(res, "check_return_eligibility", "data")
            item_id = _get(res, "get_order", "data", "items", 0, "order_item_id")
            days = _get(el, "days_since_delivery")
            summary = (f"수령 후 {days}일, 7일 이내. 사용 중 갈라짐 사진 첨부. "
                       "불량 주장이라 판정·반품 배송비 부담 승인 필요.")
            approval = {
                "kind": "AP-01",
                "summary": summary,
                "action": {
                    "order_no": self.order_no,
                    "items": [{"order_item_id": item_id, "quantity": 1}],
                    "reason": "defective",
                    "judgement": "defective",
                    "fee_payer": _get(el, "default_fee_payer"),
                },
                "evidence": {
                    "days_since_delivery": days,
                    "within_7_days": _get(el, "within_7_days"),
                    "default_fee_payer": _get(el, "default_fee_payer"),
                },
            }
            body = (f"{self.name} 고객님, 불편을 드려 죄송합니다. 보내주신 사진과 주문 상품을 확인했고, "
                    "반품 접수를 위해 담당자가 확인 중입니다. 배송비 부담 여부와 회수 일정은 확인되는 대로 바로 안내드리겠습니다.")
            return self._turn(
                self._call("create_approval", approval),
                self._call("send_reply", {"body": body}),
                self._call("set_inquiry_status", {"status": "awaiting_approval", "inquiry_type": "Q-02"}),
            )
        return self._final("불량 판정·배송비 부담을 대표 승인 카드(AP-01)로 넘겼습니다.")

    # --- SC-03 환불 문의 (llm_calls 4) ---
    def _sc03(self, r: int, res: dict[str, Any]) -> LLMTurn:
        if r == 1:
            return self._turn(self._call("get_return_request", {"order_no": self.order_no}))
        if r == 2:
            return_no = _get(res, "get_return_request", "data", "returns", 0, "return_no")
            return self._turn(self._call("calc_refund_amount", {"return_no": return_no}))
        if r == 3:
            return_no = _get(res, "get_return_request", "data", "returns", 0, "return_no")
            amount = _get(res, "calc_refund_amount", "data", "refund_amount")
            body = (f"{self.name} 고객님, 반품하신 상품은 창고에 도착해 현재 검수 대기 중입니다. "
                    "단순 변심 반품은 반품 배송비 6,000원이 차감되며, 남은 주문 금액이 3만원 미만이 되면 "
                    "처음 무료였던 배송비 3,000원도 함께 차감됩니다. 검수가 끝나면 확정 금액을 바로 안내드리겠습니다.")
            return self._turn(
                self._call("send_reply", {"body": body}),
                self._call("notify_seller", {
                    "title": f"{return_no} 검수 대기 · 고객 환불 문의",
                    "body": f"회수 완료, 검수 대기. 고객 환불 문의 있음. 예상 환불 {int(amount):,}원",
                    "severity": "info",
                    "order_no": self.order_no,
                }),
                self._call("set_inquiry_status", {"status": "in_progress", "inquiry_type": "Q-03"}),
            )
        return self._final("진행 상황과 차감 규칙을 안내하고 검수 대기를 셀러에게 알렸습니다.")

    # --- SC-04 포장완료 주소변경 (llm_calls 4, D-017) ---
    def _sc04(self, r: int, res: dict[str, Any]) -> LLMTurn:
        if r == 1:
            return self._turn(self._call("get_order", {"order_no": self.order_no}))
        if r == 2:
            return self._turn(self._call("update_shipping_address", {"order_no": self.order_no, **SC04_ADDRESS}))
        if r == 3:
            upd = _get(res, "update_shipping_address", "data")
            addr = upd.get("new_address") or {}
            a1 = addr.get("address1") or SC04_ADDRESS["address1"]
            a2 = addr.get("address2") or SC04_ADDRESS["address2"]
            notice = upd.get("completion_notice")
            if notice == "after_relabel":
                body = (f"{self.name} 고객님, 배송지 변경 요청을 접수했습니다. 상품이 이미 포장되어 있어, "
                        f"새 주소({a1} {a2})로 송장을 교체한 뒤 완료 안내를 다시 드리겠습니다.")
            elif notice == "now":
                body = f"{self.name} 고객님, 배송지를 {a1} {a2}로 변경했습니다."
            else:
                raise _NeedHuman("UNKNOWN_COMPLETION_NOTICE")
            return self._turn(
                self._call("send_reply", {"body": body}),
                self._call("add_inquiry_log", {"note": "포장 완료 건 주소 변경 – 라벨 교체 후 완료 안내"}),
                self._call("set_inquiry_status", {"status": "in_progress", "inquiry_type": "Q-05"}),
            )
        return self._final("배송지를 바꾸고 접수 안내를 보냈습니다. 라벨 교체 완료 시 완료 안내가 자동 발송됩니다.")

    # --- SC-05 상품문의 + 재입고 (llm_calls 3) ---
    def _sc05(self, r: int, res: dict[str, Any]) -> LLMTurn:
        if r == 1:
            return self._turn(
                self._call("get_product", {"query": "밀폐용기 단품"}),
                self._call("search_product_faq", {"query": "뚜껑 식세기"}),
            )
        if r == 2:
            body = (f"{self.name} 고객님, 다시 찾아주셔서 감사합니다. 모던 사각 밀폐용기 본체는 식기세척기·전자레인지 모두 "
                    "사용 가능합니다. 뚜껑은 실리콘 패킹이 있어 식기세척기 상단 칸에서만 세척해 주세요. "
                    "화이트 L은 현재 품절이고, 그레이 L은 바로 구매 가능합니다. 재입고 일정은 확인 후 따로 안내드리겠습니다.")
            approval = {
                "kind": "AP-06",
                "summary": "화이트 L 재입고 일정 문의. 일정 약속이라 대표 확인 필요.",
                "action": {
                    "reply_body": f"{self.name} 고객님, 화이트 L은 [입고 예정일] 입고 예정입니다. "
                                  "입고되면 상품 페이지에서 바로 구매하실 수 있습니다.",
                    "promises": [{"type": "date", "text": "[입고 예정일]"}],
                    "order_no": None,
                },
            }
            return self._turn(
                self._call("send_reply", {"body": body}),
                self._call("create_approval", approval),
                self._call("set_inquiry_status", {"status": "awaiting_approval", "inquiry_type": "Q-04"}),
            )
        return self._final("스펙·재고는 답변했고, 재입고 일정은 AP-06 카드로 넘겼습니다.")


def _get_opt(d: Any, *path: str) -> Any:
    for p in path:
        if not isinstance(d, dict):
            return None
        d = d.get(p)
    return d
