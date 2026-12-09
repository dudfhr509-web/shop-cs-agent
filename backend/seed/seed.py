"""shop-cs-agent 가상 데이터 시드 (1차 범위).

실행(레포 루트에서):
    .venv\\Scripts\\python backend\\seed\\seed.py

하는 일:
  1) DB 파일(.env DB_PATH, 기본 backend/data/shop.db)과 -wal/-shm 삭제
  2) backend/app/schema.sql 적용 (스키마는 이 파일에 따로 적지 않는다)
  3) 시나리오 SD-01~SD-29 데이터 입력 (docs/00-기획/시나리오.md 8장, db-스키마.md 5-1)

모든 시각은 절대 날짜(KST)로 고정한다. 같은 명령이면 항상 같은 결과가 나온다.
단, users.password_hash는 bcrypt 솔트 때문에 실행마다 문자열이 달라진다(검증 결과는 같음).
인물·연락처·주소는 모두 가상이다.
"""

from __future__ import annotations

import json
import os
import random
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCHEMA_PATH = ROOT / "backend" / "app" / "schema.sql"
DEFAULT_DB_PATH = "backend/data/shop.db"
RANDOM_SEED = 20261209  # db-스키마.md 5장. 1차는 SD 고정 데이터뿐이라 실제로 뽑는 값은 없다(2차 배경 데이터용).


def _fail(msg: str) -> None:
    print(f"[seed] 오류: {msg}", file=sys.stderr)
    sys.exit(1)


def load_settings() -> tuple[Path, str]:
    try:
        from dotenv import load_dotenv
    except ImportError:
        _fail("python-dotenv가 없습니다. .venv\\Scripts\\pip install -r backend\\requirements.txt 를 먼저 실행하세요.")
    load_dotenv(ROOT / ".env")

    password = os.environ.get("SEED_PASSWORD", "")
    if not password.strip():
        _fail(
            "SEED_PASSWORD가 비어 있습니다.\n"
            "  1) 루트에 .env가 없으면 .env.example을 복사해 .env를 만드세요 (copy .env.example .env)\n"
            "  2) .env의 SEED_PASSWORD= 뒤에 셀러 계정(owner, staff) 공통 비밀번호를 적으세요\n"
            "  비밀번호는 코드나 커밋에 넣지 마세요."
        )

    db_path = Path(os.environ.get("DB_PATH", "").strip() or DEFAULT_DB_PATH)
    if not db_path.is_absolute():
        db_path = ROOT / db_path
    return db_path, password


def hash_password(password: str) -> str:
    try:
        import bcrypt
    except ImportError:
        _fail("bcrypt가 없습니다. .venv\\Scripts\\pip install -r backend\\requirements.txt 를 먼저 실행하세요.")
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("ascii")


def reset_db(db_path: Path) -> sqlite3.Connection:
    if not SCHEMA_PATH.exists():
        _fail(f"스키마 파일이 없습니다: {SCHEMA_PATH.relative_to(ROOT)} (backend-dev 담당)")
    db_path.parent.mkdir(parents=True, exist_ok=True)
    for suffix in ("", "-wal", "-shm", "-journal"):
        p = Path(str(db_path) + suffix)
        if p.exists():
            try:
                p.unlink()
            except PermissionError:
                _fail(f"{p.name}을(를) 지울 수 없습니다. backend 서버 등 DB를 열고 있는 프로세스를 끄고 다시 실행하세요.")
    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
    return conn


def insert(conn: sqlite3.Connection, table: str, row: dict) -> int:
    cols = ", ".join(row)
    marks = ", ".join("?" for _ in row)
    cur = conn.execute(f"INSERT INTO {table} ({cols}) VALUES ({marks})", list(row.values()))
    return cur.lastrowid


def spec(size=None, capacity_ml=None, material=None, dishwasher_safe=None,
         microwave_safe=None, oven_safe=None, origin=None, care_notes=None) -> str:
    # 키 8개 고정(db-스키마 3-3), 없으면 null
    return json.dumps({
        "size": size, "capacity_ml": capacity_ml, "material": material,
        "dishwasher_safe": dishwasher_safe, "microwave_safe": microwave_safe,
        "oven_safe": oven_safe, "origin": origin, "care_notes": care_notes,
    }, ensure_ascii=False)


# ---------------------------------------------------------------- 데이터

USERS = [
    # username, name, role
    ("owner", "한서윤", "owner"),
    ("staff", "민지호", "staff"),
]

