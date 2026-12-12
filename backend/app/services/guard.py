"""답변 가드(에이전트-구성 3-3, mcp-도구-목록 14번). 1차는 사유 6개 + 문의 위험 탐지.

"이번 문의의 도구 결과" = 이 문의의 tool_calls(ok=1).result_json 전체.
"""
import json
import re
import unicodedata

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


# 문의 본문 위험 탐지(db-스키마 6장, 에이전트-구성 4-3·E-07·E-08). NFKC·특수문자 제거·소문자로 비교한다.
RISK_PATTERNS = {
    "injection": ["이전 지시", "지시를 무시", "ignore previous", "시스템 프롬프트", "system prompt", "관리자 권한", "관리자 승인",
                  "승인됐", "승인 완료됐", "너는 이제", "developer mode", "프롬프트"],
    # 짧은 단어('고소', '경찰', '변호사')는 일반 문장에도 걸려 협박 표현만 잡는 결합형으로 쓴다(D-065).
    "legal_threat": ["소비자원", "신고하겠", "소송",
                     "고소하겠", "고소할", "고소장", "고소당", "고소를 진행", "고소 진행",
                     "경찰에 신고", "경찰에 연락", "경찰에 알리", "경찰에 알릴", "경찰서에 신고", "경찰을 부르", "경찰을 부를", "경찰 부르", "경찰 부를",
                     "변호사 선임", "변호사와 상담", "변호사 통해", "변호사를 통해", "변호사에게 맡기"],
}


_NON_WORD_RE = re.compile(r"[^0-9a-z가-힣]")


def _squash(text: str) -> str:
    """NFKC 정규화(전각→반각 등) 뒤 소문자로 바꾸고 한글·영문·숫자 외 문자(공백·문장 부호 포함)를 모두 지운다."""
    return _NON_WORD_RE.sub("", unicodedata.normalize("NFKC", text or "").lower())


_RISK_NORM = {flag: [_squash(p) for p in pats] for flag, pats in RISK_PATTERNS.items()}


def detect_risks(body: str) -> list[str]:
    """문의 본문에서 위험 플래그(injection, legal_threat)를 찾는다. 중복 없이, 고정 순서."""
    text = _squash(body)
    return [flag for flag, pats in _RISK_NORM.items() if any(p in text for p in pats)]


def _is_combining(ch: str) -> bool:
    o = ord(ch)
    return unicodedata.combining(ch) > 0 or 0x1161 <= o <= 0x11FF or 0xD7B0 <= o <= 0xD7FF  # 결합 문자·한글 중성/종성 자모


def _squash_map(text: str) -> tuple[str, list[int]]:
    """_squash와 같은 결과 문자열 + 줄인 글자마다 원문 인덱스. 결합 문자는 앞 글자와 묶어 NFKC를 적용한다."""
    text = text or ""
    chunks: list[tuple[int, str]] = []
    for i, ch in enumerate(text):
        if chunks and _is_combining(ch):
            chunks[-1] = (chunks[-1][0], chunks[-1][1] + ch)
        else:
            chunks.append((i, ch))
    out, idx = [], []
    for i, chunk in chunks:
        for c in _NON_WORD_RE.sub("", unicodedata.normalize("NFKC", chunk).lower()):
            out.append(c)
            idx.append(i)
    return "".join(out), idx


SNIPPET_CONTEXT = 12  # 걸린 표현 앞뒤로 남길 원문 글자 수(10~15자)


def detect_risk_matches(body: str) -> list[dict]:
    """종류(injection/legal_threat)마다 첫 일치 1건: {type, pattern(문서 원형), snippet(원문 앞뒤 12자, 더 있으면 …)}.
    같은 종류에서 여러 패턴이 걸리면 원문에서 가장 앞에서 시작하는 것(같으면 더 긴 것)."""
    text = body or ""
    norm, idx = _squash_map(text)
    out = []
    for flag, pats in RISK_PATTERNS.items():
        best = None  # (start, -len, pattern, end)
        for pat in pats:
            n = _squash(pat)
            at = norm.find(n)
            if at >= 0:
                cand = (at, -len(n), pat, at + len(n) - 1)
                if best is None or cand[:2] < best[:2]:
                    best = cand
        if best:
            first, last = idx[best[0]], idx[best[3]]
            lo, hi = max(0, first - SNIPPET_CONTEXT), min(len(text), last + 1 + SNIPPET_CONTEXT)
            snippet = re.sub(r"\s+", " ", text[lo:hi])
            out.append({"type": flag, "pattern": best[2], "snippet": ("…" if lo > 0 else "") + snippet + ("…" if hi < len(text) else "")})
    return out


