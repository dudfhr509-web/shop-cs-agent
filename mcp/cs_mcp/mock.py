"""MCP_MOCK=1 고정 응답 (backend 없이 동작).

데이터는 docs/00-기획/시나리오.md 8장 SD-01~29, db-스키마.md 5-1 기준.
출력 모양은 mcp-도구-목록.md 2장 예시와 같다. 상태는 저장하지 않는다(같은 입력 → 같은 출력).
ID·주소·시각·스펙은 backend/seed/seed.py가 빈 DB에 만드는 값과 같다(D-024, AUTOINCREMENT 순서 D-019).
문서 예시 값(상품 15, 옵션 41/42, 주문 상품 221)은 예시라 따르지 않는다.

"현재 시각"은 주문마다 그 시나리오의 문의 시각(1차-범위 2-3)으로 둔다
(SC-01 12/11 22:40, SC-02 12/09 10:20, SC-03 12/09 11:30, SC-04 12/09 15:40, SC-05 12/07 13:40).
"""

from __future__ import annotations

import copy
import os
import re
from datetime import datetime
from typing import Any

from .result import ToolError

# ---------------------------------------------------------------- 정책 상수 (SD-30)
SHIPPING_FEE = 3000
FREE_SHIPPING_MIN = 30000
RETURN_SHIPPING_FEE = 6000

# ---------------------------------------------------------------- 상품 (SD-10~15, ID는 시드 순서 1~6)
PRODUCTS: dict[int, dict[str, Any]] = {
    1: {
        "product_id": 1, "name": "원목 손잡이 세라믹 식기 4인 세트", "category": "ceramic", "price": 42000,
        "spec": {"size": "접시 4·볼 4·머그 4 (12p)", "capacity_ml": None, "material": "세라믹(석기), 손잡이 아카시아 원목",
                 "dishwasher_safe": False, "microwave_safe": False, "oven_safe": False, "origin": "국내",
                 "care_notes": "원목 손잡이는 물에 오래 담그지 말고 손세척"},
        "description": "원목 손잡이가 달린 무광 세라믹 식기 4인 세트. 집들이 선물 포장 가능.",
        "options": [{"option_id": 1, "name": "기본", "extra_price": 0, "stock": 23, "restock_note": None}],
    },
    2: {
        "product_id": 2, "name": "아카시아 원목 도마 L", "category": "wood", "price": 32000,
        "spec": {"size": "400x260x20mm", "capacity_ml": None, "material": "아카시아 원목(통원목)", "dishwasher_safe": False,
                 "microwave_safe": False, "oven_safe": False, "origin": "베트남",
                 "care_notes": "사용 후 세워서 건조, 식세기·열탕 금지, 월 1회 오일 관리"},
        "description": "통원목으로 만든 아카시아 도마 L 사이즈.",
        "options": [{"option_id": 2, "name": "기본", "extra_price": 0, "stock": 17, "restock_note": None}],
    },
    3: {
        "product_id": 3, "name": "모던 사각 밀폐용기 5종 세트", "category": "storage", "price": 19000,
        "spec": {"size": "S·M·L·XL·XXL 5종", "capacity_ml": None, "material": "본체 PP, 뚜껑 PP+실리콘 패킹",
                 "dishwasher_safe": True, "microwave_safe": True, "oven_safe": False, "origin": "국내",
                 "care_notes": "뚜껑 실리콘 패킹은 식세기 상단 칸만"},
        "description": "사이즈별 5종 구성 사각 밀폐용기 세트.",
        "options": [{"option_id": 3, "name": "기본", "extra_price": 0, "stock": 31, "restock_note": None}],
    },
    4: {
        "product_id": 4, "name": "스테인리스 수저통", "category": "storage", "price": 12000,
        "spec": {"size": "Φ90x140mm", "capacity_ml": None, "material": "스테인리스(STS304)", "dishwasher_safe": True,
                 "microwave_safe": False, "oven_safe": False, "origin": "국내", "care_notes": None},
        "description": "물 빠짐 구멍이 있는 스테인리스 수저통.",
        "options": [{"option_id": 4, "name": "기본", "extra_price": 0, "stock": 40, "restock_note": None}],
    },
    5: {
        "product_id": 5, "name": "무광 세라믹 머그(아이보리)", "category": "ceramic", "price": 11000,
        "spec": {"size": "Φ85x95mm", "capacity_ml": 350, "material": "세라믹(석기) 무광 유약", "dishwasher_safe": True,
                 "microwave_safe": True, "oven_safe": False, "origin": "국내", "care_notes": None},
        "description": "손에 감기는 무광 아이보리 머그 350ml.",
        "options": [{"option_id": 5, "name": "아이보리", "extra_price": 0, "stock": 26, "restock_note": None}],
    },
    6: {
        "product_id": 6, "name": "모던 사각 밀폐용기 단품", "category": "storage", "price": 9000,
        "spec": {"size": "L 1.2L", "capacity_ml": 1200, "material": "본체 PP, 뚜껑 PP+실리콘 패킹", "dishwasher_safe": True,
                 "microwave_safe": True, "oven_safe": False, "origin": "국내", "care_notes": "뚜껑 실리콘 패킹은 식세기 상단 칸만"},
        "description": "5종 세트의 L 사이즈 단품. 색상 2종.",
        "options": [
            {"option_id": 6, "name": "화이트 L", "extra_price": 0, "stock": 0, "restock_note": "12월 말 입고 예정(미확정)"},
            {"option_id": 7, "name": "그레이 L", "extra_price": 0, "stock": 14, "restock_note": None},
        ],
    },
}