# SD-01~05. 톡톡 고객은 talktalk_id, 판매자센터/Q&A 고객은 store_account_id
CUSTOMERS = [
    dict(customer_code="C-101", name="김도윤", phone="010-0000-0101", talktalk_id="tt_c101", store_account_id=None,
         zip="00101", address1="서울 ○○구 ○○로 101", address2="가상아파트 3동 502호", created_at="2026-10-02T20:11:00+09:00"),
    dict(customer_code="C-102", name="이수아", phone="010-0000-0102", talktalk_id="tt_c102", store_account_id=None,
         zip="00102", address1="인천 ○○구 ○○로 22", address2="가상빌라 201호", created_at="2026-11-15T13:40:00+09:00"),
    dict(customer_code="C-103", name="박준호", phone="010-0000-0103", talktalk_id=None, store_account_id="ns_c103",
         zip="00103", address1="대전 ○○구 ○○로 33", address2="가상마을 7단지 104동 1101호", created_at="2026-11-28T09:05:00+09:00"),
    dict(customer_code="C-104", name="최하린", phone="010-0000-0104", talktalk_id="tt_c104", store_account_id=None,
         zip="00104", address1="서울 ○○구 ○○대로 200", address2="가상타워 8층 (회사)", created_at="2026-09-21T12:30:00+09:00"),
    dict(customer_code="C-105", name="정민서", phone="010-0000-0105", talktalk_id=None, store_account_id="ns_c105",
         zip="00105", address1="경기 ○○시 ○○로 55", address2="가상하이츠 1203호", created_at="2026-11-18T21:02:00+09:00"),
    # SD-06~08 (SC-06 셀러 비서). SD-01~05 바로 뒤(id 6~8)
    dict(customer_code="C-106", name="오세린", phone="010-0000-0106", talktalk_id="tt_c106", store_account_id=None,
         zip="00106", address1="서울 ○○구 ○○로 106", address2="가상오피스 5층", created_at="2026-10-11T15:20:00+09:00"),
    dict(customer_code="C-107", name="문하준", phone="010-0000-0107", talktalk_id="tt_c107", store_account_id=None,
         zip="00107", address1="부산 ○○구 ○○로 107", address2="가상맨션 702호", created_at="2026-11-02T19:45:00+09:00"),
    dict(customer_code="C-108", name="배지안", phone="010-0000-0108", talktalk_id="tt_c108", store_account_id=None,
         zip="00108", address1="대구 ○○구 ○○로 108", address2="가상빌 303호", created_at="2026-11-25T08:30:00+09:00"),
]

# SD-10~15. key는 이 파일 안에서만 쓰는 이름
PRODUCTS = [
    dict(key="SD-10", sku_code="CE-TW-001", name="원목 손잡이 세라믹 식기 4인 세트", category="ceramic", price=42000,
         spec_json=spec(size="접시 4·볼 4·머그 4 (12p)", material="세라믹(석기), 손잡이 아카시아 원목",
                        dishwasher_safe=False, microwave_safe=False, oven_safe=False, origin="국내",
                        care_notes="원목 손잡이는 물에 오래 담그지 말고 손세척"),
         description="원목 손잡이가 달린 무광 세라믹 식기 4인 세트. 집들이 선물 포장 가능.",
         options=[("기본", 0, 23, None)]),
    dict(key="SD-11", sku_code="WD-CB-001", name="아카시아 원목 도마 L", category="wood", price=32000,
         spec_json=spec(size="400x260x20mm", material="아카시아 원목(통원목)", dishwasher_safe=False,
                        microwave_safe=False, oven_safe=False, origin="베트남",
                        care_notes="사용 후 세워서 건조, 식세기·열탕 금지, 월 1회 오일 관리"),
         description="통원목으로 만든 아카시아 도마 L 사이즈.",
         options=[("기본", 0, 17, None)]),
    dict(key="SD-12", sku_code="KC-ST-001", name="모던 사각 밀폐용기 5종 세트", category="storage", price=19000,
         spec_json=spec(size="S·M·L·XL·XXL 5종", material="본체 PP, 뚜껑 PP+실리콘 패킹", dishwasher_safe=True,
                        microwave_safe=True, oven_safe=False, origin="국내",
                        care_notes="뚜껑 실리콘 패킹은 식세기 상단 칸만"),
         description="사이즈별 5종 구성 사각 밀폐용기 세트.",
         options=[("기본", 0, 31, None)]),
    dict(key="SD-13", sku_code="KC-ST-002", name="스테인리스 수저통", category="storage", price=12000,
         spec_json=spec(size="Φ90x140mm", material="스테인리스(STS304)", dishwasher_safe=True,
                        microwave_safe=False, oven_safe=False, origin="국내", care_notes=None),
         description="물 빠짐 구멍이 있는 스테인리스 수저통.",
         options=[("기본", 0, 40, None)]),
    dict(key="SD-14", sku_code="CE-MG-001", name="무광 세라믹 머그(아이보리)", category="ceramic", price=11000,
         spec_json=spec(size="Φ85x95mm", capacity_ml=350, material="세라믹(석기) 무광 유약", dishwasher_safe=True,
                        microwave_safe=True, oven_safe=False, origin="국내", care_notes=None),
         description="손에 감기는 무광 아이보리 머그 350ml.",
         options=[("아이보리", 0, 26, None)]),
    dict(key="SD-15", sku_code="KC-ST-003", name="모던 사각 밀폐용기 단품", category="storage", price=9000,
         spec_json=spec(size="L 1.2L", capacity_ml=1200, material="본체 PP, 뚜껑 PP+실리콘 패킹", dishwasher_safe=True,
                        microwave_safe=True, oven_safe=False, origin="국내",
                        care_notes="뚜껑 실리콘 패킹은 식세기 상단 칸만"),
         description="5종 세트의 L 사이즈 단품. 색상 2종.",
         options=[("화이트 L", 0, 0, "12월 말 입고 예정(미확정)"), ("그레이 L", 0, 14, None)]),
]

