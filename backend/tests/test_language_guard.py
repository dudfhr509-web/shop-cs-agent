"""답변 검사: 언어 혼입(foreign_script_in_reply)·깨진 반복(degenerate_repeat). 가짜 LLM만 사용."""
import pytest

from app.services.guard import check_reply, has_degenerate_repeat, has_foreign_script, unknown_english_words

FOREIGN = [
    "안녕하세요. 运費는 고객님 부담입니다.",
    "这边 확인해 보겠습니다.",
    "ありがとうございます 고객님",
    "カタカナ 상품입니다",
    "교환은 가능합니다。確認 부탁드립니다",
    "товар 불량 여부를 확인하겠습니다",
    "Ελληνικά 답변", "مرحبا 고객님", "สวัสดี 고객님", "नमस्ते 고객님", "שלום 고객님",
]

CLEAN = [
    "USB-C 케이블 주문 건 확인했습니다.",
    "주문번호 20261209-0044 배송 중입니다. 감사합니다 :)",
    "iPhone 15 Pro 케이스는 재고가 있습니다.",
    "배송비 3,000원이 부과됩니다.",
    "안녕하세요 고객님, 문의 주셔서 감사합니다.",
    "확인해 보겠습니다 ㅎㅎ ㅋㅋㅋㅋ",
    "모던 사각 밀폐용기 L 12월 8일 ①번 항목 ✅ 확인했어요 😊 · ㆍ “따옴표” ₩ ~ 하세요",
    "HB-6120-4471-0087 송장 확인했습니다.",
    "café 상품 문의",
]

REPEAT = [
    "Happens happening happening happening happening happening",
    "확인 확인 확인 하겠습니다",
    "배송이 지연되고 있습니다 배송이 지연되고 있습니다 배송이 지연되고 있습니다",
    "네, 네, 네, 알겠습니다",
    "감사합니다. 감사합니다! 감사합니다? 안녕히 계세요",
]

NOT_REPEAT = [
    "네 알겠습니다 네 확인했습니다",
    "배송 배송 중입니다",  # 2회만
    "0 0 0 수량",
    "1 2 3 4 5",
    "USB-C 케이블과 USB-C 어댑터 그리고 USB-C 허브",
    "주문하신 상품은 3일 뒤 도착하고 교환은 3일 안에 가능합니다.",
]


@pytest.mark.parametrize("s", FOREIGN)
def test_foreign_script_detected(s):
    assert has_foreign_script(s)


@pytest.mark.parametrize("s", CLEAN)
def test_foreign_script_clean(s):
    assert not has_foreign_script(s)
    assert not has_degenerate_repeat(s)


@pytest.mark.parametrize("s", REPEAT)
def test_repeat_detected(s):
    assert has_degenerate_repeat(s)


@pytest.mark.parametrize("s", NOT_REPEAT)
def test_repeat_not_detected(s):
    assert not has_degenerate_repeat(s)


def test_check_reply_reasons(client):
    from app import db

    with db.session() as conn:
        row = conn.execute("SELECT id, order_id FROM inquiries LIMIT 1").fetchone()
        inq = {"id": row["id"], "order_id": row["order_id"]}
        assert "foreign_script_in_reply" in check_reply(conn, inq, "안녕하세요 运費는 무료입니다")
        assert "foreign_script_in_reply" in check_reply(conn, inq, "ありがとう")
        assert "degenerate_repeat" in check_reply(conn, inq, "확인 확인 확인 하겠습니다")
        ok = check_reply(conn, inq, "USB-C 케이블 문의 확인했습니다.")
        assert "foreign_script_in_reply" not in ok and "degenerate_repeat" not in ok


ENG_INQ = {"id": None}


def test_english_word_check(client):
    from app import db

    with db.session() as conn:
        row = conn.execute("SELECT id, order_id FROM inquiries LIMIT 1").fetchone()
        inq = {"id": row["id"], "order_id": row["order_id"]}
        u = lambda t: unknown_english_words(conn, inq, t)
        # 실제 사례
        assert u("결제하신 Methods로 환불됩니다.") == ["Methods"]
        assert "foreign_script_in_reply" in check_reply(conn, inq, "товар 불량 여부를 확인하겠습니다")
        assert "english_word_in_reply" in check_reply(conn, inq, "결제하신 Methods로 환불됩니다.")
        # 안 걸림
        for ok in ["USB-C 케이블 확인했습니다.", "모던 사각 밀폐용기 L 입니다.", "HB-6120-4471-0087 송장입니다.",
                   "12월 8일 도착 예정입니다.", "FAQ 를 참고해 주세요", "https://example.com/shipping 참고", "Wi-Fi 와 abc 입니다"]:
            assert u(ok) == [], ok
        # 문의 본문에 있는 단어는 허용
        body = conn.execute("SELECT body FROM inquiries WHERE id = ?", (inq["id"],)).fetchone()["body"]
        conn.execute("UPDATE inquiries SET body = ? WHERE id = ?", (body + " Methods", inq["id"]))
        assert u("결제하신 Methods로 환불됩니다.") == []
        conn.execute("UPDATE inquiries SET body = ? WHERE id = ?", (body, inq["id"]))