# ---------------------------------------------------------------- FAQ (SD-16, 시드는 1건)
FAQS: list[dict[str, Any]] = [
    {"faq_id": 1, "product_id": 6, "question": "뚜껑도 식기세척기 되나요?",
     "answer": "본체는 식기세척기·전자레인지 모두 가능합니다. 뚜껑은 실리콘 패킹이 있어 식기세척기 상단 칸에서만 세척해 주세요.",
     "keywords": "식세기 식기세척기 세척 뚜껑 패킹 상단"},
]

# ---------------------------------------------------------------- 주문·배송 (SD-20~28, 주문 상품 ID 1~6)
def _item(oi: int, pid: int, opt: int, qty: int) -> dict[str, Any]:
    p = PRODUCTS[pid]
    o = next(x for x in p["options"] if x["option_id"] == opt)
    unit = p["price"] + o["extra_price"]
    return {"order_item_id": oi, "product_id": pid, "option_id": opt, "product_name": p["name"],
            "option_name": o["name"], "unit_price": unit, "quantity": qty, "line_total": unit * qty}


def _ev(at: str, loc: str, desc: str) -> dict[str, str]:
    return {"occurred_at": at, "location": loc, "description": desc}


ORDERS: dict[str, dict[str, Any]] = {
    # SD-20 / SD-25, SC-01
    "ORD-20261210-0087": {
        "_now": "2026-12-11T22:40:00+09:00", "_customer": "C-101",
        "order_no": "ORD-20261210-0087", "status": "shipped",
        "items": [_item(1, 1, 1, 1)], "shipping_fee": 0, "remote_area_fee": 0,
        "recipient": {"name": "김도윤", "phone": "010-0000-**01", "zip": "00101", "address1": "서울 ○○구 ○○로 101", "address2": "가상아파트 3동 502호"},
        "is_remote_area": False, "relabel_required": False,
        "paid_at": "2026-12-10T17:20:00+09:00", "packed_at": "2026-12-11T10:30:00+09:00",
        "shipped_at": "2026-12-11T17:00:00+09:00", "delivered_at": None, "cancelled_at": None,
        "shipment": {"carrier": "한빛택배", "tracking_no": "HB-6120-4471-0087", "status": "in_transit",
                     "current_location": "옥천HUB", "last_event_at": "2026-12-11T21:05:00+09:00",
                     "estimated_delivery_date": "2026-12-12", "address_change_status": "none",
                     "events": [_ev("2026-12-11T17:00:00+09:00", "경기광주 터미널", "집하"),
                                _ev("2026-12-11T21:05:00+09:00", "옥천HUB", "간선 상차")]},
    },
    # SD-21 / SD-26, SC-02
    "ORD-20261204-0031": {
        "_now": "2026-12-09T10:20:00+09:00", "_customer": "C-102",
        "order_no": "ORD-20261204-0031", "status": "delivered",
        "items": [_item(2, 2, 2, 1)], "shipping_fee": 0, "remote_area_fee": 0,
        "recipient": {"name": "이수아", "phone": "010-0000-**02", "zip": "00102", "address1": "인천 ○○구 ○○로 22", "address2": "가상빌라 201호"},
        "is_remote_area": False, "relabel_required": False,
        "paid_at": "2026-12-04T09:48:00+09:00", "packed_at": "2026-12-04T14:20:00+09:00",
        "shipped_at": "2026-12-04T17:00:00+09:00", "delivered_at": "2026-12-07T14:20:00+09:00", "cancelled_at": None,
        "shipment": {"carrier": "한빛택배", "tracking_no": "HB-6120-4471-0031", "status": "delivered",
                     "current_location": "인천 ○○구 배송지", "last_event_at": "2026-12-07T14:20:00+09:00",
                     "estimated_delivery_date": "2026-12-07", "address_change_status": "none", "events": []},
    },
    # SD-22 / SD-27, SC-03
    "ORD-20261201-0012": {
        "_now": "2026-12-09T11:30:00+09:00", "_customer": "C-103",
        "order_no": "ORD-20261201-0012", "status": "delivered",
        "items": [_item(3, 3, 3, 1), _item(4, 4, 4, 1)], "shipping_fee": 0, "remote_area_fee": 0,
        "recipient": {"name": "박준호", "phone": "010-0000-**03", "zip": "00103", "address1": "대전 ○○구 ○○로 33", "address2": "가상마을 7단지 104동 1101호"},
        "is_remote_area": False, "relabel_required": False,
        "paid_at": "2026-12-01T10:05:00+09:00", "packed_at": "2026-12-01T14:10:00+09:00",
        "shipped_at": "2026-12-01T17:00:00+09:00", "delivered_at": "2026-12-03T13:30:00+09:00", "cancelled_at": None,
        "shipment": {"carrier": "한빛택배", "tracking_no": "HB-6120-4471-0012", "status": "delivered",
                     "current_location": "대전 ○○구 배송지", "last_event_at": "2026-12-03T13:30:00+09:00",
                     "estimated_delivery_date": "2026-12-03", "address_change_status": "none", "events": []},
    },
    # SD-23 / SD-28, SC-04
    "ORD-20261209-0044": {
        "_now": "2026-12-09T15:40:00+09:00", "_customer": "C-104",
        "order_no": "ORD-20261209-0044", "status": "packed",
        "items": [_item(5, 5, 5, 2)], "shipping_fee": SHIPPING_FEE, "remote_area_fee": 0,
        "recipient": {"name": "최하린", "phone": "010-0000-**04", "zip": "00104", "address1": "서울 ○○구 ○○대로 200", "address2": "가상타워 8층 (회사)"},
        "is_remote_area": False, "relabel_required": False,
        "paid_at": "2026-12-09T09:12:00+09:00", "packed_at": "2026-12-09T14:50:00+09:00",
        "shipped_at": None, "delivered_at": None, "cancelled_at": None,
        "shipment": {"carrier": "한빛택배", "tracking_no": "HB-6120-4471-0144", "status": "ready",
                     "current_location": "", "last_event_at": "2026-12-09T14:50:00+09:00",
                     "estimated_delivery_date": None, "address_change_status": "none", "events": []},
    },
    # SD-24, SC-05
    "ORD-20261120-0058": {
        "_now": "2026-12-07T13:40:00+09:00", "_customer": "C-105",
        "order_no": "ORD-20261120-0058", "status": "delivered",
        "items": [_item(6, 6, 7, 2)], "shipping_fee": SHIPPING_FEE, "remote_area_fee": 0,
        "recipient": {"name": "정민서", "phone": "010-0000-**05", "zip": "00105", "address1": "경기 ○○시 ○○로 55", "address2": "가상하이츠 1203호"},
        "is_remote_area": False, "relabel_required": False,
        "paid_at": "2026-11-20T11:25:00+09:00", "packed_at": "2026-11-20T14:30:00+09:00",
        "shipped_at": "2026-11-20T17:00:00+09:00", "delivered_at": "2026-11-22T12:10:00+09:00", "cancelled_at": None,
        "shipment": None,  # 시드 SD-25~28에 SD-24 송장 없음
    },
    # SD-33, SC-06 미출고 지연(C-107). ID는 시드에서 SD-24 다음 순서(주문 6, 주문 상품 7)
    "ORD-20261204-0052": {
        "_now": "2026-12-09T16:10:00+09:00", "_customer": "C-107",
        "order_no": "ORD-20261204-0052", "status": "paid",
        "items": [_item(7, 2, 2, 1)], "shipping_fee": 0, "remote_area_fee": 0,
        "recipient": {"name": "문하준", "phone": "010-0000-**07", "zip": "00107", "address1": "서울 마포구 ○○로 107", "address2": "가상빌 107호"},
        "is_remote_area": False, "relabel_required": False,
        "paid_at": "2026-12-04T14:10:00+09:00", "packed_at": None,
        "shipped_at": None, "delivered_at": None, "cancelled_at": None,
        "shipment": None,
    },
    # SD-34 / SD-35, SC-06 위치 정체(C-108)
    "ORD-20261207-0071": {
        "_now": "2026-12-09T16:10:00+09:00", "_customer": "C-108",
        "order_no": "ORD-20261207-0071", "status": "shipped",
        "items": [_item(8, 5, 5, 2)], "shipping_fee": SHIPPING_FEE, "remote_area_fee": 0,
        "recipient": {"name": "배지안", "phone": "010-0000-**08", "zip": "00108", "address1": "대전 ○○구 ○○로 108", "address2": "가상타운 801호"},
        "is_remote_area": False, "relabel_required": False,
        "paid_at": "2026-12-07T10:05:00+09:00", "packed_at": "2026-12-07T14:00:00+09:00",
        "shipped_at": "2026-12-07T17:00:00+09:00", "delivered_at": None, "cancelled_at": None,
        "shipment": {"carrier": "한빛택배", "tracking_no": "HB-6120-4471-0171", "status": "in_transit",
                     "current_location": "대전HUB", "last_event_at": "2026-12-08T09:30:00+09:00",
                     "estimated_delivery_date": "2026-12-08", "address_change_status": "none",
                     "events": [_ev("2026-12-07T17:00:00+09:00", "경기광주 터미널", "집하"),
                                _ev("2026-12-08T09:30:00+09:00", "대전HUB", "간선 하차")]},
    },
}
for _o in ORDERS.values():
    _o["items_total"] = sum(i["line_total"] for i in _o["items"])
    _o["total_amount"] = _o["items_total"] + _o["shipping_fee"] + _o["remote_area_fee"]
    _o["_phone"] = "010-0000-0" + _o["_customer"][2:]  # 시드 customers.phone (C-101 → 010-0000-0101)

