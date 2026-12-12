"""답변 검사 금액 인식(D-067): 숫자+원 외에 한글·혼합·통화 표기를 정수 원으로 읽는다."""
import pytest

from app.services.guard import extract_amounts

from .conftest import login, register

# 걸려야 하는 표기 → 정수 원
RECOGNIZED = {
    "3만원": 30000, "3만 원": 30000, "1만원": 10000, "10만 원": 100000, "삼만원": 30000, "일만원": 10000, "십만원": 100000,
    "1만5천원": 15000, "1만 5천원": 15000, "3만 5천원": 35000, "5천원": 5000, "만원": 10000, "만 원": 10000, "천원": 1000,
    "백원": 100, "이천원": 2000, "삼십오만원": 350000, "일만오천원": 15000, "1만5000원": 15000, "1.5만원": 15000,
    "1억 5천만원": 150_000_000, "₩10,000": 10000, "₩ 3만": 30000, "￦5,000": 5000, "10,000 KRW": 10000, "KRW 5,000": 5000,
    "10000won": 10000, "10000 WON": 10000, "krw 7000": 7000, "10,000원": 10000, "25800원": 25800,
}

# 걸리면 안 되는 문장(원/₩/KRW/won이 없거나, 범위 안내, 한글 단어 속 글자)
NOT_AMOUNT = [
    "3만원대 상품", "1만원 이하 상품", "5만원 이상 구매 시", "2만원 미만", "3만원 초과", "2만큼 늘었어요", "만나서 반가워요", "백화점에서 샀어요",
    "천천히 보세요", "일만 해요", "삼원색", "사원 모집", "서울 일원", "이만큼", "오원", "제천원룸", "wonderful 10", "10 wonderful",
    "3만 이상", "일이 많아요", "삼천리", "구천", "만들어 드릴게요", "십일월 이십일", "2026년 12월 9일", "오천 개", "천 개 입고",
    "원래 가격", "주문번호 20261209-0044", "010-1234-5678",
]

# 알려진 오탐/감수: 모호하지만 금액으로 읽는다(걸리는 쪽이 현재 기대값). 읽는 방식을 바꾸면 기대값을 바꿀 것.
KNOWN_AMBIGUOUS = {
    "지하철이 만원이에요": 10000,       # '만원'(가득 참)도 10,000원으로 읽는다
    "오늘 이 만원짜리 쿠폰": 10000,       # '이'는 지시어로 보고 '만원'만 금액
}


def vals(text):
    return sorted(v for v, _ in extract_amounts(text))


@pytest.mark.parametrize("text,expected", list(RECOGNIZED.items()))
def test_recognized(text, expected):
    assert vals(f"환불은 {text} 입니다") == [expected], text
    assert vals(text) == [expected], text


@pytest.mark.parametrize("text", NOT_AMOUNT)
def test_not_amount(text):
    assert vals(text) == [], text


@pytest.mark.parametrize("text,expected", list(KNOWN_AMBIGUOUS.items()))
def test_known_ambiguous(text, expected):
    assert vals(text) == [expected], f"알려진 오탐/감수: 읽는 방식을 바꾸면 이 기대값을 바꿀 것 — {text!r}"


def test_no_double_count_and_multiple():
    assert vals("3만 5천원과 6,000원") == [6000, 35000]
    assert vals("₩10,000원") == [10000] and vals("10,000원 (10,000 KRW)") == [10000, 10000]
    assert vals("1만5000원") == [15000]  # 뒤쪽 '5000원'이 따로 세어지지 않는다
    assert vals("") == [] and vals("정상 문장") == []


def test_check_reply_catches_new_notations(client):
    h = login(client)
    ag = register(client, h, "C-101", "배송 언제 와요?", "2026-12-09T09:40:00+09:00")
    ag.start()
    order_no = ag.context()["recent_orders"][0]["order_no"]
    ag.tool("get_order", {"order_no": order_no})
    for text in ("추가 비용은 3만 5천원입니다.", "₩77,000 입니다.", "7만 원이 청구됩니다.", "77000won 입니다."):
        r = ag.tool("send_reply", {"body": text})
        assert r["blocked"] is True and "amount_not_in_tool_results" in r["reasons"], text
    # 정책 금액(6,000원)은 어떤 표기든 통과
    r = ag.tool("send_reply", {"body": "반품 배송비는 6천원입니다."})
    assert r["blocked"] is False, r
