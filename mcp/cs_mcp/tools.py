"""1차 도구 17개 정의와 프로필별 목록 (docs/01-설계/mcp-도구-목록.md 1-2·2장, 1차-범위.md 4-1).

- `inquiry` 프로필(A-01, 기본): 2~18번 중 1차 13개.
- `assistant` 프로필(A-04): 재사용 8개 + 신규 19~22번 4개 = 12개. `create_approval` 설명만 다르다.

이름·설명·입력 스키마는 문서 그대로. 설명은 MCP description에 그대로 들어간다.
enum만 있는 속성에는 "type": "string"을 붙였다(뜻은 같고, OpenAI tools 형식 호환용).
2차 도구 5개(find_orders, cancel_order, create_return_request, schedule_pickup, send_sms)와
실행 동작 5개(execute_refund 등)는 여기 없다.
"""

from __future__ import annotations

from typing import Any

ORDER_NO = {"type": "string"}

ITEMS_SCHEMA: dict[str, Any] = {
    "type": "array",
    "items": {
        "type": "object",
        "required": ["order_item_id", "quantity"],
        "properties": {
            "order_item_id": {"type": "integer"},
            "quantity": {"type": "integer", "minimum": 1},
        },
    },
}

REASON_ENUM = ["change_of_mind", "defective", "damaged", "wrong_item", "unclear"]

