"""agent 테스트용 MCP 스텁 서버 (stdio). mcp/의 cs_mcp가 아직 없을 때 루프를 확인하는 용도.

- 1차 도구 13개를 같은 이름으로 노출하고, mcp-도구-목록.md의 출력 예시를 {ok, data}로 돌려준다.
- STUB_FAIL="도구이름:CODE" 이면 그 도구만 {ok:false, code: CODE}를 돌려준다.
- CS_INQUIRY_ID·CS_RUN_ID가 넘어왔는지 확인하려고 get_order 결과에 env 값을 넣는다(_env).
"""
from __future__ import annotations

import json
import os
from typing import Any, Literal

from mcp.server.mcpserver import MCPServer  # mcp 2.x (1.x의 FastMCP)

mcp = MCPServer("stub_cs_mcp")

_FAIL = os.getenv("STUB_FAIL", "")


def _out(tool: str, data: dict[str, Any]) -> str:
    if _FAIL:
        name, _, code = _FAIL.partition(":")
        if name == tool:
            return json.dumps({"ok": False, "code": code or "INTERNAL", "message": "스텁 실패"}, ensure_ascii=False)
    return json.dumps({"ok": True, "data": data}, ensure_ascii=False)


@mcp.tool()
def get_order(order_no: str) -> str:
    """주문 상세(상품·옵션·금액·상태·결제/발송/수령일·배송지)를 본다."""
    return _out("get_order", {
        "order_no": order_no, "status": "delivered",
        "items": [{"order_item_id": 301, "product_id": 5, "option_id": 14, "product_name": "원목 통도마",
                   "option_name": "월넛 / 대", "unit_price": 28000, "quantity": 1, "line_total": 28000}],
        "items_total": 28000, "shipping_fee": 3000, "total_amount": 31000, "relabel_required": False,
        "_env": {"CS_INQUIRY_ID": os.getenv("CS_INQUIRY_ID"), "CS_RUN_ID": os.getenv("CS_RUN_ID")},
    })


@mcp.tool()
def get_shipment(order_no: str) -> str:
    """주문의 송장·현재 위치·위치 이력·예상 도착일을 본다(가상 한빛택배)."""
    return _out("get_shipment", {
        "order_no": order_no, "order_status": "shipped",
        "shipment": {"carrier": "한빛택배", "tracking_no": "HB-6120-4471-0087", "status": "in_transit",
                     "current_location": "옥천HUB", "last_event_at": "2026-12-11T21:05:00+09:00",
                     "estimated_delivery_date": "2026-12-12", "address_change_status": "none", "events": []},
        "hours_since_last_event": 1.6, "is_stuck": False,
    })


@mcp.tool()
def get_product(product_id: int | None = None, query: str | None = None) -> str:
    """상품 스펙과 옵션별 재고를 본다."""
    return _out("get_product", {"products": [{
        "product_id": 15, "name": "모던 사각 밀폐용기 단품", "price": 9000,
        "spec": {"dishwasher_safe": True, "microwave_safe": True, "care_notes": "뚜껑 실리콘 패킹은 식세기 상단 칸만"},
        "options": [{"option_id": 41, "name": "화이트 L", "stock": 0, "in_stock": False, "restock_note": "12월 말 입고 예정(미확정)"},
                    {"option_id": 42, "name": "그레이 L", "stock": 14, "in_stock": True, "restock_note": None}]}]})


@mcp.tool()
def search_product_faq(query: str, product_id: int | None = None, limit: int = 3) -> str:
    """상품 FAQ를 검색한다."""
    return _out("search_product_faq", {"results": [{"faq_id": 16, "product_id": 15, "question": "뚜껑도 식기세척기 되나요?",
                                                    "answer": "본체는 가능, 뚜껑은 상단 칸만 가능합니다.", "score": 0.62}]})