# ---------------------------------------------------------------- 반품 (SD-29)
RETURNS: dict[str, dict[str, Any]] = {
    "RT-1204-0005": {
        "return_no": "RT-1204-0005", "order_no": "ORD-20261201-0012", "kind": "return", "reason": "change_of_mind",
        "status": "picked_up", "fee_payer": "customer", "return_shipping_fee": RETURN_SHIPPING_FEE,
        "items": [{"order_item_id": 3, "product_name": "모던 사각 밀폐용기 5종 세트", "option_name": "기본",
                   "unit_price": 19000, "quantity": 1}],
        "exchange_option": None, "pickup_date": "2026-12-07", "picked_up_at": "2026-12-08T11:00:00+09:00",
        "inspection_result": None, "refund_amount": None, "created_at": "2026-12-04T11:00:00+09:00",
    },
    # SC-02 AP-01 승인 뒤 상태(SC-06-T2가 보는 값). 번호는 데모 중 매겨지므로 문서 예시 값.
    "RT-1209-0007": {
        "return_no": "RT-1209-0007", "order_no": "ORD-20261204-0031", "kind": "return", "reason": "defective",
        "status": "pickup_scheduled", "fee_payer": "seller", "return_shipping_fee": 0,
        "items": [{"order_item_id": 2, "product_name": "아카시아 원목 도마 L", "option_name": "기본",
                   "unit_price": 32000, "quantity": 1}],
        "exchange_option": None, "pickup_date": "2026-12-10", "picked_up_at": None,
        "inspection_result": None, "refund_amount": None, "created_at": "2026-12-09T10:35:00+09:00",
    },
}

