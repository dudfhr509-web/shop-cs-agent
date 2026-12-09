"""MCP_MOCK=1 고정 응답 (backend 없이 동작).

데이터는 docs/00-기획/시나리오.md 8장 SD-01~29, db-스키마.md 5-1 기준.
출력 모양은 mcp-도구-목록.md 2장 예시와 같다. 상태는 저장하지 않는다(같은 입력 → 같은 출력).
정수 ID(order_item_id, option_id 등)는 문서 예시 값(상품 15, 옵션 41/42, FAQ 16, 주문 상품 221)에 맞추고
나머지는 목용으로 정한 값이라 실제 seed와 다를 수 있다.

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

# ---------------------------------------------------------------- 상품 (SD-10~15)
PRODUCTS: dict[int, dict[str, Any]] = {
    10: {
        "product_id": 10, "name": "원목 손잡이 세라믹 식기 4인 세트", "category": "tableware", "price": 42000,
        "spec": {"size": "4인 16피스", "capacity_ml": None, "material": "세라믹, 손잡이 원목", "dishwasher_safe": False,
                 "microwave_safe": False, "oven_safe": False, "origin": "국내", "care_notes": "원목 손잡이는 물에 오래 담그지 않기"},
        "description": "원목 손잡이가 달린 세라믹 식기 4인 세트.",
        "options": [{"option_id": 30, "name": "기본", "extra_price": 0, "stock": 23, "restock_note": None}],
    },
    11: {
        "product_id": 11, "name": "아카시아 원목 도마 L", "category": "kitchen", "price": 32000,
        "spec": {"size": "L 40x25cm", "capacity_ml": None, "material": "아카시아 원목", "dishwasher_safe": False,
                 "microwave_safe": False, "oven_safe": False, "origin": "베트남", "care_notes": "사용 후 세워서 건조, 오일 관리"},
        "description": "통원목 아카시아 도마.",
        "options": [{"option_id": 31, "name": "기본", "extra_price": 0, "stock": 17, "restock_note": None}],
    },
    12: {
        "product_id": 12, "name": "모던 사각 밀폐용기 5종 세트", "category": "storage", "price": 19000,
        "spec": {"size": "5종(S~XL)", "capacity_ml": None, "material": "본체 PP, 뚜껑 PP+실리콘 패킹", "dishwasher_safe": True,
                 "microwave_safe": True, "oven_safe": False, "origin": "국내", "care_notes": "뚜껑 실리콘 패킹은 식세기 상단 칸만"},
        "description": "사각 밀폐용기 5종 세트.",
        "options": [{"option_id": 32, "name": "기본", "extra_price": 0, "stock": 30, "restock_note": None}],
    },
    13: {
        "product_id": 13, "name": "스테인리스 수저통", "category": "kitchen", "price": 12000,
        "spec": {"size": "지름 10cm, 높이 15cm", "capacity_ml": None, "material": "스테인리스 304", "dishwasher_safe": True,
                 "microwave_safe": False, "oven_safe": False, "origin": "국내", "care_notes": None},
        "description": "물 빠짐 구멍이 있는 스테인리스 수저통.",
        "options": [{"option_id": 33, "name": "기본", "extra_price": 0, "stock": 40, "restock_note": None}],
    },
    14: {
        "product_id": 14, "name": "무광 세라믹 머그(아이보리)", "category": "tableware", "price": 11000,
        "spec": {"size": "350ml", "capacity_ml": 350, "material": "세라믹(무광 유약)", "dishwasher_safe": True,
                 "microwave_safe": True, "oven_safe": False, "origin": "국내", "care_notes": None},
        "description": "무광 아이보리 세라믹 머그.",
        "options": [{"option_id": 34, "name": "아이보리", "extra_price": 0, "stock": 26, "restock_note": None}],
    },
    15: {
        "product_id": 15, "name": "모던 사각 밀폐용기 단품", "category": "storage", "price": 9000,
        "spec": {"size": "L 1.2L", "capacity_ml": 1200, "material": "본체 PP, 뚜껑 PP+실리콘 패킹", "dishwasher_safe": True,
                 "microwave_safe": True, "oven_safe": False, "origin": "국내", "care_notes": "뚜껑 실리콘 패킹은 식세기 상단 칸만"},
        "description": "모던 사각 밀폐용기 단품(L 1.2L).",
        "options": [
            {"option_id": 41, "name": "화이트 L", "extra_price": 0, "stock": 0, "restock_note": "12월 말 입고 예정(미확정)"},
            {"option_id": 42, "name": "그레이 L", "extra_price": 0, "stock": 14, "restock_note": None},
        ],
    },
}

# ---------------------------------------------------------------- FAQ (SD-16 + 공통)
FAQS: list[dict[str, Any]] = [
    {"faq_id": 16, "product_id": 15, "question": "뚜껑도 식기세척기 되나요?",
     "answer": "본체는 가능, 뚜껑은 상단 칸만 가능합니다.", "keywords": "식세기 식기세척기 뚜껑 패킹 밀폐용기"},
    {"faq_id": 17, "product_id": 15, "question": "전자레인지에 돌려도 되나요?",
     "answer": "본체는 전자레인지 사용 가능합니다. 뚜껑은 열고 사용해 주세요.", "keywords": "전자레인지 밀폐용기"},
    {"faq_id": 1, "product_id": None, "question": "배송비는 얼마인가요?",
     "answer": "3,000원이며 3만원 이상 구매 시 무료입니다.", "keywords": "배송비 무료배송"},
    {"faq_id": 2, "product_id": None, "question": "반품은 어떻게 하나요?",
     "answer": "수령 후 7일 이내 문의로 접수해 주세요. 단순 변심은 반품 배송비 6,000원이 부과됩니다.", "keywords": "반품 교환 환불"},
]

# ---------------------------------------------------------------- 주문·배송 (SD-20~28)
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
        "items": [_item(201, 10, 30, 1)], "shipping_fee": 0, "remote_area_fee": 0,
        "recipient": {"name": "김도윤", "phone": "010-0000-**01", "zip": "04001", "address1": "서울 마포구 가상로 21", "address2": "302호"},
        "is_remote_area": False, "relabel_required": False,
        "paid_at": "2026-12-10T17:20:00+09:00", "packed_at": "2026-12-11T15:00:00+09:00",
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
        "items": [_item(211, 11, 31, 1)], "shipping_fee": 0, "remote_area_fee": 0,
        "recipient": {"name": "이수아", "phone": "010-0000-**02", "zip": "06001", "address1": "서울 강남구 가상로 5", "address2": "101동 201호"},
        "is_remote_area": False, "relabel_required": False,
        "paid_at": "2026-12-03T20:15:00+09:00", "packed_at": "2026-12-04T14:00:00+09:00",
        "shipped_at": "2026-12-04T17:00:00+09:00", "delivered_at": "2026-12-07T14:10:00+09:00", "cancelled_at": None,
        "shipment": {"carrier": "한빛택배", "tracking_no": "HB-6120-4471-0031", "status": "delivered",
                     "current_location": "서울강남 대리점", "last_event_at": "2026-12-07T14:10:00+09:00",
                     "estimated_delivery_date": "2026-12-07", "address_change_status": "none",
                     "events": [_ev("2026-12-04T17:00:00+09:00", "경기광주 터미널", "집하"),
                                _ev("2026-12-07T14:10:00+09:00", "서울강남 대리점", "배송완료")]},
    },
    # SD-22 / SD-27, SC-03
    "ORD-20261201-0012": {
        "_now": "2026-12-09T11:30:00+09:00", "_customer": "C-103",
        "order_no": "ORD-20261201-0012", "status": "delivered",
        "items": [_item(221, 12, 32, 1), _item(222, 13, 33, 1)], "shipping_fee": 0, "remote_area_fee": 0,
        "recipient": {"name": "박준호", "phone": "010-0000-**03", "zip": "13001", "address1": "경기 성남시 가상로 33", "address2": "5층"},
        "is_remote_area": False, "relabel_required": False,
        "paid_at": "2026-11-30T21:40:00+09:00", "packed_at": "2026-12-01T14:00:00+09:00",
        "shipped_at": "2026-12-01T17:00:00+09:00", "delivered_at": "2026-12-03T12:30:00+09:00", "cancelled_at": None,
        "shipment": {"carrier": "한빛택배", "tracking_no": "HB-6120-4471-0012", "status": "delivered",
                     "current_location": "성남분당 대리점", "last_event_at": "2026-12-03T12:30:00+09:00",
                     "estimated_delivery_date": "2026-12-03", "address_change_status": "none",
                     "events": [_ev("2026-12-01T17:00:00+09:00", "경기광주 터미널", "집하"),
                                _ev("2026-12-03T12:30:00+09:00", "성남분당 대리점", "배송완료")]},
    },
    # SD-23 / SD-28, SC-04
    "ORD-20261209-0044": {
        "_now": "2026-12-09T15:40:00+09:00", "_customer": "C-104",
        "order_no": "ORD-20261209-0044", "status": "packed",
        "items": [_item(231, 14, 34, 2)], "shipping_fee": SHIPPING_FEE, "remote_area_fee": 0,
        "recipient": {"name": "최하린", "phone": "010-0000-**04", "zip": "04501", "address1": "서울 중구 가상대로 100", "address2": "가상빌딩 5층(회사)"},
        "is_remote_area": False, "relabel_required": False,
        "paid_at": "2026-12-09T09:12:00+09:00", "packed_at": "2026-12-09T14:30:00+09:00",
        "shipped_at": None, "delivered_at": None, "cancelled_at": None,
        "shipment": {"carrier": "한빛택배", "tracking_no": "HB-6120-4471-0144", "status": "ready",
                     "current_location": None, "last_event_at": None,
                     "estimated_delivery_date": None, "address_change_status": "none", "events": []},
    },
    # SD-24, SC-05
    "ORD-20261120-0058": {
        "_now": "2026-12-07T13:40:00+09:00", "_customer": "C-105",
        "order_no": "ORD-20261120-0058", "status": "delivered",
        "items": [_item(241, 15, 42, 2)], "shipping_fee": SHIPPING_FEE, "remote_area_fee": 0,
        "recipient": {"name": "정민서", "phone": "010-0000-**05", "zip": "34001", "address1": "대전 유성구 가상로 7", "address2": "1203호"},
        "is_remote_area": False, "relabel_required": False,
        "paid_at": "2026-11-20T10:05:00+09:00", "packed_at": "2026-11-20T14:00:00+09:00",
        "shipped_at": "2026-11-20T17:00:00+09:00", "delivered_at": "2026-11-22T11:20:00+09:00", "cancelled_at": None,
        "shipment": {"carrier": "한빛택배", "tracking_no": "HB-6120-4471-0058", "status": "delivered",
                     "current_location": "대전유성 대리점", "last_event_at": "2026-11-22T11:20:00+09:00",
                     "estimated_delivery_date": "2026-11-22", "address_change_status": "none",
                     "events": [_ev("2026-11-20T17:00:00+09:00", "경기광주 터미널", "집하"),
                                _ev("2026-11-22T11:20:00+09:00", "대전유성 대리점", "배송완료")]},
    },
}
for _o in ORDERS.values():
    _o["items_total"] = sum(i["line_total"] for i in _o["items"])
    _o["total_amount"] = _o["items_total"] + _o["shipping_fee"] + _o["remote_area_fee"]

# ---------------------------------------------------------------- 반품 (SD-29)
RETURNS: dict[str, dict[str, Any]] = {
    "RT-1204-0005": {
        "return_no": "RT-1204-0005", "order_no": "ORD-20261201-0012", "kind": "return", "reason": "change_of_mind",
        "status": "picked_up", "fee_payer": "customer", "return_shipping_fee": RETURN_SHIPPING_FEE,
        "items": [{"order_item_id": 221, "product_name": "모던 사각 밀폐용기 5종 세트", "option_name": "기본",
                   "unit_price": 19000, "quantity": 1}],
        "exchange_option": None, "pickup_date": "2026-12-07", "picked_up_at": "2026-12-08T11:00:00+09:00",
        "inspection_result": None, "refund_amount": None, "created_at": "2026-12-04T11:00:00+09:00",
    },
}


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