@mcp.tool()
def get_return_request(return_no: str | None = None, order_no: str | None = None) -> str:
    """반품·교환 건의 진행 상태를 본다."""
    return _out("get_return_request", {"returns": [{
        "return_no": "RT-1204-0005", "order_no": order_no or "ORD-20261201-0012", "kind": "return",
        "reason": "change_of_mind", "status": "picked_up", "fee_payer": "customer", "return_shipping_fee": 6000}]})


@mcp.tool()
def check_return_eligibility(order_no: str, reason: Literal["change_of_mind", "defective", "damaged", "wrong_item", "unclear"],
                             kind: Literal["return", "exchange"] = "return") -> str:
    """반품·교환 가능 여부를 계산한다."""
    return _out("check_return_eligibility", {
        "order_no": order_no, "order_status": "delivered", "delivered_at": "2026-12-07T14:10:00+09:00",
        "days_since_delivery": 2, "within_7_days": True, "reason": reason, "kind": kind,
        "default_fee_payer": "seller", "auto_confirmable": False, "required_approval": "AP-01",
        "notes": ["불량 주장은 대표 판정 필요"]})


@mcp.tool()
def calc_refund_amount(return_no: str | None = None, order_no: str | None = None,
                       items: list[dict] | None = None, fee_payer: str | None = None) -> str:
    """환불 예상 금액과 계산 내역을 규칙대로 계산한다."""
    return _out("calc_refund_amount", {"order_no": "ORD-20261201-0012", "return_no": return_no, "fee_payer": "customer",
                                       "breakdown": {"items_refund": 19000, "return_shipping_fee": -6000,
                                                     "initial_shipping_fee": -3000, "refund_amount": 10000},
                                       "refund_amount": 10000, "is_final": False})


@mcp.tool()
def update_shipping_address(order_no: str, zip: str, address1: str, address2: str = "",
                            recipient_name: str | None = None, recipient_phone: str | None = None) -> str:
    """발송 전 주문의 배송지를 바꾼다."""
    return _out("update_shipping_address", {
        "order_no": order_no, "status": "packed", "changed": True,
        "new_address": {"recipient_name": "최하린", "zip": zip, "address1": address1, "address2": address2},
        "relabel_required": True, "seller_notified": True, "completion_notice": "after_relabel"})


@mcp.tool()
def create_approval(kind: str, summary: str, action: dict, evidence: dict | None = None,
                    warnings: list[str] | None = None) -> str:
    """되돌리기 어려운 처리를 대표 승인 카드로 만든다."""
    return _out("create_approval", {"approval_id": 3, "kind": kind, "status": "pending", "existing": False})


@mcp.tool()
def send_reply(body: str, purpose: Literal["answer", "clarify"] = "answer") -> str:
    """고객에게 문의 채널로 답변을 보낸다."""
    return _out("send_reply", {"message_id": 41, "sent": True, "blocked": False, "reasons": [],
                               "approval_id": None, "duplicate": False})


@mcp.tool()
def notify_seller(title: str, body: str = "", severity: Literal["info", "warn", "critical"] = "info",
                  order_no: str | None = None) -> str:
    """셀러에게 알림을 남긴다."""
    return _out("notify_seller", {"notification_id": 12})


@mcp.tool()
def add_inquiry_log(note: str) -> str:
    """처리 판단 메모를 이력에 한 줄 남긴다."""
    return _out("add_inquiry_log", {"log_id": 95})


@mcp.tool()
def set_inquiry_status(status: Literal["answered", "in_progress", "awaiting_approval", "needs_human"],
                       inquiry_type: str | None = None, reason: str | None = None) -> str:
    """문의 상태와 유형(Q-01~Q-07)을 정한다."""
    return _out("set_inquiry_status", {"inquiry_id": int(os.getenv("CS_INQUIRY_ID", "0")),
                                       "status": status, "inquiry_type": inquiry_type})


if __name__ == "__main__":
    mcp.run()