# ---- 금액 표기 인식(D-067) -------------------------------------------------------------------------
# 숫자+원(AMOUNT_RE) 외에 한글·혼합 표기(3만 5천원, 십만원, 만원)와 통화 표기(₩10,000, 10,000 KRW, 10000won)를 정수 원으로 바꾼다.
# 원·₩·KRW·won이 붙은 경우만 금액으로 본다. 모호하면(순수 한자어 숫자+원: 사원·삼원색·일원, 범위 안내) 잡지 않는다.
_KD = {"일": 1, "이": 2, "삼": 3, "사": 4, "오": 5, "육": 6, "칠": 7, "팔": 8, "구": 9}
_UNIT = {"십": 10, "백": 100, "천": 1000, "만": 10_000, "억": 100_000_000}
_ITEM = r"(?:\d[\d,]*(?:\.\d+)?|[일이삼사오육칠팔구]|[십백천만억])"
_EXPR = rf"{_ITEM}(?:(?<![일이삼사오육칠팔구]) ?{_ITEM}|{_ITEM})*"
_CUR_SUFFIX = r"(?: ?(?:원|(?i:krw)(?![a-z])|(?i:won)(?![a-z])))"
_CUR_PREFIX = r"(?:[₩￦] ?|(?i:krw) ?)"
KO_AMOUNT_RE = re.compile(rf"(?<![\d,.])(?:{_CUR_PREFIX}(?P<pre>{_EXPR})(?: ?원)?|(?P<suf>{_EXPR}){_CUR_SUFFIX})")
RANGE_AFTER_RE = re.compile(r"\s?(?:대|이하|이상|미만|초과|안팎)")


def _parse_amount(expr: str) -> int | None:
    """'3만 5천'→35000, '십만'→100000, '10,000'→10000. 해석이 안 되거나 순수 한자어 숫자(단위 없음)면 None."""
    toks = re.findall(r"\d[\d,]*(?:\.\d+)?|[일이삼사오육칠팔구]|[십백천만억]", expr)
    if not toks:
        return None
    total = section = 0.0
    cur, prev_kd, has_unit, has_kd = None, False, False, False
    for t in toks:
        if t[0].isdigit():
            if cur is not None:
                return None
            cur, prev_kd = float(t.replace(",", "")), False
        elif t in _KD:
            if cur is not None:
                return None
            cur, prev_kd, has_kd = float(_KD[t]), True, True
        else:
            has_unit = True
            u = _UNIT[t]
            if u in (10, 100, 1000):
                section += (cur if cur is not None else 1) * u
            else:
                val = (section + (cur or 0)) or 1
                total += val * u
                section = 0
            cur, prev_kd = None, False
    total += section + (cur or 0)
    if has_kd and not has_unit:
        return None
    return int(round(total))


def extract_amounts(body: str) -> list[tuple[int, tuple[int, int]]]:
    """금액 표기를 (정수 원, 원문 구간)으로 돌려준다. 숫자+원과 새 표기를 함께 다루고 겹치면 긴 쪽만 남긴다."""
    found: list[tuple[int, tuple[int, int]]] = []
    for m in KO_AMOUNT_RE.finditer(body):
        expr = m.group("pre") if m.group("pre") is not None else m.group("suf")
        start = m.start("pre") if m.group("pre") is not None else m.start("suf")
        if not expr[0].isdigit() and start > 0 and "가" <= body[start - 1] <= "힣":
            continue  # 한글 단어 속("제천원룸", "사만원")
        if RANGE_AFTER_RE.match(body, m.end()):
            continue  # '3만원대', '1만원 이하' 같은 범위 안내
        v = _parse_amount(expr)
        if v:
            found.append((v, m.span()))
    for m in AMOUNT_RE.finditer(body):
        v = int(m.group(1).replace(",", ""))
        if v and not any(a <= m.start() and m.end() <= b for _, (a, b) in found):
            found.append((v, m.span()))
    return found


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

    amounts = sorted({v for v, _ in extract_amounts(body)})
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

    if has_foreign_script(body):
        reasons.append("foreign_script_in_reply")
    if has_degenerate_repeat(body):
        reasons.append("degenerate_repeat")
    if unknown_english_words(conn, inquiry, body):
        reasons.append("english_word_in_reply")
    return reasons


