"""cs_mcp 확인용 클라이언트 (공식 MCP SDK stdio client).

    # 목 모드(기본): backend 없이 도구 목록 + 시나리오 호출 + 에러 케이스
    .venv\\Scripts\\python.exe mcp\\scripts\\try_tools.py

    # 실제 backend(:8000)로 조회 도구만 호출 (문의 ID 필요, .env의 SERVICE_TOKEN 사용)
    .venv\\Scripts\\python.exe mcp\\scripts\\try_tools.py --real --inquiry-id 1

확인 항목: tools/list가 13개, 2차 도구 5개·실행 동작 5개가 목록에 없음, 호출 결과가 {ok, data} / {ok:false, code}.
환경변수 값은 출력하지 않는다.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

import anyio
from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

MCP_DIR = Path(__file__).resolve().parents[1]

EXPECTED = [
    "get_order", "get_shipment", "get_product", "search_product_faq", "get_return_request",
    "check_return_eligibility", "calc_refund_amount", "update_shipping_address", "create_approval",
    "send_reply", "notify_seller", "add_inquiry_log", "set_inquiry_status",
]
PHASE2 = ["find_orders", "cancel_order", "create_return_request", "schedule_pickup", "send_sms"]
EXECUTION_ACTIONS = ["execute_refund", "confirm_return", "confirm_exchange", "convert_cancel_to_return",
                     "request_carrier_address_change"]

# (설명, 도구, 인자, 기대 ok, 기대 code 또는 None)
MOCK_CALLS: list[tuple[str, str, dict[str, Any], bool, str | None]] = [
    ("SC-01 배송조회", "get_shipment", {"order_no": "ORD-20261210-0087"}, True, None),
    ("SC-02 주문", "get_order", {"order_no": "ORD-20261204-0031"}, True, None),
    ("SC-02 반품 가능 여부", "check_return_eligibility", {"order_no": "ORD-20261204-0031", "reason": "defective"}, True, None),
    ("SC-02 승인 카드(AP-01)", "create_approval", {
        "kind": "AP-01", "summary": "수령 후 2일, 7일 이내. 불량 주장이라 판정 필요.",
        "action": {"order_no": "ORD-20261204-0031", "items": [{"order_item_id": 2, "quantity": 1}],
                   "reason": "defective", "judgement": "defective", "fee_payer": "seller"},
        "evidence": {"days_since_delivery": 2, "within_7_days": True, "default_fee_payer": "seller"}}, True, None),
    ("SC-03 반품 조회", "get_return_request", {"order_no": "ORD-20261201-0012"}, True, None),
    ("SC-03 환불 계산", "calc_refund_amount", {"return_no": "RT-1204-0005"}, True, None),
    ("SC-03 셀러 알림", "notify_seller", {"title": "RT-1204-0005 검수 대기 · 고객 환불 문의", "severity": "info",
                                      "order_no": "ORD-20261201-0012"}, True, None),
    ("SC-04 주소 변경", "update_shipping_address", {"order_no": "ORD-20261209-0044", "zip": "00000",
                                                 "address1": "경기도 ○○시 ○○로 12", "address2": "101동 1203호"}, True, None),
    ("SC-04 메모", "add_inquiry_log", {"note": "포장 완료 건 주소 변경 – 라벨 교체 후 완료 안내"}, True, None),
    ("SC-05 상품", "get_product", {"query": "밀폐용기 단품"}, True, None),
    ("SC-05 FAQ", "search_product_faq", {"query": "뚜껑 식세기"}, True, None),
    ("SC-05 승인 카드(AP-06)", "create_approval", {
        "kind": "AP-06", "summary": "화이트 L 재입고 일정 문의. 일정 약속이라 대표 확인 필요.",
        "action": {"reply_body": "화이트 L은 [입고 예정일] 입고 예정입니다.",
                   "promises": [{"type": "date", "text": "[입고 예정일]"}], "order_no": None}}, True, None),
    ("공통 답변", "send_reply", {"body": "문의 감사합니다."}, True, None),
    ("공통 상태", "set_inquiry_status", {"status": "answered", "inquiry_type": "Q-01"}, True, None),
    # 에러 케이스
    ("에러: 없는 주문", "get_order", {"order_no": "ORD-20990101-0001"}, False, "NOT_FOUND"),
    ("에러: 발송 후 주소 변경", "update_shipping_address", {"order_no": "ORD-20261210-0087", "zip": "1",
                                                      "address1": "x"}, False, "PRECONDITION"),
    ("에러: 필수 인자 없음", "check_return_eligibility", {"order_no": "ORD-20261204-0031"}, False, "VALIDATION"),
    ("에러: 실행 동작 직접 호출", "execute_refund", {"return_no": "RT-1204-0005"}, False, "NOT_FOUND"),
]

ASSISTANT_EXPECTED = [
    "get_order", "get_shipment", "get_product", "search_product_faq", "get_return_request",
    "check_return_eligibility", "calc_refund_amount", "create_approval",
    "search_orders", "list_pending_approvals", "get_approval", "list_delayed_shipments",
]
# assistant 프로필에 없어야 하는 것(mcp-도구-목록 1-2): 고객 발송·변경·기록 도구
ASSISTANT_FORBIDDEN = ["send_reply", "send_sms", "notify_seller", "add_inquiry_log", "set_inquiry_status",
                       "update_shipping_address", "cancel_order", "create_return_request", "schedule_pickup",
                       "find_orders"]

ASSISTANT_MOCK_CALLS: list[tuple[str, str, dict[str, Any], bool, str | None]] = [
    ("SC-06-T1 승인 대기 목록", "list_pending_approvals", {}, True, None),
    ("SC-06-T1 카드 상세", "get_approval", {"approval_id": 1}, True, None),
    ("SC-06-T2 주문 검색(이름)", "search_orders", {"query": "이수아"}, True, None),
    ("SC-06-T2 반품 조회", "get_return_request", {"order_no": "ORD-20261204-0031"}, True, None),
    ("SC-06-T3 지연 배송", "list_delayed_shipments", {}, True, None),
    ("SC-06-T4 주문(마스킹)", "get_order", {"order_no": "ORD-20261204-0052"}, True, None),
    ("SC-06-T4 카드 초안(AP-06)", "create_approval", {
        "kind": "AP-06", "summary": "셀러 요청: 출고 지연 사과와 출고일 안내. 일정 약속이라 승인 필요.",
        "action": {"order_no": "ORD-20261204-0052", "reply_body": "문하준 고객님, … 12/10(목) 오전에 출고하고 …",
                   "promises": [{"type": "date", "text": "12/10(목) 오전 출고"}]}}, True, None),
    ("검색: 전화 뒤 4자리", "search_orders", {"query": "0107"}, True, None),
    ("에러: 검색 조건 없음", "search_orders", {}, False, "VALIDATION"),
    ("에러: 없는 카드", "get_approval", {"approval_id": 999}, False, "NOT_FOUND"),
    ("에러: 프로필 밖 send_reply", "send_reply", {"body": "x"}, False, "NOT_FOUND"),
    ("에러: 카드 order_no 없음", "create_approval", {"kind": "AP-06", "summary": "x",
                                                  "action": {"reply_body": "x", "promises": []}}, False, "VALIDATION"),
]
ASSISTANT_REAL_CALLS: list[tuple[str, str, dict[str, Any], bool, str | None]] = [
    ("조회: 승인 대기", "list_pending_approvals", {}, True, None),
    ("조회: 지연 배송", "list_delayed_shipments", {}, True, None),
    ("조회: 주문 검색", "search_orders", {"query": "이수아"}, True, None),
]

# 실제 backend에서는 상태를 바꾸지 않는 조회·계산 도구만 부른다.
REAL_CALLS: list[tuple[str, str, dict[str, Any], bool, str | None]] = [
    ("조회: 상품", "get_product", {"query": "밀폐용기 단품"}, True, None),
    ("조회: FAQ", "search_product_faq", {"query": "뚜껑 식세기"}, True, None),
    ("조회: 배송(SC-01 주문)", "get_shipment", {"order_no": "ORD-20261210-0087"}, True, None),
]


def _summary(data: Any, limit: int = 220) -> str:
    s = json.dumps(data, ensure_ascii=False)
    return s if len(s) <= limit else s[:limit] + "…"


async def run(real: bool, inquiry_id: str | None, verbose: bool, profile: str = "inquiry",
              turn_id: str | None = None) -> int:
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env["MCP_MOCK"] = "0" if real else "1"
    env["CS_MCP_PROFILE"] = profile
    if profile == "assistant":
        env.pop("CS_INQUIRY_ID", None)
        env["CS_ASSISTANT_TURN_ID"] = turn_id or ("" if real else "1")
    else:
        env["CS_INQUIRY_ID"] = inquiry_id or ("" if real else "1")  # 목 모드는 아무 ID나(시작 검사용)
    env.setdefault("CS_RUN_ID", "")
    params = StdioServerParameters(command=sys.executable, args=["-m", "cs_mcp"], env=env, cwd=str(MCP_DIR))

    failures = 0
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            listed = await session.list_tools()
            names = [t.name for t in listed.tools]
            print(f"[tools/list] profile={profile} {len(names)}개: {', '.join(names)}")
            if profile == "assistant":
                ca = next((t for t in listed.tools if t.name == "create_approval"), None)
                checks = [
                    ("12개", len(names) == 12),
                    ("assistant 12개 이름 일치", sorted(names) == sorted(ASSISTANT_EXPECTED)),
                    ("발송·변경·기록 도구 없음(" + ", ".join(ASSISTANT_FORBIDDEN) + ")",
                     not any(n in names for n in ASSISTANT_FORBIDDEN)),
                    ("실행 동작 5개 없음", not any(n in names for n in EXECUTION_ACTIONS)),
                    ("create_approval 설명이 assistant용", bool(ca and "이번 메시지에서" in (ca.description or ""))),
                ]
            else:
                checks = [
                    ("13개", len(names) == 13),
                    ("1차 13개 이름 일치", sorted(names) == sorted(EXPECTED)),
                    ("2차 도구 5개 없음", not any(n in names for n in PHASE2)),
                    ("실행 동작 5개 없음(" + ", ".join(EXECUTION_ACTIONS) + ")", not any(n in names for n in EXECUTION_ACTIONS)),
                    ("19~22번 신규 도구 없음", not any(n in names for n in ASSISTANT_EXPECTED[8:])),
                ]
            checks.append(("모든 도구 inputSchema type=object", all(t.input_schema.get("type") == "object" for t in listed.tools)))
            for label, passed in checks:
                print(f"  {'PASS' if passed else 'FAIL'} {label}")
                failures += 0 if passed else 1

            print(f"\n[tools/call] 모드: {'real backend' if real else 'MCP_MOCK=1'}")
            calls = {("inquiry", False): MOCK_CALLS, ("inquiry", True): REAL_CALLS,
                     ("assistant", False): ASSISTANT_MOCK_CALLS, ("assistant", True): ASSISTANT_REAL_CALLS}[(profile, real)]
            for label, name, args, want_ok, want_code in calls:
                res = await session.call_tool(name, args)
                text = res.content[0].text if res.content else "{}"
                body = json.loads(text)
                passed = body.get("ok") == want_ok and (want_code is None or body.get("code") == want_code)
                failures += 0 if passed else 1
                shown = body.get("data") if body.get("ok") else {k: body.get(k) for k in ("code", "message", "details") if k in body}
                print(f"  {'PASS' if passed else 'FAIL'} {label}: {name} -> ok={body.get('ok')} "
                      f"{'' if body.get('ok') else body.get('code')}")
                if verbose or not passed:
                    print(f"       {_summary(shown, 2000 if verbose else 220)}")
                elif body.get("ok"):
                    print(f"       {_summary(shown)}")
    print(f"\n결과: {'모두 통과' if failures == 0 else f'실패 {failures}건'}")
    return 1 if failures else 0


def main() -> None:
    ap = argparse.ArgumentParser(description="cs_mcp 도구 목록·호출 확인")
    ap.add_argument("--real", action="store_true", help="MCP_MOCK=0, 실제 backend 호출(조회 도구만)")
    ap.add_argument("--inquiry-id", help="실제 모드에서 X-Inquiry-Id로 쓸 문의 ID")
    ap.add_argument("-v", "--verbose", action="store_true", help="결과 전체 출력")
    ap.add_argument("--profile", choices=["inquiry", "assistant"], default="inquiry", help="CS_MCP_PROFILE (D-037)")
    ap.add_argument("--turn", help="assistant 프로필 실제 모드에서 X-Assistant-Turn-Id로 쓸 턴 ID")
    a = ap.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(anyio.run(run, a.real, a.inquiry_id, a.verbose, a.profile, a.turn))


if __name__ == "__main__":
    main()