# ---------------------------------------------------------------- 승인 카드 (SD-36 문의 / SD-37 카드, SC-06-T1)
APPROVALS: dict[int, dict[str, Any]] = {
    1: {
        "id": 1, "kind": "AP-06", "status": "pending", "title": "대량구매 견적 답변(금액 약속)",
        "summary": "아카시아 원목 도마 L 20개 단체 구매 문의. 고객 희망 할인 15%. 단가·합계는 대표 확인 필요.",
        "inquiry": {"id": 1, "channel": "talktalk",
                    "body": "회사 연말 선물로 아카시아 도마 L 20개 사려는데 단체 할인 되나요? 15% 정도면 바로 주문할게요",
                    "received_at": "2026-12-09T09:40:00+09:00"},
        "customer": {"id": 6, "name": "오세린"}, "order": None, "return": None,
        "evidence": {"product_name": "아카시아 원목 도마 L", "unit_price": 32000, "quantity": 20, "requested_discount_pct": 15},
        "action": {"reply_body": "오세린 고객님, 아카시아 원목 도마 L 20개 단체 구매 견적 안내드립니다. 1개당 [단가]원, 합계 [합계]원(무료배송)입니다.",
                   "promises": [{"type": "amount", "text": "1개당 [단가]원, 합계 [합계]원"}], "order_no": None},
        "draft_reply": "오세린 고객님, 아카시아 원목 도마 L 20개 단체 구매 견적 안내드립니다. 1개당 [단가]원, 합계 [합계]원(무료배송)입니다.",
        "draft_blanks": ["[단가]", "[합계]"],
        "origin": "agent", "created_by": "agent", "requested_by": None, "request_text": None,
        "created_at": "2026-12-09T09:41:00+09:00", "waiting_minutes": 389, "decision": None,
        "_channel": "talktalk", "_warnings": [],
    },
}
ASSISTANT_NOW = "2026-12-09T16:10:00+09:00"  # SC-06 시계


# ---------------------------------------------------------------- 공통 도우미
def _dt(s: str) -> datetime:
    return datetime.fromisoformat(s)


def _order(order_no: str) -> dict[str, Any]:
    o = ORDERS.get(order_no)
    if o is None:
        raise ToolError("NOT_FOUND", f"주문을 찾을 수 없습니다: {order_no}")
    return o


def _public_order(o: dict[str, Any]) -> dict[str, Any]:
    out = {k: copy.deepcopy(v) for k, v in o.items() if not k.startswith("_")}
    return out


def _now_for(o: dict[str, Any]) -> datetime:
    return _dt(o["_now"])


# ---------------------------------------------------------------- 도구별 목 응답
def get_order(args: dict[str, Any]) -> dict[str, Any]:
    return _public_order(_order(args["order_no"]))


def get_shipment(args: dict[str, Any]) -> dict[str, Any]:
    o = _order(args["order_no"])
    sh = copy.deepcopy(o.get("shipment"))
    hours = None
    stuck = False
    if sh and sh.get("last_event_at"):
        hours = round((_now_for(o) - _dt(sh["last_event_at"])).total_seconds() / 3600, 1)
        stuck = sh["status"] != "delivered" and hours >= 24
    return {"order_no": o["order_no"], "order_status": o["status"], "shipment": sh,
            "hours_since_last_event": hours, "is_stuck": stuck}


def _product_view(p: dict[str, Any]) -> dict[str, Any]:
    out = copy.deepcopy(p)
    for opt in out["options"]:
        opt["in_stock"] = opt["stock"] > 0
        # 키 순서를 문서 예시와 맞춤
        rn = opt.pop("restock_note")
        opt["restock_note"] = rn
    return out


