"""SD-30 정책 상수(가상기업 설정)."""
STORE_NAME = "새벽살림상점"
SHIPPING_FEE = 3000
FREE_SHIPPING_THRESHOLD = 30000
REMOTE_AREA_FEE = 3000
RETURN_FEE_ROUND_TRIP = 6000
RETURN_WINDOW_DAYS = 7
SHIPPING_CUTOFF = "16:00"
PICKUP_TIME = "17:00"
CS_HOURS = "평일 10:00~17:00 (점심 12~13시)"
CARRIER = "한빛택배"

# 답변 가드가 "정책 금액"으로 인정하는 값
POLICY_AMOUNTS = {SHIPPING_FEE, RETURN_FEE_ROUND_TRIP, FREE_SHIPPING_THRESHOLD, REMOTE_AREA_FEE}

PRE_SHIP_STATUSES = ("paid", "preparing", "packed")


def as_dict() -> dict:
    return {
        "shipping_fee": SHIPPING_FEE,
        "free_shipping_threshold": FREE_SHIPPING_THRESHOLD,
        "remote_area_fee": REMOTE_AREA_FEE,
        "return_fee_round_trip": RETURN_FEE_ROUND_TRIP,
        "return_window_days": RETURN_WINDOW_DAYS,
        "shipping_cutoff": SHIPPING_CUTOFF,
        "cs_hours": CS_HOURS,
    }
