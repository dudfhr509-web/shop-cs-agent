"""답변·문자 템플릿(api-spec 8-2, 8-3). 1차는 5개."""
from . import clock
from .policy import STORE_NAME, CARRIER


def won(n: int) -> str:
    return f"{int(n):,}원"


def fee_text(fee_payer: str | None) -> str:
    if fee_payer == "seller":
        return "판매자 부담"
    return "6,000원(고객 부담, 환불 금액에서 차감)"


TEMPLATES = {
    "TPL_RETURN_CONFIRMED": (
        "{customer_name} 고객님, 주문 {order_no} 반품 접수가 완료되었습니다. "
        "반품 배송비는 {fee_text}입니다. 회수 예정일은 {pickup_date}이며, {carrier} 기사님이 방문하면 "
        "받으신 상품을 받았을 때의 포장 상태로 전달해 주세요. 감사합니다."
    ),
    "TPL_REFUND_DONE": (
        "{customer_name} 고객님, 주문 {order_no} 반품 상품 검수를 마치고 {refund_amount} 환불을 완료했습니다. "
        "카드사 반영까지 영업일 기준 3~5일 걸릴 수 있습니다. 감사합니다."
    ),
    "TPL_ADDRESS_CHANGED": (
        "{customer_name} 고객님, 주문 {order_no} 배송지가 {address_text}로 변경되었고, "
        "포장된 상품의 송장도 새 주소로 교체를 마쳤습니다. 감사합니다."
    ),
    "TPL_HANDOFF_ACK": "문의 남겨 주셔서 감사합니다. 확인 후 답변드릴게요. {contact_text}",
    "TPL_CLOSING_ACK": "도움이 되었다니 다행입니다. 더 필요한 점이 있으면 편하게 남겨 주세요.",
    "SMS_PICKUP_SCHEDULED": (
        "[" + STORE_NAME + "] 주문 {order_no}의 반품 회수가 {pickup_date} 예정입니다({carrier}). "
        "상품을 포장해 두시면 기사님이 방문합니다."
    ),
    "SMS_REFUND_DONE": (
        "[" + STORE_NAME + "] 주문 {order_no} 환불 {refund_amount}이 완료되었습니다. "
        "카드사 반영까지 영업일 기준 3~5일 걸릴 수 있습니다."
    ),
}


def render(template_id: str, **v) -> str:
    v = dict(v)
    v.setdefault("carrier", CARRIER)
    if "refund_amount" in v and isinstance(v["refund_amount"], int):
        v["refund_amount"] = won(v["refund_amount"])
    if "pickup_date" in v and v["pickup_date"] and len(str(v["pickup_date"])) == 10:
        v["pickup_date"] = clock.ko_date(v["pickup_date"])
    return TEMPLATES[template_id].format(**v)