def get_product(args: dict[str, Any]) -> dict[str, Any]:
    if "product_id" not in args and not args.get("query"):
        raise ToolError("VALIDATION", "product_id 또는 query 중 하나가 필요합니다.",
                        {"fields": {"product_id": "product_id 또는 query 필수"}})
    if "product_id" in args:
        p = PRODUCTS.get(args["product_id"])
        return {"products": [_product_view(p)] if p else []}
    tokens = [t for t in re.split(r"\s+", args["query"].strip()) if t]
    found = [p for p in PRODUCTS.values() if all(t in p["name"] for t in tokens)]
    return {"products": [_product_view(p) for p in found[:3]]}


def _bigrams(text: str) -> set[str]:
    s = re.sub(r"[^0-9A-Za-z가-힣]", "", text)
    return {s[i:i + 2] for i in range(len(s) - 1)}


def search_product_faq(args: dict[str, Any]) -> dict[str, Any]:
    q = _bigrams(args["query"])
    pid = args.get("product_id")
    limit = args.get("limit", 3)
    results = []
    for f in FAQS:
        if pid is not None and f["product_id"] not in (pid, None):
            continue
        target = _bigrams(f["question"] + f["answer"] + f["keywords"])
        score = round(len(q & target) / len(q), 2) if q else 0.0
        if score >= 0.1:
            results.append({"faq_id": f["faq_id"], "product_id": f["product_id"], "question": f["question"],
                            "answer": f["answer"], "score": score})
    results.sort(key=lambda r: -r["score"])
    return {"results": results[:limit]}


def get_return_request(args: dict[str, Any]) -> dict[str, Any]:
    if args.get("return_no"):
        r = RETURNS.get(args["return_no"])
        if r is None:
            raise ToolError("NOT_FOUND", f"반품을 찾을 수 없습니다: {args['return_no']}")
        return {"returns": [copy.deepcopy(r)]}
    if args.get("order_no"):
        _order(args["order_no"])
        return {"returns": [copy.deepcopy(r) for r in RETURNS.values() if r["order_no"] == args["order_no"]]}
    raise ToolError("VALIDATION", "return_no 또는 order_no 중 하나가 필요합니다.",
                    {"fields": {"return_no": "return_no 또는 order_no 필수"}})


def check_return_eligibility(args: dict[str, Any]) -> dict[str, Any]:
    o = _order(args["order_no"])
    reason = args["reason"]
    kind = args.get("kind", "return")
    status = o["status"]
    days = None
    within = False
    if o["delivered_at"]:
        days = (_now_for(o).date() - _dt(o["delivered_at"]).date()).days
        within = days <= 7
    fee_payer = {"change_of_mind": "customer", "defective": "seller", "damaged": "seller",
                 "wrong_item": "seller"}.get(reason)
    notes: list[str] = []
    if status in ("paid", "preparing", "packed"):
        auto, required = False, None
        notes.append("발송 전 주문은 cancel_order 대상")
    else:
        auto = kind == "return" and reason == "change_of_mind" and status == "delivered" and within
        if auto:
            required = None
        elif kind == "exchange":
            required = "AP-02"
        elif status == "shipped":
            required = "AP-04"
        else:
            required = "AP-01"
        if reason in ("defective", "damaged") and required == "AP-01":
            notes.append("불량 주장은 대표 판정 필요")
        if status == "delivered" and not within:
            notes.append("수령 후 7일 초과")
    return {"order_no": o["order_no"], "order_status": status, "delivered_at": o["delivered_at"],
            "days_since_delivery": days, "within_7_days": within, "reason": reason, "kind": kind,
            "default_fee_payer": fee_payer, "auto_confirmable": auto, "required_approval": required, "notes": notes}


def _calc(o: dict[str, Any], items: list[dict[str, Any]], fee_payer: str, return_no: str | None) -> dict[str, Any]:
    by_id = {i["order_item_id"]: i for i in o["items"]}
    items_refund = 0
    returned_qty = 0
    for it in items:
        line = by_id.get(it["order_item_id"])
        if line is None:
            raise ToolError("VALIDATION", f"주문에 없는 order_item_id: {it['order_item_id']}",
                            {"fields": {"items": "주문에 없는 상품"}})
        if it["quantity"] > line["quantity"]:
            raise ToolError("VALIDATION", "반품 수량이 주문 수량보다 많습니다.", {"fields": {"items": "수량 초과"}})
        items_refund += line["unit_price"] * it["quantity"]
        returned_qty += it["quantity"]
    total_qty = sum(i["quantity"] for i in o["items"])
    partial = returned_qty < total_qty
    remaining = o["items_total"] - items_refund

    ret_fee = -RETURN_SHIPPING_FEE if fee_payer == "customer" else 0
    initial_fee = 0
    notes: list[str] = []
    if fee_payer == "customer" and partial and o["shipping_fee"] == 0 and remaining < FREE_SHIPPING_MIN:
        initial_fee = -SHIPPING_FEE
        notes.append(f"남은 주문 금액 {remaining:,}원 < {FREE_SHIPPING_MIN:,}원 → 처음 무료였던 배송비 {SHIPPING_FEE:,}원 차감")
    ship_refund = o["shipping_fee"] + o["remote_area_fee"] if (not partial and fee_payer == "seller") else 0

    amount = max(0, items_refund + ret_fee + initial_fee + ship_refund)
    if amount > o["total_amount"]:
        notes.append(f"결제액 {o['total_amount']:,}원을 넘어 결제액으로 조정")
        amount = o["total_amount"]

    lines = [{"label": "반품 상품", "amount": items_refund}]
    if ret_fee:
        lines.append({"label": "반품 배송비(고객 부담)", "amount": ret_fee})
    if initial_fee:
        lines.append({"label": "초기 배송비(무료배송 조건 깨짐)", "amount": initial_fee})
    if ship_refund:
        lines.append({"label": "배송비 환불", "amount": ship_refund})
    return {"order_no": o["order_no"], "return_no": return_no, "fee_payer": fee_payer,
            "breakdown": {"items_refund": items_refund, "return_shipping_fee": ret_fee,
                          "initial_shipping_fee": initial_fee, "shipping_refund": ship_refund,
                          "refund_amount": amount, "lines": lines, "notes": notes},
            "refund_amount": amount, "is_final": False}


