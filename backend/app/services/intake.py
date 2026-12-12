"""문의 접수 단계 규칙(D-071): 마무리 인사는 LLM 없이 고정 문구, 같은 말 반복은 에이전트를 다시 돌리지 않는다.

둘 다 애매하면 기존 경로(에이전트 처리)로 기운다. 위험 탐지(guard)가 먼저다.
"""
import os
import re
import unicodedata
from datetime import timedelta
from difflib import SequenceMatcher

from .. import clock
from ..db import all_, one
from . import guard

_KEEP_RE = re.compile(r"[^0-9a-z가-힣ㄱ-ㅎㅏ-ㅣ\u1100-\u11ff]")
_TRAIL_RE = re.compile(r"[ㅎㅋㅠㅜ\u1112\u110f\u1172\u116e]+$")

def normalize(text: str) -> str:
    return _KEEP_RE.sub("", unicodedata.normalize("NFKC", text or "").lower())


# 마무리 인사 화이트리스트(정규화 후 이어 붙인 전체가 이 말들로만 이뤄질 때). 앞에 붙는 강조어는 선택.
CLOSING_PHRASES = [
    "감사합니다", "감사해요", "감사드립니다", "감사드려요", "고맙습니다", "고마워요", "고맙네요", "넵", "넹", "네", "예", "알겠습니다",
    "알겠어요", "알겠습니당", "확인했습니다", "확인했어요", "확인하겠습니다", "ㅇㅋ", "오케이", "ok", "okay", "수고하세요", "수고하셨습니다",
    "수고하세용", "좋은하루되세요", "좋은하루보내세요", "좋은하루되셔요", "안녕히계세요", "안녕히계셔요", "많이", "해결됐어요", "해결되었습니다",
]
EMPHASIS = ["정말", "너무", "매우", "진짜", "대단히", "항상", "늘", "정말로", "넘"]
_CLOSING_RE = re.compile(
    r"(?:(?:" + "|".join(normalize(e) for e in EMPHASIS) + r")?(?:"
    + "|".join(sorted((normalize(p) for p in CLOSING_PHRASES), key=len, reverse=True)) + r")){1,3}")
MAX_CLOSING_LEN = 20


def is_closing_greeting(body: str, has_attachment: bool = False) -> bool:
    """짧은 마무리 인사 전체인가. 위험 표현·질문·숫자·첨부가 있거나 애매하면 False."""
    if has_attachment or not body or len(body) > 60:
        return False
    if guard.detect_risks(body):
        return False
    if re.search(r"[?？]|\d", unicodedata.normalize("NFKC", body)):
        return False
    full = normalize(body)
    for n in (full, _TRAIL_RE.sub("", full)):  # 끝의 ㅎㅎ·ㅠㅠ 같은 이모티콘은 떼고도 본다('ㅇㅋ'는 그대로)
        if n and len(n) <= MAX_CLOSING_LEN and _CLOSING_RE.fullmatch(n):
            return True
    return False


def has_prior_reply(conn, customer_id: int) -> bool:
    """이 고객에게 이미 나간 답변이 있어야 '대화를 마무리하는 인사'로 본다."""
    return bool(one(conn, "SELECT 1 FROM messages WHERE customer_id = ? AND kind = 'reply' AND status = 'sent' LIMIT 1", (customer_id,)))


def human_pending(conn, customer_id: int) -> bool:
    return bool(one(conn, "SELECT 1 FROM inquiries WHERE customer_id = ? AND status = 'needs_human' LIMIT 1", (customer_id,)))


def closing_ack_already_sent(conn, customer_id: int) -> bool:
    """같은 대화(마지막 인사 안내 이후 새 문의가 없는 동안)에서 TPL_CLOSING_ACK를 이미 보냈는가."""
    last = one(conn, "SELECT inquiry_id FROM messages WHERE customer_id = ? AND template_id = 'TPL_CLOSING_ACK' "
                     "ORDER BY id DESC LIMIT 1", (customer_id,))
    if not last:
        return False
    newer = all_(conn, "SELECT id FROM inquiries WHERE customer_id = ? AND id > ?", (customer_id, last["inquiry_id"]))
    for q in newer:  # 인사로 저장된 문의는 새 대화로 치지 않는다
        if not one(conn, "SELECT 1 FROM inquiry_logs WHERE inquiry_id = ? AND detail_json LIKE '%closing_greeting%'", (q["id"],)):
            return False
    return True


def duplicate_window_minutes() -> int:
    try:
        return max(int(os.environ.get("DUPLICATE_WINDOW_MIN") or 10), 0)
    except ValueError:
        return 10


def find_duplicate(conn, customer_id: int, body: str, now_iso: str, threshold: float = 0.85):
    """같은 고객의 직전 열린 문의가 최근 N분 안에 거의 같은 말을 했으면 그 문의를 돌려준다."""
    cur = normalize(body)
    if duplicate_window_minutes() <= 0:
        return None  # 0이면 중복 감지를 끈다
    if len(cur) < 4 or guard.detect_risks(body):
        return None
    prev = one(conn, "SELECT * FROM inquiries WHERE customer_id = ? AND status NOT IN ('closed','answered') "
                     "ORDER BY id DESC LIMIT 1", (customer_id,))
    if not prev:
        return None
    now = clock.parse(now_iso)
    try:
        age = now - clock.parse(prev["received_at"])
    except (TypeError, ValueError):
        return None
    if age < timedelta(0) or age > timedelta(minutes=duplicate_window_minutes()):
        return None
    run = one(conn, "SELECT status FROM agent_runs WHERE inquiry_id = ? ORDER BY id DESC LIMIT 1", (prev["id"],))
    if run and run["status"] == "failed":
        return None  # 처리에 실패한 문의는 다시 보내면 다시 처리한다
    if SequenceMatcher(None, normalize(prev["body"]), cur).ratio() < threshold:
        return None
    return prev