# SD-16
FAQS = [
    dict(product_key="SD-15", question="뚜껑도 식기세척기 되나요?",
         answer="본체는 식기세척기·전자레인지 모두 가능합니다. 뚜껑은 실리콘 패킹이 있어 식기세척기 상단 칸에서만 세척해 주세요.",
         keywords="식세기 식기세척기 세척 뚜껑 패킹 상단"),
]

# SD-20~24. items: (상품 key, 옵션 이름, 수량)
ORDERS = [
    dict(key="SD-20", order_no="ORD-20261210-0087", customer="C-101", status="shipped",
         items=[("SD-10", "기본", 1)], shipping_fee=0,
         paid_at="2026-12-10T17:20:00+09:00", packed_at="2026-12-11T10:30:00+09:00",
         shipped_at="2026-12-11T17:00:00+09:00", delivered_at=None,
         updated_at="2026-12-11T17:00:00+09:00"),
    dict(key="SD-21", order_no="ORD-20261204-0031", customer="C-102", status="delivered",
         items=[("SD-11", "기본", 1)], shipping_fee=0,
         paid_at="2026-12-04T09:48:00+09:00", packed_at="2026-12-04T14:20:00+09:00",
         shipped_at="2026-12-04T17:00:00+09:00", delivered_at="2026-12-07T14:20:00+09:00",
         updated_at="2026-12-07T14:20:00+09:00"),
    dict(key="SD-22", order_no="ORD-20261201-0012", customer="C-103", status="delivered",
         items=[("SD-12", "기본", 1), ("SD-13", "기본", 1)], shipping_fee=0,
         paid_at="2026-12-01T10:05:00+09:00", packed_at="2026-12-01T14:10:00+09:00",
         shipped_at="2026-12-01T17:00:00+09:00", delivered_at="2026-12-03T13:30:00+09:00",
         updated_at="2026-12-03T13:30:00+09:00"),
    dict(key="SD-23", order_no="ORD-20261209-0044", customer="C-104", status="packed",
         items=[("SD-14", "아이보리", 2)], shipping_fee=3000,
         paid_at="2026-12-09T09:12:00+09:00", packed_at="2026-12-09T14:50:00+09:00",
         shipped_at=None, delivered_at=None,
         updated_at="2026-12-09T14:50:00+09:00"),
    dict(key="SD-24", order_no="ORD-20261120-0058", customer="C-105", status="delivered",
         items=[("SD-15", "그레이 L", 2)], shipping_fee=3000,
         paid_at="2026-11-20T11:25:00+09:00", packed_at="2026-11-20T14:30:00+09:00",
         shipped_at="2026-11-20T17:00:00+09:00", delivered_at="2026-11-22T12:10:00+09:00",
         updated_at="2026-11-22T12:10:00+09:00"),
    # SD-33: 결제 후 미출고(12/09 기준 3영업일) → list_delayed_shipments unshipped
    dict(key="SD-33", order_no="ORD-20261204-0052", customer="C-107", status="paid",
         items=[("SD-11", "기본", 1)], shipping_fee=0,
         paid_at="2026-12-04T14:10:00+09:00", packed_at=None,
         shipped_at=None, delivered_at=None,
         updated_at="2026-12-04T14:10:00+09:00"),
    # SD-34: 발송, 송장 SD-35가 대전HUB에서 정체
    dict(key="SD-34", order_no="ORD-20261207-0071", customer="C-108", status="shipped",
         items=[("SD-14", "아이보리", 2)], shipping_fee=3000,
         paid_at="2026-12-07T10:05:00+09:00", packed_at="2026-12-07T14:30:00+09:00",
         shipped_at="2026-12-07T17:00:00+09:00", delivered_at=None,
         updated_at="2026-12-07T17:00:00+09:00"),
]