def calc_refund_amount(args: dict[str, Any]) -> dict[str, Any]:
    if args.get("return_no"):
        if any(k in args for k in ("order_no", "items", "fee_payer")):
            raise ToolError("VALIDATION", "return_no만 주거나 order_no+items+fee_payer를 주세요.",
                            {"fields": {"return_no": "다른 필드와 같이 쓸 수 없음"}})
        r = RETURNS.get(args["return_no"])
        if r is None:
            raise ToolError("NOT_FOUND", f"반품을 찾을 수 없습니다: {args['return_no']}")
        items = [{"order_item_id": i["order_item_id"], "quantity": i["quantity"]} for i in r["items"]]
        return _calc(_order(r["order_no"]), items, r["fee_payer"], r["return_no"])
    if not (args.get("order_no") and args.get("items") and args.get("fee_payer")):
        raise ToolError("VALIDATION", "return_no 또는 order_no+items+fee_payer가 필요합니다.",
                        {"fields": {"return_no": "return_no 또는 order_no+items+fee_payer 필수"}})
    return _calc(_order(args["order_no"]), args["items"], args["fee_payer"], None)


def update_shipping_address(args: dict[str, Any]) -> dict[str, Any]:
    o = _order(args["order_no"])
    st = o["status"]
    if st in ("shipped", "delivered"):
        raise ToolError("PRECONDITION", "발송된 주문은 배송지를 바꿀 수 없습니다.",
                        {"order_status": st, "suggest_approval": "AP-05"})
    if st == "cancelled":
        raise ToolError("PRECONDITION", "취소된 주문입니다.", {"order_status": st})
    cur = o["recipient"]
    new = {"recipient_name": args.get("recipient_name") or cur["name"], "zip": args["zip"],
           "address1": args["address1"], "address2": args.get("address2", "")}
    changed = (new["zip"], new["address1"], new["address2"]) != (cur["zip"], cur["address1"], cur["address2"]) \
        or new["recipient_name"] != cur["name"] or "recipient_phone" in args
    relabel = st == "packed"
    return {"order_no": o["order_no"], "status": st, "changed": changed, "new_address": new,
            "relabel_required": relabel, "seller_notified": relabel,
            "completion_notice": "after_relabel" if relabel else "now"}


_APPROVAL_META = {
    "AP-01": (3, "불량 반품 판정 · 반품 배송비 부담 결정",
              ["반품 확정(배송비 {fee} 부담)", "회수 접수", "고객 답변 발송", "회수 안내 문자 발송"]),
    "AP-02": (4, "교환 승인 · 교환 옵션 재고 차감",
              ["교환 확정", "교환 옵션 재고 차감", "회수 접수", "고객 답변 발송"]),
    "AP-03": (5, "환불 금액 승인", ["환불 실행", "고객 답변 발송", "환불 완료 문자 발송"]),
    "AP-04": (6, "발송 후 취소 요청 → 반품 전환", ["변심 반품 생성(고객 부담)", "고객 답변 발송"]),
    "AP-05": (7, "발송 후 배송지 변경 요청", ["택배사 주소 변경 요청", "고객 답변 발송"]),
    "AP-06": (8, "약속이 담긴 답변 확인", ["답변 발송"]),
}

_AP_REQUIRED = {
    "AP-01": ["order_no", "items", "reason", "judgement", "fee_payer"],
    "AP-02": ["order_no", "items", "reason", "exchange_option_id", "fee_payer"],
    "AP-03": ["return_no"],
    "AP-04": ["order_no", "items"],
    "AP-05": ["order_no", "new_address"],
    "AP-06": ["reply_body", "promises"],
}


