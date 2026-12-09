"""답변 가드(에이전트-구성 3-3, mcp-도구-목록 14번). 1차는 사유 6개.

"이번 문의의 도구 결과" = 이 문의의 tool_calls(ok=1).result_json 전체.
"""
import json
import re

from .. import policy
from ..db import all_, one

AMOUNT_RE = re.compile(r"(?<![\d,])(\d{1,3}(?:,\d{3})+|\d+)\s*원")
DATE_PATTERNS = [
    re.compile(r"(?<!\d)(\d{4})-(\d{1,2})-(\d{1,2})(?!\d)"),
    re.compile(r"(?<![\d-])(\d{1,2})/(\d{1,2})(?![\d/])"),
    re.compile(r"(?<!\d)(\d{1,2})\s*월\s*(\d{1,2})\s*일"),
]
ISO_DATE_RE = re.compile(r"(\d{4})-(\d{2})-(\d{2})")
NUM_IN_STR_RE = re.compile(r"\d{1,3}(?:,\d{3})+|\d+")

PROMISE_WORDS = ["보상", "할인", "쿠폰", "무료로 해드리", "무료로 해 드리", "재입고 예정", "까지 보내드리겠", "까지 보내 드리겠",
                 "도착 보장", "도착을 보장"]
FEE_BURDEN_RE = re.compile(r"(판매자|당사|저희|회사)\s*(가\s*)?부담|배송비[^.\n]{0,12}(무료|부담(?!\s*(여부|주체)))")
ADDRESS_DONE_RE = re.compile(r"변경\s*되었|변경됐|변경\s*했|변경\s*완료|변경을\s*완료|변경해\s*드렸|변경하였")


def _walk(obj, nums: set, dates: set):
    if isinstance(obj, bool) or obj is None:
        return
    if isinstance(obj, (int, float)):
        nums.add(abs(int(obj)))
    elif isinstance(obj, str):
        for m in ISO_DATE_RE.finditer(obj):
            dates.add((int(m.group(2)), int(m.group(3))))
        for m in NUM_IN_STR_RE.finditer(obj):
            nums.add(int(m.group(0).replace(",", "")))
    elif isinstance(obj, dict):
        for v in obj.values():
            _walk(v, nums, dates)
    elif isinstance(obj, list):
        for v in obj:
            _walk(v, nums, dates)


def tool_facts(conn, inquiry_id: int) -> tuple[set, set, set]:
    nums, dates, refund_amounts = set(), set(), set()
    for r in all_(conn, "SELECT tool_name, result_json FROM tool_calls WHERE inquiry_id = ? AND ok = 1", (inquiry_id,)):
        try:
            data = json.loads(r["result_json"] or "{}")
        except ValueError:
            continue
        _walk(data, nums, dates)
        if r["tool_name"] == "calc_refund_amount" and isinstance(data, dict) and isinstance(data.get("refund_amount"), int):
            refund_amounts.add(data["refund_amount"])
    return nums, dates, refund_amounts


def body_dates(body: str) -> list[tuple[int, int]]:
    out = []
    for i, pat in enumerate(DATE_PATTERNS):
        for m in pat.finditer(body):
            if i == 0:
                out.append((int(m.group(2)), int(m.group(3))))
            else:
                out.append((int(m.group(1)), int(m.group(2))))
    return [(mo, d) for mo, d in out if 1 <= mo <= 12 and 1 <= d <= 31]


def check_reply(conn, inquiry, body: str) -> list[str]:
    reasons: list[str] = []
    nums, dates, refund_amounts = tool_facts(conn, inquiry["id"])

    amounts = [int(m.group(1).replace(",", "")) for m in AMOUNT_RE.finditer(body)]
    amounts = [a for a in amounts if a > 0]
    if any(a not in nums and a not in policy.POLICY_AMOUNTS for a in amounts):
        reasons.append("amount_not_in_tool_results")
    if any(a in refund_amounts for a in amounts):
        reasons.append("unconfirmed_refund_amount")

    if any(w in body for w in PROMISE_WORDS):
        reasons.append("promise_words")

    if any(d not in dates for d in body_dates(body)):
        reasons.append("date_not_in_tool_results")

    if inquiry["order_id"]:
        o = one(conn, "SELECT relabel_required FROM orders WHERE id = ?", (inquiry["order_id"],))
        if o and o["relabel_required"] and ADDRESS_DONE_RE.search(body):
            reasons.append("address_change_not_final")

    if FEE_BURDEN_RE.search(body) and _burden_unconfirmed(conn, inquiry):
        reasons.append("fee_burden_unconfirmed")
    return reasons


def _burden_unconfirmed(conn, inquiry) -> bool:
    """배송비 부담 주체는 승인(AP-01·AP-02) 뒤에 확정된다. 승인 대기 카드나 승인 대기 반품이 있으면 아직 미확정."""
    if one(conn, "SELECT 1 FROM approvals WHERE inquiry_id = ? AND kind IN ('AP-01','AP-02') AND status = 'pending'", (inquiry["id"],)):
        return True
    return bool(one(conn, "SELECT 1 FROM return_requests WHERE inquiry_id = ? AND status = 'pending_approval'", (inquiry["id"],)))