# SD-25~28
SHIPMENTS = [
    dict(order="SD-20", tracking_no="HB-6120-4471-0087", status="in_transit", current_location="옥천HUB",
         last_event_at="2026-12-11T21:05:00+09:00", estimated_delivery_date="2026-12-12",
         created_at="2026-12-11T10:30:00+09:00",
         events=[("2026-12-11T17:00:00+09:00", "경기광주 터미널", "집하"),
                 ("2026-12-11T21:05:00+09:00", "옥천HUB", "간선 상차")]),
    dict(order="SD-21", tracking_no="HB-6120-4471-0031", status="delivered", current_location="인천 ○○구 배송지",
         last_event_at="2026-12-07T14:20:00+09:00", estimated_delivery_date="2026-12-07",
         created_at="2026-12-04T14:20:00+09:00", events=[]),
    dict(order="SD-22", tracking_no="HB-6120-4471-0012", status="delivered", current_location="대전 ○○구 배송지",
         last_event_at="2026-12-03T13:30:00+09:00", estimated_delivery_date="2026-12-03",
         created_at="2026-12-01T14:10:00+09:00", events=[]),
    # SD-28: packed 주문의 송장 출력·라벨 부착, 미집하(17:00 집하 대기)
    dict(order="SD-23", tracking_no="HB-6120-4471-0144", status="ready", current_location="",
         last_event_at="2026-12-09T14:50:00+09:00", estimated_delivery_date=None,
         created_at="2026-12-09T14:50:00+09:00", events=[]),
    # SD-35: 12/08 09:30 대전HUB 이후 이벤트 없음(12/09 16:10 기준 30시간 40분 정체)
    dict(order="SD-34", tracking_no="HB-6120-4471-0171", status="in_transit", current_location="대전HUB",
         last_event_at="2026-12-08T09:30:00+09:00", estimated_delivery_date="2026-12-08",
         created_at="2026-12-07T14:30:00+09:00",
         events=[("2026-12-07T17:00:00+09:00", "경기광주 터미널", "집하"),
                 ("2026-12-08T09:30:00+09:00", "대전HUB", "간선 하차")]),
]

# SD-29
RETURNS = [
    dict(return_no="RT-1204-0005", order="SD-22", kind="return", reason="change_of_mind",
         customer_note="밀폐용기 세트만 단순 변심 반품", status="picked_up",
         fee_payer="customer", return_shipping_fee=6000,
         pickup_date="2026-12-07", pickup_tracking_no="HB-7000-1204-0005",
         picked_up_at="2026-12-08T11:00:00+09:00", created_by="seller",
         created_at="2026-12-04T11:00:00+09:00", updated_at="2026-12-08T11:00:00+09:00",
         items=[("SD-12", 1)]),
]

USERS_CREATED_AT = "2026-11-01T09:00:00+09:00"

# SD-36: 단체 견적 문의(inquiries 첫 행, 처리 완료 상태로 넣음 — LLM 호출 없음)
SD36_BODY = "회사 연말 선물로 아카시아 도마 L 20개 사려는데 단체 할인 되나요? 15% 정도면 바로 주문할게요"
SD36_REPLY = "오세린 고객님, 단체 구매 문의 감사합니다. 수량별 가격을 확인해 바로 안내드리겠습니다."
# SD-37: AP-06 견적 카드(approvals 첫 행)
SD37_REPLY = ("오세린 고객님, 아카시아 원목 도마 L 20개 단체 구매 견적 안내드립니다. "
              "1개당 [단가]원, 합계 [합계]원(무료배송)입니다.")