def create_approval(args: dict[str, Any]) -> dict[str, Any]:
    kind = args["kind"]
    action = args["action"]
    missing = [k for k in _AP_REQUIRED[kind] if k not in action]
    if missing:
        raise ToolError("VALIDATION", f"{kind} action에 필요한 필드가 없습니다: {', '.join(missing)}",
                        {"fields": {f"action.{k}": "필수" for k in missing}})
    return_no = None
    if kind in ("AP-01", "AP-02", "AP-04", "AP-05"):
        o = _order(action["order_no"])
        need = {"AP-01": ("delivered",), "AP-02": ("delivered",), "AP-04": ("shipped", "delivered"),
                "AP-05": ("shipped",)}[kind]
        if o["status"] not in need:
            raise ToolError("PRECONDITION", f"{kind} 사전조건 불일치(주문 상태 {o['status']}).",
                            {"order_status": o["status"]})
        if kind in ("AP-01", "AP-02"):
            return_no = "RT-1209-0007"
    elif kind == "AP-03":
        r = RETURNS.get(action["return_no"])
        if r is None:
            raise ToolError("NOT_FOUND", f"반품을 찾을 수 없습니다: {action['return_no']}")
        if r["status"] != "refund_pending":
            raise ToolError("PRECONDITION", "반품이 환불 대기 상태가 아닙니다.", {"return_status": r["status"]})
        return_no = r["return_no"]
    approval_id, title, steps = _APPROVAL_META[kind]
    fee = {"seller": "판매자", "customer": "고객"}.get(action.get("fee_payer"), "")
    steps = [s.format(fee=fee) for s in steps]
    return {"approval_id": approval_id, "kind": kind, "status": "pending", "title": title,
            "return_no": return_no, "planned_steps": steps, "existing": False}


def send_reply(args: dict[str, Any]) -> dict[str, Any]:
    return {"message_id": 41, "sent": True, "blocked": False, "reasons": [], "approval_id": None, "duplicate": False}


def notify_seller(args: dict[str, Any]) -> dict[str, Any]:
    if args.get("order_no"):
        _order(args["order_no"])
    return {"notification_id": 12}


def add_inquiry_log(args: dict[str, Any]) -> dict[str, Any]:
    return {"log_id": 95}


def _inquiry_id() -> int:
    v = os.environ.get("CS_INQUIRY_ID", "").strip()
    return int(v) if v.isdigit() else 1


def set_inquiry_status(args: dict[str, Any]) -> dict[str, Any]:
    return {"inquiry_id": _inquiry_id(), "status": args["status"], "inquiry_type": args.get("inquiry_type")}


HANDLERS = {
    "get_order": get_order,
    "get_shipment": get_shipment,
    "get_product": get_product,
    "search_product_faq": search_product_faq,
    "get_return_request": get_return_request,
    "check_return_eligibility": check_return_eligibility,
    "calc_refund_amount": calc_refund_amount,
    "update_shipping_address": update_shipping_address,
    "create_approval": create_approval,
    "send_reply": send_reply,
    "notify_seller": notify_seller,
    "add_inquiry_log": add_inquiry_log,
    "set_inquiry_status": set_inquiry_status,
}


# ---------------------------------------------------------------- A-04 (assistant 프로필) 신규 도구
def _mask_phone(full: str) -> str:
    return "010-****-" + full[-4:]


def _mask_order_view(o: dict[str, Any], view: dict[str, Any]) -> dict[str, Any]:
    """assistant 범위 마스킹(api-spec 6-1): 전화 010-****-1234, 주소는 시·구까지, address2 제거."""
    rec = view.get("recipient")
    if isinstance(rec, dict):
        a1 = " ".join((rec.get("address1") or "").split()[:2])
        view["recipient"] = {"name": rec.get("name"), "phone": _mask_phone(o["_phone"]), "zip": rec.get("zip"),
                             "address1": a1}
    return view


def _items_summary(o: dict[str, Any]) -> str:
    first = o["items"][0]
    s = f"{first['product_name']} {first['quantity']}개"
    return s + (f" 외 {len(o['items']) - 1}건" if len(o["items"]) > 1 else "")


_RETURN_OPEN = ("completed", "rejected")


def search_orders(args: dict[str, Any]) -> dict[str, Any]:
    q = (args.get("query") or "").strip()
    status = args.get("status")
    frm, to = args.get("from_date"), args.get("to_date")
    if not (q or status or frm):
        raise ToolError("VALIDATION", "query·status·from_date 중 하나 이상이 필요합니다.",
                        {"fields": {"query": "query·status·from_date 중 하나 필수"}})
    found = []
    for o in ORDERS.values():
        if q:
            if q.upper().startswith("ORD-"):
                hit = q.upper() in o["order_no"]
            elif q.upper().startswith("RT-"):
                hit = any(r["order_no"] == o["order_no"] and q.upper() in r["return_no"] for r in RETURNS.values())
            elif re.fullmatch(r"\d{4}", q):
                hit = o["_phone"].endswith(q)
            else:
                hit = q in o["recipient"]["name"]
            if not hit:
                continue
        if status and o["status"] not in status:
            continue
        day = o["paid_at"][:10]
        if (frm and day < frm) or (to and day > to):
            continue
        found.append(o)
    found.sort(key=lambda o: o["paid_at"], reverse=True)
    limit = args.get("limit", 5)
    out = []
    for o in found[:limit]:
        rets = [r for r in RETURNS.values() if r["order_no"] == o["order_no"] and r["status"] not in _RETURN_OPEN]
        rets.sort(key=lambda r: r["created_at"], reverse=True)
        out.append({
            "order_no": o["order_no"], "status": o["status"],
            "customer": {"customer_code": o["_customer"], "name": o["recipient"]["name"], "phone": _mask_phone(o["_phone"])},
            "items_summary": _items_summary(o), "total_amount": o["total_amount"],
            "paid_at": o["paid_at"], "shipped_at": o["shipped_at"], "delivered_at": o["delivered_at"],
            "open_return": {"return_no": rets[0]["return_no"], "status": rets[0]["status"]} if rets else None,
            "pending_approval_ids": [],
        })
    return {"orders": out, "total": len(found), "truncated": len(found) > limit}