TOOLS: list[dict[str, Any]] = [
    {
        "name": "get_order",
        "description": "주문 상세(상품·옵션·금액·상태·결제/발송/수령일·배송지)를 본다.",
        "inputSchema": {
            "type": "object",
            "required": ["order_no"],
            "properties": {"order_no": ORDER_NO},
            "additionalProperties": False,
        },
    },
    {
        "name": "get_shipment",
        "description": "주문의 송장·현재 위치·위치 이력·예상 도착일을 본다(가상 한빛택배).",
        "inputSchema": {
            "type": "object",
            "required": ["order_no"],
            "properties": {"order_no": ORDER_NO},
            "additionalProperties": False,
        },
    },
    {
        "name": "get_product",
        "description": "상품 스펙(사이즈·재질·식세기/전자레인지/오븐 가능 여부·관리 주의)과 옵션별 재고를 본다.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "product_id": {"type": "integer"},
                "query": {"type": "string"},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "search_product_faq",
        "description": "상품 FAQ를 검색한다. 상품문의에 답하기 전에 기존 답변과 맞추는 데 쓴다.",
        "inputSchema": {
            "type": "object",
            "required": ["query"],
            "properties": {
                "query": {"type": "string"},
                "product_id": {"type": "integer"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 5, "default": 3},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "get_return_request",
        "description": "반품·교환 건의 진행 상태(접수/회수 대기/회수 완료/검수/환불 대기/완료)를 본다.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "return_no": {"type": "string"},
                "order_no": {"type": "string"},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "check_return_eligibility",
        "description": "반품·교환 가능 여부를 계산한다(수령 후 7일 이내인지, 사유별 기본 배송비 부담 주체, 자동 확정 가능 여부).",
        "inputSchema": {
            "type": "object",
            "required": ["order_no", "reason"],
            "properties": {
                "order_no": {"type": "string"},
                "reason": {"type": "string", "enum": REASON_ENUM},
                "kind": {"type": "string", "enum": ["return", "exchange"], "default": "return"},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "calc_refund_amount",
        "description": (
            "환불 예상 금액과 계산 내역을 규칙대로 계산한다(상태 변경 없음). 이 금액은 승인 전 확정 금액이 아니다. "
            "인자는 둘 중 한 가지 방식만 쓴다: (가) return_no 하나만, 또는 "
            "(나) order_no + items + fee_payer 셋 다. 두 방식을 섞어 주면 VALIDATION이다. "
            "예: {\"return_no\": \"RT-1209-0007\"} 또는 "
            "{\"order_no\": \"ORD-20261201-0031\", \"items\": [{\"order_item_id\": 12, \"quantity\": 1}], \"fee_payer\": \"seller\"}"
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "return_no": {"type": "string"},
                "order_no": {"type": "string"},
                "items": ITEMS_SCHEMA,
                "fee_payer": {"type": "string", "enum": ["customer", "seller"]},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "update_shipping_address",
        "description": (
            "발송 전 주문의 배송지를 바꾼다. 이미 발송된 주문은 거부된다. "
            "고객이 쓴 주소 문장을 그대로 address1(동·호수는 address2)에 넣는다(○○ 같은 표기도 그대로). "
            "우편번호를 고객이 말하지 않았으면 zip은 \"00000\"으로 둔다. "
            "결과의 completion_notice가 after_relabel이면 고객에게 변경 완료라고 말하지 말고 "
            "접수 안내만 보낸다(완료 안내는 라벨 교체 후 자동 발송)."
        ),
        "inputSchema": {
            "type": "object",
            "required": ["order_no", "zip", "address1"],
            "properties": {
                "order_no": {"type": "string"},
                "recipient_name": {"type": "string"},
                "recipient_phone": {"type": "string", "pattern": "^010-\\d{4}-\\d{4}$"},
                "zip": {"type": "string"},
                "address1": {"type": "string"},
                "address2": {"type": "string", "default": ""},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "create_approval",
        "description": (
            "되돌리기 어려운 처리(불량 판정·배송비 부담, 교환, 환불, 발송 후 취소·주소변경, "
            "금액·일정 약속 답변)를 대표 승인 카드로 만든다. 실행은 하지 않는다. "
            "action은 kind별로 정확히 이 키만 쓴다(다른 키는 VALIDATION): "
            "AP-01 {order_no, items:[{order_item_id(get_order 결과 items[].order_item_id), quantity}], "
            "reason(change_of_mind|defective|damaged|wrong_item|unclear), "
            "judgement(defective|damaged|wrong_item|change_of_mind), fee_payer(seller|customer)} / "
            "AP-03 {return_no} / "
            "AP-04 {order_no, items} / "
            "AP-05 {order_no, new_address:{recipient_name, recipient_phone, zip, address1, address2}} / "
            "AP-06 {reply_body(고객에게 보낼 문장, 날짜·금액은 [입고 예정일]처럼 빈칸), "
            "promises:[{type(date|amount), text}], order_no(없으면 null)}. "
            "예) AP-01 action: {\"order_no\": \"ORD-20261201-0031\", "
            "\"items\": [{\"order_item_id\": 12, \"quantity\": 1}], \"reason\": \"defective\", "
            "\"judgement\": \"defective\", \"fee_payer\": \"seller\"}. "
            "VALIDATION이면 details.fields의 키와 메시지(허용값 포함)를 보고 고쳐서 다시 부른다."
        ),
        "inputSchema": {
            "type": "object",
            "required": ["kind", "summary", "action"],
            "properties": {
                "kind": {"type": "string", "enum": ["AP-01", "AP-02", "AP-03", "AP-04", "AP-05", "AP-06"]},
                "summary": {"type": "string", "description": "판단 근거 2~3줄"},
                "action": {"type": "object", "description": "kind별 형식(아래 표)"},
                "evidence": {"type": "object", "description": "근거가 된 도구 결과 요약(예: days_since_delivery)"},
                "warnings": {
                    "type": "array",
                    "items": {
                        "type": "string",
                        "enum": ["injection_suspected", "legal_threat", "policy_exception", "amount_exceeds_paid"],
                    },
                },
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "send_reply",
        "description": "고객에게 문의 채널로 답변을 보낸다. 금액·일정 약속이나 다른 고객 정보가 있으면 발송되지 않고 승인 카드로 바뀐다.",
        "inputSchema": {
            "type": "object",
            "required": ["body"],
            "properties": {
                "body": {"type": "string", "minLength": 1, "maxLength": 1000},
                "purpose": {"type": "string", "enum": ["answer", "clarify"], "default": "answer"},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "notify_seller",
        "description": "셀러에게 알림을 남긴다(사람 확인 필요, 라벨 교체, 검수 대기 등).",
        "inputSchema": {
            "type": "object",
            "required": ["title"],
            "properties": {
                "title": {"type": "string", "maxLength": 60},
                "body": {"type": "string"},
                "severity": {"type": "string", "enum": ["info", "warn", "critical"], "default": "info"},
                "order_no": {"type": "string"},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "add_inquiry_log",
        "description": "처리 판단 메모를 이력에 한 줄 남긴다. 도구 호출·상태 변경 이력은 자동으로 남으므로 판단 이유만 적는다.",
        "inputSchema": {
            "type": "object",
            "required": ["note"],
            "properties": {"note": {"type": "string", "maxLength": 300}},
            "additionalProperties": False,
        },
    },
    {
        "name": "set_inquiry_status",
        "description": "문의 상태와 유형(Q-01~Q-07)을 정한다. 처리를 마칠 때 반드시 호출한다.",
        "inputSchema": {
            "type": "object",
            "required": ["status"],
            "properties": {
                "status": {"type": "string", "enum": ["answered", "in_progress", "awaiting_approval", "needs_human"]},
                "inquiry_type": {"type": "string", "enum": ["Q-01", "Q-02", "Q-03", "Q-04", "Q-05", "Q-06", "Q-07"]},
                "reason": {"type": "string"},
            },
            "additionalProperties": False,
        },
    },
]

TOOLS_BY_NAME: dict[str, dict[str, Any]] = {t["name"]: t for t in TOOLS}

# ---------------------------------------------------------------- A-04 신규 조회 도구 (19~22번, 1차)
APPROVAL_KIND_ENUM = ["AP-01", "AP-02", "AP-03", "AP-04", "AP-05", "AP-06"]

ASSISTANT_TOOLS: list[dict[str, Any]] = [
    {
        "name": "search_orders",
        "description": "셀러 전체 주문을 검색한다. 주문번호·반품번호·고객명·전화번호 뒤 4자리 중 하나로 찾고, 상태·결제일로 좁힐 수 있다. 최대 10건.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "주문번호(ORD-…, 일부 가능)·반품번호(RT-…)·고객명·전화번호 뒤 4자리"},
                "status": {"type": "array", "items": {"type": "string", "enum": ["paid", "preparing", "packed", "shipped", "delivered", "cancelled"]}},
                "from_date": {"type": "string", "format": "date", "description": "결제일 시작 YYYY-MM-DD"},
                "to_date": {"type": "string", "format": "date"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 10, "default": 5},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "list_pending_approvals",
        "description": "승인 대기(pending) 카드 목록을 오래 기다린 순으로 본다. 종류·주문·금액·대기 시간·누가 만든 카드인지(origin)를 준다.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "kind": {"type": "array", "items": {"type": "string", "enum": APPROVAL_KIND_ENUM}},
                "limit": {"type": "integer", "minimum": 1, "maximum": 20, "default": 10},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "get_approval",
        "description": "승인 카드 1장의 상세(근거·실행할 내용·고객 답변 초안·빈칸)를 본다.",
        "inputSchema": {
            "type": "object",
            "required": ["approval_id"],
            "properties": {"approval_id": {"type": "integer"}},
            "additionalProperties": False,
        },
    },
    {
        "name": "list_delayed_shipments",
        "description": "지연 배송 목록을 본다. 결제 후 2영업일을 넘겨 출고되지 않은 주문(미출고)과 송장 위치가 24시간 넘게 바뀌지 않은 주문(정체)을 A-03 규칙 ①②와 같은 기준으로 계산한다.",
        "inputSchema": {
            "type": "object",
            "properties": {"limit": {"type": "integer", "minimum": 1, "maximum": 20, "default": 10}},
            "additionalProperties": False,
        },
    },
]

# assistant 프로필의 create_approval 설명(mcp-도구-목록 13번). 입력 스키마는 같다.
ASSISTANT_CREATE_APPROVAL_DESCRIPTION = (
    "셀러가 이번 메시지에서 처리·답변을 시킨 경우에만, 그 변경을 대표 승인 카드 초안으로 만든다. "
    "실행하거나 고객에게 보내지 않는다. 턴당 1장. "
    "고객 안내 문구 카드(AP-06)의 action은 {order_no(필수), reply_body(날짜·금액은 [입고 예정일]처럼 빈칸), "
    "promises:[{type(date|amount), text}]}."
)

PROFILE_TOOL_NAMES: dict[str, list[str]] = {
    "inquiry": [t["name"] for t in TOOLS],
    "assistant": [
        "get_order", "get_shipment", "get_product", "search_product_faq", "get_return_request",
        "check_return_eligibility", "calc_refund_amount", "create_approval",
        "search_orders", "list_pending_approvals", "get_approval", "list_delayed_shipments",
    ],
}
PROFILES = tuple(PROFILE_TOOL_NAMES)

ALL_TOOLS_BY_NAME: dict[str, dict[str, Any]] = {t["name"]: t for t in TOOLS + ASSISTANT_TOOLS}


def tools_for(profile: str) -> list[dict[str, Any]]:
    """프로필의 tools/list. assistant의 create_approval은 설명만 바꾼 복사본."""
    out = []
    for name in PROFILE_TOOL_NAMES[profile]:
        t = ALL_TOOLS_BY_NAME[name]
        if profile == "assistant" and name == "create_approval":
            t = {**t, "description": ASSISTANT_CREATE_APPROVAL_DESCRIPTION}
        out.append(t)
    return out


# A-01에게 주지 않는 실행 동작(D-004). tools/list에 없어야 한다.
EXECUTION_ACTIONS = [
    "execute_refund",
    "confirm_return",
    "confirm_exchange",
    "convert_cancel_to_return",
    "request_carrier_address_change",
]