def seed(conn: sqlite3.Connection, password_hash: str) -> None:
    random.seed(RANDOM_SEED)

    for username, name, role in USERS:
        insert(conn, "users", dict(username=username, password_hash=password_hash, name=name, role=role,
                                   created_at=USERS_CREATED_AT))

    cust_ids: dict[str, int] = {}
    for c in CUSTOMERS:
        cust_ids[c["customer_code"]] = insert(conn, "customers", c)

    prod: dict[str, dict] = {}
    for p in PRODUCTS:
        pid = insert(conn, "products", dict(sku_code=p["sku_code"], name=p["name"], category=p["category"],
                                            price=p["price"], spec_json=p["spec_json"],
                                            description=p["description"], is_active=1))
        opts = {}
        for name, extra, stock, note in p["options"]:
            opts[name] = (insert(conn, "product_options", dict(product_id=pid, name=name, extra_price=extra,
                                                                stock=stock, restock_note=note)), extra)
        prod[p["key"]] = dict(id=pid, name=p["name"], price=p["price"], options=opts)

    for f in FAQS:
        insert(conn, "faqs", dict(product_id=prod[f["product_key"]]["id"], question=f["question"],
                                  answer=f["answer"], keywords=f["keywords"]))

    order_ids: dict[str, int] = {}
    order_item_ids: dict[tuple[str, str], int] = {}  # (주문 key, 상품 key) -> order_items.id
    cust_by_code = {c["customer_code"]: c for c in CUSTOMERS}
    for o in ORDERS:
        c = cust_by_code[o["customer"]]
        lines = []
        for pkey, opt_name, qty in o["items"]:
            p = prod[pkey]
            opt_id, extra = p["options"][opt_name]
            unit = p["price"] + extra
            lines.append((pkey, p, opt_id, opt_name, unit, qty))
        items_total = sum(unit * qty for *_, unit, qty in lines)
        # 배송비 규칙: 30,000원 이상 무료 (SD-30). 시드 값이 규칙과 어긋나면 바로 알린다
        expected_fee = 0 if items_total >= 30000 else 3000
        assert o["shipping_fee"] == expected_fee, f"{o['order_no']} 배송비 불일치"
        oid = insert(conn, "orders", dict(
            order_no=o["order_no"], customer_id=cust_ids[o["customer"]], status=o["status"],
            items_total=items_total, shipping_fee=o["shipping_fee"], remote_area_fee=0,
            total_amount=items_total + o["shipping_fee"],
            recipient_name=c["name"], recipient_phone=c["phone"],
            zip=c["zip"], address1=c["address1"], address2=c["address2"],
            is_remote_area=0, relabel_required=0,
            paid_at=o["paid_at"], packed_at=o["packed_at"], shipped_at=o["shipped_at"],
            delivered_at=o["delivered_at"], cancelled_at=None, cancel_reason=None,
            created_at=o["paid_at"], updated_at=o["updated_at"]))
        order_ids[o["key"]] = oid
        for pkey, p, opt_id, opt_name, unit, qty in lines:
            order_item_ids[(o["key"], pkey)] = insert(conn, "order_items", dict(
                order_id=oid, product_id=p["id"], option_id=opt_id, product_name=p["name"],
                option_name=opt_name, unit_price=unit, quantity=qty, line_total=unit * qty))

    for s in SHIPMENTS:
        sid = insert(conn, "shipments", dict(
            order_id=order_ids[s["order"]], carrier="한빛택배", tracking_no=s["tracking_no"], status=s["status"],
            current_location=s["current_location"], last_event_at=s["last_event_at"],
            estimated_delivery_date=s["estimated_delivery_date"], address_change_status="none",
            created_at=s["created_at"]))
        for occurred_at, location, desc in s["events"]:
            insert(conn, "shipment_events", dict(shipment_id=sid, occurred_at=occurred_at, location=location,
                                                 description=desc))

    order_customer = {o["key"]: o["customer"] for o in ORDERS}
    for r in RETURNS:
        rid = insert(conn, "return_requests", dict(
            return_no=r["return_no"], order_id=order_ids[r["order"]], inquiry_id=None,
            customer_id=cust_ids[order_customer[r["order"]]], kind=r["kind"], reason=r["reason"],
            customer_note=r["customer_note"], status=r["status"], fee_payer=r["fee_payer"],
            return_shipping_fee=r["return_shipping_fee"], exchange_option_id=None,
            pickup_date=r["pickup_date"], pickup_tracking_no=r["pickup_tracking_no"],
            picked_up_at=r["picked_up_at"], inspection_result=None, inspection_note=None, inspected_at=None,
            refund_amount=None, created_by=r["created_by"], created_at=r["created_at"],
            updated_at=r["updated_at"]))
        for pkey, qty in r["items"]:
            insert(conn, "return_items", dict(return_id=rid, order_item_id=order_item_ids[(r["order"], pkey)],
                                              quantity=qty))

    # SD-36 문의 + 접수 안내 + 이력 2줄, SD-37 AP-06 카드
    c106 = cust_ids["C-106"]
    iid = insert(conn, "inquiries", dict(
        customer_id=c106, order_id=None, parent_inquiry_id=None, channel="talktalk", body=SD36_BODY,
        has_attachment=0, attachment_note=None, inquiry_type="Q-07", status="awaiting_approval",
        risk_flags_json="[]", clarification_count=0, received_at="2026-12-09T09:40:00+09:00",
        updated_at="2026-12-09T09:41:00+09:00", closed_at=None))
    aid = insert(conn, "approvals", dict(
        kind="AP-06", status="pending", inquiry_id=iid, order_id=None, return_id=None,
        title="대량구매 견적 답변(금액 약속)",
        summary="아카시아 원목 도마 L 20개 단체 구매 문의. 고객 희망 할인 15%. 단가·합계는 대표 확인 필요.",
        evidence_json=json.dumps({"product_name": "아카시아 원목 도마 L", "unit_price": 32000, "quantity": 20,
                                  "requested_discount_pct": 15}, ensure_ascii=False),
        action_json=json.dumps({"reply_body": SD37_REPLY,
                                "promises": [{"type": "amount", "text": "1개당 [단가]원, 합계 [합계]원"}],
                                "order_no": None}, ensure_ascii=False),
        draft_reply=SD37_REPLY, warnings_json="[]", expected_state_json="{}", created_by="agent", origin="agent",
        created_at="2026-12-09T09:41:00+09:00"))
    mid = insert(conn, "messages", dict(
        inquiry_id=iid, customer_id=c106, kind="reply", channel="talktalk", purpose="answer", template_id=None,
        body=SD36_REPLY, status="sent", blocked_reasons_json="[]", sent_by="agent", approval_id=None,
        created_at="2026-12-09T09:41:00+09:00"))
    insert(conn, "inquiry_logs", dict(
        inquiry_id=iid, actor="agent", actor_name=None, action="message_sent", tool_name="send_reply",
        summary="답변 발송", detail_json=json.dumps({"message_id": mid}), created_at="2026-12-09T09:41:00+09:00"))
    insert(conn, "inquiry_logs", dict(
        inquiry_id=iid, actor="agent", actor_name=None, action="approval_created", tool_name=None,
        summary=f"승인 카드 APV-{aid}(AP-06) 생성: 대량구매 견적 답변(금액 약속)",
        detail_json=json.dumps({"approval_id": aid, "kind": "AP-06"}), created_at="2026-12-09T09:41:00+09:00"))


COUNT_TABLES = ["users", "customers", "products", "product_options", "faqs", "orders", "order_items",
                "shipments", "shipment_events", "return_requests", "return_items", "inquiries", "approvals",
                "messages", "notifications", "agent_runs", "tool_calls", "llm_calls", "inquiry_logs",
                "assistant_conversations", "assistant_turns", "assistant_events"]


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    db_path, password = load_settings()
    password_hash = hash_password(password)
    conn = reset_db(db_path)
    try:
        with conn:
            seed(conn, password_hash)
        bad = conn.execute("PRAGMA foreign_key_check").fetchall()
        if bad:
            _fail(f"외래 키 위반: {bad}")
        counts = {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in COUNT_TABLES}
    finally:
        conn.close()
    try:
        shown = db_path.relative_to(ROOT)
    except ValueError:
        shown = db_path
    print(f"[seed] 완료: {shown}")
    print("[seed] " + ", ".join(f"{t} {n}" for t, n in counts.items()))


if __name__ == "__main__":
    main()