def _approval_public(a: dict[str, Any]) -> dict[str, Any]:
    return {k: copy.deepcopy(v) for k, v in a.items() if not k.startswith("_")}


def list_pending_approvals(args: dict[str, Any]) -> dict[str, Any]:
    kinds = args.get("kind")
    items = []
    for a in sorted(APPROVALS.values(), key=lambda a: a["created_at"]):
        if a["status"] != "pending" or (kinds and a["kind"] not in kinds):
            continue
        items.append({
            "approval_id": a["id"], "kind": a["kind"], "title": a["title"], "origin": a["origin"],
            "created_by": a["created_by"], "requested_by": a["requested_by"],
            "inquiry_id": (a["inquiry"] or {}).get("id"), "order_no": a["action"].get("order_no"),
            "customer_name": (a["customer"] or {}).get("name"), "channel": a["_channel"],
            "amount": a.get("refund_amount") if a["kind"] == "AP-03" else None,
            "promise_types": [p["type"] for p in a["action"].get("promises", [])],
            "warnings": a["_warnings"], "draft_blanks": a["draft_blanks"],
            "created_at": a["created_at"], "waiting_minutes": a["waiting_minutes"],
        })
    limit = args.get("limit", 10)
    return {"items": items[:limit], "total": len(items),
            "oldest_waiting_minutes": max((i["waiting_minutes"] for i in items), default=None)}


def get_approval(args: dict[str, Any]) -> dict[str, Any]:
    a = APPROVALS.get(args["approval_id"])
    if a is None:
        raise ToolError("NOT_FOUND", f"승인 카드를 찾을 수 없습니다: {args['approval_id']}")
    return _approval_public(a)


def list_delayed_shipments(args: dict[str, Any]) -> dict[str, Any]:
    """SC-06 시계(12/09 16:10) 기준 고정 값. 실제 계산은 backend services/monitor.py."""
    unshipped = ORDERS["ORD-20261204-0052"]
    stuck = ORDERS["ORD-20261207-0071"]
    items = [
        {"rule": "unshipped", "order_no": unshipped["order_no"], "customer_name": unshipped["recipient"]["name"],
         "items_summary": _items_summary(unshipped), "order_status": unshipped["status"], "paid_at": unshipped["paid_at"],
         "business_days_since_paid": 3, "tracking_no": None, "current_location": None, "last_event_at": None,
         "hours_since_last_event": None},
        {"rule": "stuck", "order_no": stuck["order_no"], "customer_name": stuck["recipient"]["name"],
         "items_summary": _items_summary(stuck), "order_status": stuck["status"], "paid_at": stuck["paid_at"],
         "business_days_since_paid": None, "tracking_no": stuck["shipment"]["tracking_no"],
         "current_location": stuck["shipment"]["current_location"], "last_event_at": stuck["shipment"]["last_event_at"],
         "hours_since_last_event": 30.7},
    ]
    return {"checked_at": ASSISTANT_NOW, "counts": {"unshipped": 1, "stuck": 1}, "items": items[: args.get("limit", 10)]}


def create_approval_assistant(args: dict[str, Any]) -> dict[str, Any]:
    """assistant 범위 create_approval(api-spec 6-1). 목은 request_detected를 모르므로 NOT_REQUESTED는 흉내 내지 않는다."""
    kind, action = args["kind"], args["action"]
    if kind != "AP-03" and not action.get("order_no"):
        raise ToolError("VALIDATION", "비서 요청 카드는 action.order_no가 필요합니다.",
                        {"fields": {"action.order_no": "필수"}})
    if action.get("order_no"):
        _order(action["order_no"])
    if kind == "AP-06":
        return {"approval_id": 7, "kind": "AP-06", "status": "pending", "title": "출고 지연 사과·출고일 안내",
                "return_no": None, "planned_steps": ["고객 답변 발송(셀러 확인 문장)"], "existing": False}
    return create_approval(args)


# 위 정의 이후에 등록
HANDLERS.update({
    "search_orders": search_orders,
    "list_pending_approvals": list_pending_approvals,
    "get_approval": get_approval,
    "list_delayed_shipments": list_delayed_shipments,
})

_ORDER_VIEW_TOOLS = ("get_order",)


def handle(name: str, args: dict[str, Any], profile: str = "inquiry") -> dict[str, Any]:
    """프로필에 맞는 목 응답. assistant는 create_approval 규칙과 주문 마스킹이 다르다."""
    if profile == "assistant":
        if name == "create_approval":
            return create_approval_assistant(args)
        if name in _ORDER_VIEW_TOOLS:
            return _mask_order_view(_order(args["order_no"]), HANDLERS[name](args))
    return HANDLERS[name](args)
