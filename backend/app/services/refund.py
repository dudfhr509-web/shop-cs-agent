"""calc_refund_amount 규칙(mcp-도구-목록 8번). 도구와 검수→AP-03이 같은 함수를 쓴다."""
from .. import policy
from ..db import all_, one
from ..errors import validation


def calc(conn, order, items: list[dict], fee_payer: str) -> dict:
    """items: [{order_item_id, quantity}]. 반환: breakdown dict(refund_amount 포함)."""
    rows = {r["id"]: r for r in all_(conn, "SELECT * FROM order_items WHERE order_id = ?", (order["id"],))}
    items_refund = 0
    returned_qty = 0
    for it in items:
        r = rows.get(it["order_item_id"])
        if r is None:
            raise validation("주문에 없는 상품 줄입니다.", {"items": f"order_item_id {it['order_item_id']}"})
        if it["quantity"] > r["quantity"]:
            raise validation("반품 수량이 주문 수량보다 많습니다.", {"items": f"order_item_id {it['order_item_id']}"})
        items_refund += r["unit_price"] * it["quantity"]
        returned_qty += it["quantity"]
    total_qty = sum(r["quantity"] for r in rows.values())
    full = returned_qty >= total_qty

    return_fee = -policy.RETURN_FEE_ROUND_TRIP if fee_payer == "customer" else 0
    remaining = order["items_total"] - items_refund
    initial_fee = 0
    notes = []
    if fee_payer == "customer" and not full and order["shipping_fee"] == 0 and remaining < policy.FREE_SHIPPING_THRESHOLD:
        initial_fee = -policy.SHIPPING_FEE
        notes.append(
            f"남은 주문 금액 {remaining:,}원 < {policy.FREE_SHIPPING_THRESHOLD:,}원 → 처음 무료였던 배송비 {policy.SHIPPING_FEE:,}원 차감"
        )
    shipping_refund = 0
    if full and fee_payer == "seller":
        shipping_refund = order["shipping_fee"] + order["remote_area_fee"]

    lines = [{"label": "반품 상품", "amount": items_refund}]
    if return_fee:
        lines.append({"label": "반품 배송비(고객 부담)", "amount": return_fee})
    if initial_fee:
        lines.append({"label": "초기 배송비(무료배송 조건 깨짐)", "amount": initial_fee})
    if shipping_refund:
        lines.append({"label": "배송비 환불(판매자 부담 전체 반품)", "amount": shipping_refund})

    amount = max(0, items_refund + return_fee + initial_fee + shipping_refund)
    if amount > order["total_amount"]:
        notes.append(f"결제액 {order['total_amount']:,}원을 넘어 결제액으로 맞춤")
        amount = order["total_amount"]
    return {
        "items_refund": items_refund, "return_shipping_fee": return_fee, "initial_shipping_fee": initial_fee,
        "shipping_refund": shipping_refund, "refund_amount": amount, "lines": lines, "notes": notes,
    }


def default_fee_payer(reason: str | None) -> str | None:
    if reason == "change_of_mind":
        return "customer"
    if reason in ("defective", "damaged", "wrong_item"):
        return "seller"
    return None


def calc_for_return(conn, ret) -> dict:
    """반품 1건 기준 계산. 출력은 도구 출력 모양."""
    order = one(conn, "SELECT * FROM orders WHERE id = ?", (ret["order_id"],))
    items = [{"order_item_id": r["order_item_id"], "quantity": r["quantity"]}
             for r in all_(conn, "SELECT order_item_id, quantity FROM return_items WHERE return_id = ?", (ret["id"],))]
    fee_payer = ret["fee_payer"] or default_fee_payer(ret["reason"]) or "customer"
    b = calc(conn, order, items, fee_payer)
    return {"order_no": order["order_no"], "return_no": ret["return_no"], "fee_payer": fee_payer,
            "breakdown": b, "refund_amount": b["refund_amount"], "is_final": False}