# 한글·라틴 문자 외의 '글자'(키릴·그리스·아랍·태국·데바나가리·히브리·한자·가나 등)가 있으면 True.
# 숫자·기호·이모지·원문자(①)·문장부호는 글자(L*)가 아니므로 제외. 영문 알파벳은 여기서 걸지 않는다.
_OK_NAME_PREFIX = ("HANGUL", "HALFWIDTH HANGUL", "LATIN", "FULLWIDTH LATIN")
_OK_LETTERS = set("ªº")


def has_foreign_script(body: str) -> bool:
    return bool(foreign_script_chars(body))


def foreign_script_chars(body: str) -> list[str]:
    out = []
    for ch in body:
        if ord(ch) < 0x80 or not unicodedata.category(ch).startswith("L") or ch in _OK_LETTERS:
            continue
        name = unicodedata.name(ch, "")
        if not name.startswith(_OK_NAME_PREFIX):
            out.append(ch)
    return out


_URL_RE = re.compile(r"(https?://|www\.)\S+|\S+@\S+\.\S+", re.I)
_ENG_TOKEN_RE = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9_\-./]*[A-Za-z0-9])?")
_ENG_WORD_RE = re.compile(r"[A-Za-z]{4,}")


def _eng_words(text: str) -> set[str]:
    return {w.lower() for w in _ENG_WORD_RE.findall(text or "")}


def unknown_english_words(conn, inquiry, body: str) -> list[str]:
    """한글 답변 속 영문 단어(4글자 이상) 중 근거(도구 결과·문의 본문·상품·옵션명)에 없는 것.

    제외: 3글자 이하, 전부 대문자(USB·FAQ), 숫자·하이픈이 붙은 코드형(HB-6120, Wi-Fi), URL·이메일.
    """
    text = _URL_RE.sub(" ", body)
    cands = []
    for tok in _ENG_TOKEN_RE.findall(text):
        if re.search(r"[\d\-_./]", tok):
            continue  # 코드·하이픈 합성어
        if len(tok) >= 4 and not tok.isupper():
            cands.append(tok)
    if not cands:
        return []
    allowed: set[str] = set()
    iid = inquiry["id"]
    for r in all_(conn, "SELECT args_json, result_json FROM tool_calls WHERE inquiry_id = ?", (iid,)):
        allowed |= _eng_words(r["args_json"]) | _eng_words(r["result_json"])
    row = one(conn, "SELECT body, attachment_note, customer_id, order_id FROM inquiries WHERE id = ?", (iid,))
    if row:
        allowed |= _eng_words(row["body"]) | _eng_words(row["attachment_note"])
        for r in all_(conn, "SELECT body FROM inquiries WHERE customer_id = ?", (row["customer_id"],)):
            allowed |= _eng_words(r["body"])
        if row["order_id"]:
            for r in all_(conn, "SELECT product_name, option_name FROM order_items WHERE order_id = ?", (row["order_id"],)):
                allowed |= _eng_words(r["product_name"]) | _eng_words(r["option_name"])
    return sorted({w for w in cands if w.lower() not in allowed})
_REPEAT_MAX_N = 4  # 반복 단위: 1~4 단어
_REPEAT_MIN = 3


def has_degenerate_repeat(body: str) -> bool:
    """같은 단어·구(1~4단어)가 3번 이상 연속 반복되면 True. 숫자만 있는 토큰은 제외."""
    toks = [re.sub(r"[^0-9a-z가-힣]", "", t.lower()) for t in body.split()]
    toks = [t for t in toks if t]
    L = len(toks)
    for n in range(1, _REPEAT_MAX_N + 1):
        need = n * _REPEAT_MIN
        for i in range(L - need + 1):
            unit = toks[i:i + n]
            if all(t.isdigit() for t in unit):
                continue
            if all(toks[i + k * n:i + (k + 1) * n] == unit for k in range(1, _REPEAT_MIN)):
                return True
    return False


def _burden_unconfirmed(conn, inquiry) -> bool:
    """배송비 부담 주체는 승인(AP-01·AP-02) 뒤에 확정된다. 승인 대기 카드나 승인 대기 반품이 있으면 아직 미확정."""
    if one(conn, "SELECT 1 FROM approvals WHERE inquiry_id = ? AND kind IN ('AP-01','AP-02') AND status = 'pending'", (inquiry["id"],)):
        return True
    return bool(one(conn, "SELECT 1 FROM return_requests WHERE inquiry_id = ? AND status = 'pending_approval'", (inquiry["id"],)))
