# backend/seed — 가상 데이터 시드

담당: seed-data. 1차 범위(`docs/01-설계/1차-범위.md` 2장)만 넣는다. 인물·연락처·주소는 모두 가상이다.

## 실행

레포 루트에서:

```powershell
copy .env.example .env        # 처음 한 번. .env 의 SEED_PASSWORD 에 셀러 계정 공통 비밀번호를 적는다
.\.venv\Scripts\python backend\seed\seed.py
```

- DB 파일(`.env` `DB_PATH`, 비우면 `backend/data/shop.db`)과 `-wal`/`-shm`을 지우고 `backend/app/schema.sql`을 적용한 뒤 데이터를 넣는다.
- 같은 명령이면 항상 같은 결과다(모든 시각은 절대 날짜, 랜덤 시드 `20261209`). 예외: `users.password_hash`는 bcrypt 솔트 때문에 문자열이 매번 다르다(같은 비밀번호로 검증됨).
- `SEED_PASSWORD`가 비었으면 안내 메시지를 내고 종료 코드 1로 끝난다.
- backend 서버가 DB를 열고 있으면 파일을 지우지 못한다 → 서버를 끄고 다시 실행.
- 쓰는 패키지: 표준 라이브러리 + `bcrypt`, `python-dotenv`.

## 데이터 요약 (시나리오 SD-xx, `docs/00-기획/시나리오.md` 8장)

| 테이블 | 행 | 내용 |
|---|---|---|
| users | 2 | `owner` 한서윤(대표), `staff` 민지호(파트타임). 비밀번호 = `.env` `SEED_PASSWORD`의 bcrypt 해시 |
| customers | 8 | SD-06~08 `C-106` 오세린 / `C-107` 문하준 / `C-108` 배지안(tt_c106~108, SC-06) + SD-01~05 `C-101` 김도윤(tt_c101) / `C-102` 이수아(tt_c102) / `C-103` 박준호(ns_c103) / `C-104` 최하린(tt_c104, 기본 배송지=회사) / `C-105` 정민서(ns_c105). 전화 `010-0000-01NN` |
| products | 6 | SD-10 식기 4인 세트 42,000 / SD-11 아카시아 도마 L 32,000 / SD-12 밀폐용기 5종 세트 19,000 / SD-13 수저통 12,000 / SD-14 무광 머그(아이보리) 11,000 / SD-15 밀폐용기 단품 9,000 |
| product_options | 7 | 각 상품 1개(`기본`, 머그는 `아이보리`) + SD-15 `화이트 L` 재고 0(`restock_note` "12월 말 입고 예정(미확정)"), `그레이 L` 재고 14 |
| faqs | 1 | SD-16 SD-15 "뚜껑도 식기세척기 되나요?" |
| orders | 7 | SD-33 `ORD-20261204-0052` **paid**(C-107, 도마 L ×1, 결제 12/04 14:10, 미출고) / SD-34 `ORD-20261207-0071` shipped(C-108, 머그 ×2, 12/07 17:00) / SD-20 `ORD-20261210-0087` shipped / SD-21 `ORD-20261204-0031` delivered(12/07) / SD-22 `ORD-20261201-0012` delivered(12/03, 31,000 무료배송) / SD-23 `ORD-20261209-0044` **packed**(22,000+3,000, `relabel_required` 0) / SD-24 `ORD-20261120-0058` delivered |
| order_items | 8 | SD-22만 2줄(밀폐용기 세트 + 수저통), SD-33·34 각 1줄 |
| shipments | 5 | SD-35 `HB-6120-4471-0171`(SD-34) in_transit 대전HUB, 마지막 이벤트 12/08 09:30(12/09 16:10 기준 30시간 정체) / SD-25 `HB-6120-4471-0087` in_transit 옥천HUB, 예상 12/12 / SD-26 `-0031` delivered / SD-27 `-0012` delivered / SD-28 `HB-6120-4471-0144` **ready**(미집하) |
| shipment_events | 4 | SD-25: 12/11 17:00 집하 → 21:05 옥천HUB 간선 상차 / SD-35 2건 |
| inquiries | 1 | SD-36 id 1 C-106 `awaiting_approval` Q-07 (12/09 09:40 접수) + `messages` 1건·`inquiry_logs` 2건 |
| approvals | 1 | SD-37 id 1 AP-06 `pending`, `origin: agent`, 답변 초안에 `[단가]`·`[합계]` 빈칸 |
| return_requests | 1 | SD-29 `RT-1204-0005` SD-22의 밀폐용기 세트, 변심, 고객 부담 6,000, `picked_up`(회수 12/07, 창고 도착 12/08 11:00), `inquiry_id` NULL, 승인 카드 없음 |
| return_items | 1 | 밀폐용기 세트 ×1 |
| 나머지 | 0 | `notifications`·`agent_runs`·`tool_calls`·`llm_calls`·`refunds`·`app_settings`·`assistant_*` (데모 중 생성) |

- SD-24(이전 주문)는 1차 범위 표대로 송장 행이 없다.
- SD-30(정책)은 backend `policy.py` 상수, SD-31(첨부)·SD-32(문의)는 데모 입력이다.

## demo_inquiries.json

SC-01~05 문의 5건(시나리오 원문 그대로). qa 스크립트가 시계를 `clock`으로 맞춘 뒤 `POST /api/inquiries`로 등록할 때 쓴다(화면은 frontend 프리셋 사용).

| 키 | 뜻 |
|---|---|
| `scenario`, `customer_code`, `channel`, `body`, `has_attachment`, `attachment_note` | 등록 입력 |
| `clock` | 문의 등록 시각(가상 시계, `1차-범위.md` 2-3) |
| `followups` | 이후 사람 동작 시각과 동작(참고용, `clock`이 null이면 시각 무관) |

권장 순서: SC-01 → 04 → 05 → 02 → 03 (고객이 겹치지 않아 시드를 다시 만들지 않고 이어서 해도 된다).

## demo_assistant_turns.json

SC-06 셀러 비서 4턴(T1 승인 대기 요약, T2 이수아 도마 반품, T3 지연 배송, T4 주문 상세에서 출고 지연 안내). 키: `turn`, `user`, `message`, `page_context`(null 가능), `clock`, `expect`(사전 조회·도구·`llm_calls` 참고값). qa가 `POST /api/assistant/turns`로 보낸다. SC-01~05 다음에 돌린다(T2는 SC-02 결과를 읽음).

## 2차로 미룬 것

배경 데이터(고객 35, 상품 18, 주문 100 등, `db-스키마.md` 5-2), 과거 문의 8건, 추가 데모 문의 후보(취소·대량구매·프롬프트 인젝션).
