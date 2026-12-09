# DB 스키마 (SQLite)

> 기준 DDL은 7장. `backend/app/schema.sql`은 7장과 **글자 그대로** 같아야 한다(아키텍처 4-1).
> 이름은 `api-spec.md`, `mcp-도구-목록.md`와 같다. 상태값(enum)은 영문 소문자 코드로 저장하고, 화면에서만 한글로 바꾼다(한글 표기는 각 표의 "화면 표기").

## 0. 공통 규칙

| 항목 | 규칙 |
|---|---|
| 기본 키 | `id INTEGER PRIMARY KEY AUTOINCREMENT`. 고객이 말하는 번호는 별도 컬럼(`orders.order_no`) |
| 시각 | `TEXT`, KST ISO 8601 (`2026-12-14T10:00:00+09:00`). 날짜만은 `YYYY-MM-DD` |
| 금액 | `INTEGER`, 원 단위 |
| 불리언 | `INTEGER` 0/1 |
| JSON | `TEXT`에 JSON 문자열. 컬럼 이름이 `_json`으로 끝남 |
| enum | `TEXT` + `CHECK(... IN (...))` |
| 외래 키 | `PRAGMA foreign_keys = ON` (연결마다) |
| 저널 | `PRAGMA journal_mode = WAL` |
| 개인정보 | 모두 가상. 전화번호는 `010-0000-NNNN` 형식만, 이름은 가상 |

## 1. 테이블 목록 (21개)

| 묶음 | 테이블 | 한 줄 설명 | 주로 쓰는 곳 |
|---|---|---|---|
| 계정 | `users` | 셀러 계정(대표·파트타임) | 로그인, 승인자 |
| 고객 | `customers` | 가상 고객 | 문의·주문 소유자 |
| 상품 | `products` | 상품(스펙 포함) | `get_product` |
| 상품 | `product_options` | 옵션·재고 | `get_product`, 교환 |
| 상품 | `faqs` | 상품 FAQ | `search_product_faq` |
| 주문 | `orders` | 주문 | 대부분 도구 |
| 주문 | `order_items` | 주문 상품 줄 | 반품·환불 계산 |
| 배송 | `shipments` | 송장(주문당 1개) | `get_shipment`, A-03 |
| 배송 | `shipment_events` | 배송 위치 이력 | `get_shipment`, A-03 |
| 문의 | `inquiries` | 고객 문의 | 전체 |
| 문의 | `inquiry_logs` | 처리 이력(P-06) | 문의 상세 |
| 문의 | `messages` | 고객에게 보낸 답변·문자(가상 발송) | `send_reply`, `send_sms`, A-02 |
| 반품 | `return_requests` | 반품·교환 건 | 반품 도구, AP-01~04 |
| 반품 | `return_items` | 반품 대상 주문 상품 줄 | 환불 계산 |
| 반품 | `refunds` | 환불 실행 기록 | AP-03, `execute_refund` |
| 승인 | `approvals` | **승인 대기 카드** AP-01~06 | 승인 화면, A-02 |
| 알림 | `notifications` | 셀러 알림 | `notify_seller`, A-03 |
| 에이전트 | `agent_runs` | A-01 실행 1회 | 문의 상세, internal API |
| 에이전트 | `tool_calls` | 도구 호출 1회(입력·결과) | 문의 상세 "사용한 도구" |
| 에이전트 | `llm_calls` | 실제 LLM 호출 수(하루 상한) | internal API, 사용량 화면 |
| 설정 | `app_settings` | 키-값(자동 처리 중지일 등) | backend |

## 2. 관계

```mermaid
erDiagram
    customers ||--o{ orders : places
    customers ||--o{ inquiries : asks
    orders ||--|{ order_items : has
    products ||--o{ product_options : has
    products ||--o{ faqs : has
    product_options ||--o{ order_items : "ordered as"
    orders ||--o| shipments : ships
    shipments ||--o{ shipment_events : logs
    inquiries }o--o| orders : "about (optional)"
    inquiries ||--o{ inquiry_logs : logs
    inquiries ||--o{ messages : replies
    inquiries ||--o{ agent_runs : runs
    agent_runs ||--o{ tool_calls : calls
    agent_runs ||--o{ llm_calls : uses
    orders ||--o{ return_requests : returns
    return_requests ||--|{ return_items : includes
    order_items ||--o{ return_items : "returned as"
    return_requests ||--o{ refunds : refunded
    inquiries ||--o{ approvals : "needs approval"
    approvals }o--o| return_requests : targets
    approvals }o--o| orders : targets
    users ||--o{ approvals : decides
```

## 3. 테이블 상세

### 3-1. `users`
| 컬럼 | 타입 | 설명 |
|---|---|---|
| id | INTEGER PK | |
| username | TEXT UNIQUE | 로그인 ID. 시드: `owner`(한서윤), `staff`(민지호) |
| password_hash | TEXT | bcrypt. 시드 값은 `.env` `SEED_PASSWORD`의 해시 |
| name | TEXT | 표시 이름 |
| role | TEXT | `owner` 대표 / `staff` 파트타임 |
| created_at | TEXT | |

권한: 승인 결정(`POST /api/approvals/{id}/decision`)은 `owner`만. 나머지는 둘 다.

### 3-2. `customers`
| 컬럼 | 타입 | 설명 |
|---|---|---|
| id | INTEGER PK | |
| customer_code | TEXT UNIQUE | 사람이 읽는 고객 코드 `C-NNN` (시나리오 SD-01~05는 `C-101`~`C-105` 고정) |
| name | TEXT | 가상 이름 |
| phone | TEXT | `010-0000-NNNN` |
| talktalk_id | TEXT UNIQUE NULL | 톡톡 채널 식별값(가상, 예 `tt_a1b2`) |
| store_account_id | TEXT UNIQUE NULL | 판매자센터 고객 문의·Q&A 계정 식별값(가상, 예 `ns_c103`) |
| zip, address1, address2 | TEXT | 기본 배송지 |
| created_at | TEXT | |

### 3-3. `products`, `product_options`, `faqs`
`products`
| 컬럼 | 타입 | 설명 |
|---|---|---|
| id | INTEGER PK | |
| sku_code | TEXT UNIQUE | 예 `KC-ST-001` |
| name | TEXT | |
| category | TEXT | `storage` 수납용기 / `wood` 원목 도마·조리도구 / `ceramic` 세라믹 식기 / `bath` 욕실 소품 |
| price | INTEGER | 기본가 |
| spec_json | TEXT | `{"size":"180x120x70mm","capacity_ml":900,"material":"트라이탄","dishwasher_safe":true,"microwave_safe":false,"oven_safe":false,"origin":"국내","care_notes":"뚜껑 실리콘 패킹은 식세기 상단 칸만"}` 키는 이 8개 고정(없으면 null). 부위별 예외(SD-15)는 `care_notes` |
| description | TEXT | |
| is_active | INTEGER | 판매 중 1 |

`product_options`
| 컬럼 | 타입 | 설명 |
|---|---|---|
| id | INTEGER PK | |
| product_id | INTEGER FK | |
| name | TEXT | 예 `화이트 / 대` |
| extra_price | INTEGER | 추가금 |
| stock | INTEGER | 재고 수량 |
| restock_note | TEXT NULL | **내부 메모**(예 "12월 말 입고 예정, 미확정"). 도구 결과에는 나가지만 답변 가드 때문에 날짜 약속은 AP-06로 감 |

`faqs`
| 컬럼 | 타입 | 설명 |
|---|---|---|
| id | INTEGER PK | |
| product_id | INTEGER FK NULL | NULL이면 공통 FAQ(배송·교환 정책 등) |
| question | TEXT | |
| answer | TEXT | |
| keywords | TEXT | 공백 구분 검색 보조어 (`식세기 식기세척기 세척`) |

### 3-4. `orders`, `order_items`
`orders`
| 컬럼 | 타입 | 설명 |
|---|---|---|
| id | INTEGER PK | |
| order_no | TEXT UNIQUE | 고객이 말하는 번호, 형식 `ORD-YYYYMMDD-NNNN` (예 `ORD-20261210-0087`, 시나리오 SD-20~24) |
| customer_id | INTEGER FK | |
| status | TEXT | 아래 enum |
| items_total | INTEGER | 상품 합계 |
| shipping_fee | INTEGER | 0 또는 3000 (30,000원 이상 무료) |
| remote_area_fee | INTEGER | 0 또는 3000 (제주·도서산간) |
| total_amount | INTEGER | 결제액 = items_total + shipping_fee + remote_area_fee |
| recipient_name, recipient_phone | TEXT | 받는 사람 |
| zip, address1, address2 | TEXT | 배송지 |
| is_remote_area | INTEGER | 0/1 |
| relabel_required | INTEGER | 1이면 포장 후 주소 바뀜 → 라벨 교체 필요(사람) |
| paid_at, packed_at, shipped_at, delivered_at, cancelled_at | TEXT NULL | 단계별 시각 |
| cancel_reason | TEXT NULL | |
| created_at, updated_at | TEXT | |

`orders.status` (화면 표기)
| 값 | 화면 | 다음 가능 상태 | 누가 바꾸나 |
|---|---|---|---|
| `paid` | 결제완료 | preparing, cancelled | 시드/수동 |
| `preparing` | 발송준비 | packed, cancelled | 시드/수동 |
| `packed` | 포장완료 | shipped, cancelled | 시드/수동 |
| `shipped` | 발송 | delivered | 시드/수동 |
| `delivered` | 배송완료 | (끝) | 시드/수동 |
| `cancelled` | 취소 | (끝) | `cancel_order` |

- "발송 전" = `paid`, `preparing`, `packed`. `cancel_order`는 이 셋에서 허용(`packed`면 셀러 알림 `packed_cancelled`). `update_shipping_address`는 `paid`, `preparing`은 그대로, `packed`면 `relabel_required=1` + 알림 `relabel_required`(고객 완료 답변은 `POST /api/orders/{order_no}/relabel-done`에서 `relabel_required=0`으로 내릴 때 backend가 템플릿 발송, D-017). `shipped`·`delivered`는 둘 다 `PRECONDITION`(→ AP-04 / AP-05).
- 반품 진행 여부는 주문 상태가 아니라 `return_requests`로 본다.

`order_items`
| 컬럼 | 타입 | 설명 |
|---|---|---|
| id | INTEGER PK | |
| order_id | INTEGER FK | |
| product_id | INTEGER FK | |
| option_id | INTEGER FK | |
| product_name, option_name | TEXT | 주문 시점 이름(스냅샷) |
| unit_price | INTEGER | 옵션 추가금 포함 단가 |
| quantity | INTEGER | |
| line_total | INTEGER | unit_price × quantity |

### 3-5. `shipments`, `shipment_events`
`shipments` (송장 출력 시점 = 주문이 `packed`가 될 때 `ready`로 생성 가능, 늦어도 `shipped`가 될 때 생성. 주문당 1개. SD-28은 `packed` 주문의 `ready` 송장)
| 컬럼 | 타입 | 설명 |
|---|---|---|
| id | INTEGER PK | |
| order_id | INTEGER FK UNIQUE | |
| carrier | TEXT | 항상 `한빛택배`(가상) |
| tracking_no | TEXT UNIQUE | 가상 송장 `HB-NNNN-NNNN-NNNN` (예 `HB-6120-4471-0087`) |
| status | TEXT | `ready` 송장 출력·집하 대기(미집하) / `in_transit` 이동 중 / `out_for_delivery` 배송 출발 / `delivered` 배송 완료 |
| current_location | TEXT | 예 `옥천 HUB` |
| last_event_at | TEXT | 마지막 위치 변경 시각(A-03 정체 판단: 24시간 이상 변화 없음) |
| estimated_delivery_date | TEXT | `YYYY-MM-DD` |
| address_change_status | TEXT | `none` / `requested`(AP-05 실행 후, "확정 아님") |
| created_at | TEXT | |

`shipment_events`: `id`, `shipment_id` FK, `occurred_at`, `location`, `description`(예 `간선 상차`).

### 3-6. `inquiries`
| 컬럼 | 타입 | 설명 |
|---|---|---|
| id | INTEGER PK | |
| customer_id | INTEGER FK | 채널에서 식별된 고객(백엔드가 확정, LLM이 바꿀 수 없음) |
| order_id | INTEGER FK NULL | 처리 중 특정된 주문(도구가 주문을 다루면 백엔드가 채움) |
| parent_inquiry_id | INTEGER FK NULL | 확인 질문에 대한 고객 답이면 앞 문의 |
| channel | TEXT | `talktalk` 톡톡 / `qna` 판매자센터 문의 / `phone` 전화(콜백 메모) |
| body | TEXT | 원문 그대로 |
| has_attachment | INTEGER | 사진 첨부 여부 |
| attachment_note | TEXT NULL | 가상 첨부 설명(예 "도마 모서리 갈라짐 사진") |
| inquiry_type | TEXT NULL | `Q-01`~`Q-07`, 에이전트가 `set_inquiry_status`로 태그 |
| status | TEXT | 아래 enum |
| risk_flags_json | TEXT | `[]`, `["injection"]`, `["legal_threat"]`. 등록 시 backend 규칙 탐지(에이전트-구성 4-3, E-08) |
| clarification_count | INTEGER | 확인 질문(`send_reply` purpose=`clarify`) 보낸 횟수 (E-05) |
| received_at | TEXT | 접수 시각 |
| updated_at | TEXT | |
| closed_at | TEXT NULL | |

`inquiries.status` (에이전트-구성 4-1과 동일)
| 값 | 화면 | 들어오는 경로 |
|---|---|---|
| `received` | 접수 | 등록 / 재처리 대기 / LLM 한도로 보류 |
| `processing` | 에이전트 처리 중 | agent run `running` 보고 시 backend |
| `answered` | 답변 완료 | 에이전트 `set_inquiry_status`, A-02 |
| `in_progress` | 후속 진행 중 | 에이전트, A-02 (회수 대기 등) |
| `awaiting_approval` | 승인 대기 | `create_approval` 성공 시 backend 자동, 답변 가드 차단 시 |
| `needs_human` | 사람 확인 필요 | 에이전트, run 실패, 위험 플래그, 승인 반려 |
| `closed` | 종료 | 셀러, A-02(환불 완료 등) |

에이전트(`set_inquiry_status`)가 정할 수 있는 값: `answered`, `in_progress`, `awaiting_approval`, `needs_human` 만. 그 외는 셀러 API·backend가 정한다.

### 3-7. `inquiry_logs` (처리 이력, P-06)
| 컬럼 | 타입 | 설명 |
|---|---|---|
| id | INTEGER PK | |
| inquiry_id | INTEGER FK | |
| actor | TEXT | `agent` / `seller` / `executor`(A-02) / `monitor`(A-03) / `system` |
| actor_name | TEXT NULL | 셀러 username 등 |
| action | TEXT | `tool_call`, `status_change`, `note`, `message_sent`, `message_blocked`, `approval_created`, `approval_decided`, `executed`, `run_started`, `run_finished` |
| tool_name | TEXT NULL | action=`tool_call`일 때 |
| summary | TEXT | 한 줄 요약(화면 표시용, 예 "주문 ORD-20261211-0007 취소") |
| detail_json | TEXT | 상세 |
| created_at | TEXT | |

backend는 **모든 변경 도구 호출, 상태 변경, 메시지, 승인 결정**에 자동으로 한 줄을 남긴다. `add_inquiry_log`는 에이전트 판단 메모(action=`note`).

### 3-8. `messages` (고객에게 보낸 것, 가상 발송)
| 컬럼 | 타입 | 설명 |
|---|---|---|
| id | INTEGER PK | |
| inquiry_id | INTEGER FK NULL | A-03 선제 안내처럼 문의가 없을 수 있음 |
| customer_id | INTEGER FK | |
| kind | TEXT | `reply` 채널 답변 / `sms` 문자 |
| channel | TEXT | `talktalk` / `qna` / `phone` / `sms` |
| purpose | TEXT | `answer` 답변 / `clarify` 확인 질문 / `notice` 안내(A-02·문자) |
| template_id | TEXT NULL | 템플릿 사용 시(api-spec 8장) |
| body | TEXT | 실제 문장 |
| status | TEXT | `sent` 발송됨 / `blocked` 답변 가드 차단(발송 안 됨) |
| blocked_reasons_json | TEXT | `[]` 또는 `["amount_not_in_tool_results", ...]` |
| sent_by | TEXT | `agent` / `executor` / `seller`(셀러 직접 답변, 라벨 교체 완료 시 `TPL_ADDRESS_CHANGED`) |
| approval_id | INTEGER FK NULL | 차단돼 만들어진 AP-06 카드, 또는 실행한 카드 |
| created_at | TEXT | |

### 3-9. `return_requests`, `return_items`, `refunds`
`return_requests`
| 컬럼 | 타입 | 설명 |
|---|---|---|
| id | INTEGER PK | |
| return_no | TEXT UNIQUE | 사람이 읽는 반품번호 `RT-MMDD-NNNN`(접수일 월일, 예 `RT-1204-0005`). 도구·카드·화면은 이 번호를 쓴다 |
| order_id | INTEGER FK | |
| inquiry_id | INTEGER FK NULL | 접수 계기 문의 |
| customer_id | INTEGER FK | |
| kind | TEXT | `return` 반품 / `exchange` 교환 |
| reason | TEXT | `change_of_mind` 변심 / `defective` 불량 / `damaged` 파손 / `wrong_item` 오배송 / `unclear` 애매 |
| customer_note | TEXT NULL | 고객이 말한 사유 요약 |
| status | TEXT | 아래 enum |
| fee_payer | TEXT NULL | `customer` / `seller`. 확정 전 NULL |
| return_shipping_fee | INTEGER | 고객 부담이면 6000, 판매자 부담이면 0 (확정 시) |
| exchange_option_id | INTEGER FK NULL | 교환 받을 옵션 |
| pickup_date | TEXT NULL | 회수 예정일 `YYYY-MM-DD` |
| pickup_tracking_no | TEXT NULL | 회수 송장(가상, `HB-` 형식) |
| picked_up_at | TEXT NULL | |
| inspection_result | TEXT NULL | `ok` 이상 없음 / `defect_confirmed` 불량 확인 / `customer_damage` 고객 과실 |
| inspection_note | TEXT NULL | |
| inspected_at | TEXT NULL | |
| refund_amount | INTEGER NULL | 실행된 환불액 |
| created_by | TEXT | `agent` / `executor` / `seller` |
| created_at, updated_at | TEXT | |

`return_requests.status`
| 값 | 화면 | 다음 | 누가 |
|---|---|---|---|
| `pending_approval` | 승인 대기 | requested, rejected | `create_approval`(AP-01/AP-02)이 카드와 함께 생성 |
| `requested` | 접수 | pickup_scheduled, cancelled | `create_return_request`(변심·7일 이내 자동 확정), A-02 `confirm_return`/`confirm_exchange`/`convert_cancel_to_return` |
| `pickup_scheduled` | 회수 대기 | picked_up | `schedule_pickup` |
| `picked_up` | 회수 완료(검수 대기) | refund_pending, inspected, completed | 셀러 `POST /api/returns/{id}/picked-up`(가상 택배 회수 완료) |
| `inspected` | 검수 완료(사람 판단 필요) | refund_pending, completed | 검수 결과 `customer_damage`일 때 |
| `refund_pending` | 환불 대기 | completed | 반품 검수 입력 시 backend가 AP-03 카드 생성 |
| `completed` | 완료 | (끝) | A-02 `execute_refund`(반품) / 검수 입력(교환: 교환품 발송 처리) |
| `rejected` | 반려 | (끝) | AP-01/AP-02 반려 |
| `cancelled` | 취소 | (끝) | 셀러 |

자동 확정 조건(D-006): `kind=return` AND `reason=change_of_mind` AND 주문 `delivered` AND 수령 후 7일 이내. 이때 `fee_payer=customer`, `return_shipping_fee=6000`, `status=requested`. 그 외는 `create_return_request`가 409로 거부하고, `create_approval`(AP-01/AP-02)이 반품을 `pending_approval`로 만든다(D-011).

`return_items`: `id`, `return_id` FK, `order_item_id` FK, `quantity`.

`refunds`
| 컬럼 | 타입 | 설명 |
|---|---|---|
| id | INTEGER PK | |
| return_id | INTEGER FK | |
| order_id | INTEGER FK | |
| approval_id | INTEGER FK | AP-03 카드 |
| amount | INTEGER | 실행 금액(셀러 수정 반영) |
| breakdown_json | TEXT | `calc_refund_amount` 결과의 `breakdown` |
| executed_by | INTEGER FK | users.id |
| executed_at | TEXT | |

### 3-10. `approvals` (승인 대기 카드)
| 컬럼 | 타입 | 설명 |
|---|---|---|
| id | INTEGER PK | 화면 표기 `APV-{id}` |
| kind | TEXT | `AP-01`~`AP-06` (에이전트-구성 3-1) |
| status | TEXT | 아래 enum |
| inquiry_id | INTEGER FK NULL | A-03이 만든 카드는 NULL 가능 |
| order_id | INTEGER FK NULL | |
| return_id | INTEGER FK NULL | AP-01·02·03 필수 |
| title | TEXT | 카드 제목(예 "환불 22,000원 실행") |
| summary | TEXT | 에이전트 판단 근거 2~3줄 |
| evidence_json | TEXT | 근거 도구 결과(예 `{"days_since_delivery":3,"within_7_days":true}`) |
| action_json | TEXT | 승인 시 실행할 내용. 종류별 형식은 api-spec 8-1 |
| draft_reply | TEXT | 승인 후 보낼 고객 답변 초안(수정 가능) |
| warnings_json | TEXT | `[]` 또는 `["injection_suspected","legal_threat","amount_exceeds_paid","policy_exception","state_changed"]` |
| expected_state_json | TEXT | 생성 시점 상태 스냅샷 `{"order_status":"delivered","return_status":"pending_approval"}` (E-06 재검증) |
| created_by | TEXT | `agent` / `system`(검수→AP-03, 답변 가드→AP-06) / `monitor` |
| decision | TEXT NULL | `approve` / `reject` |
| edits_json | TEXT NULL | "수정 후 승인" 값 |
| reject_reason | TEXT NULL | api-spec 3-4 코드 |
| decision_note | TEXT NULL | |
| decided_by | INTEGER FK NULL | users.id |
| decided_at | TEXT NULL | |
| execution_result_json | TEXT NULL | A-02 실행 결과 |
| reminded_at | TEXT NULL | A-03 4시간 리마인드 시각 |
| created_at | TEXT | |

`approvals.status`
| 값 | 화면 | 뜻 |
|---|---|---|
| `pending` | 승인 대기 | 결정 가능 |
| `approved` | 승인·실행됨 | A-02 실행 성공 |
| `rejected` | 반려 | |
| `stale` | 상태 변경됨 | 승인 시 재검증 실패(E-06), 실행 안 함 |
| `failed` | 실행 실패 | 실행 중 오류(트랜잭션 롤백, 다시 시도 불가 → 사람 처리) |

멱등: 같은 `(inquiry_id, kind)`에 `pending` 카드는 하나만(부분 유니크 인덱스). 이미 있으면 `create_approval`은 기존 카드를 돌려준다.

### 3-11. `notifications`
| 컬럼 | 타입 | 설명 |
|---|---|---|
| id | INTEGER PK | |
| kind | TEXT | 아래 |
| severity | TEXT | `info` / `warn` / `critical` |
| title | TEXT | |
| body | TEXT | |
| inquiry_id, order_id, approval_id, return_id | INTEGER FK NULL | 관련 대상 |
| created_by | TEXT | `agent` / `monitor` / `system` |
| dedupe_key | TEXT UNIQUE NULL | 같은 알림 중복 방지(예 `shipping_delay:ORD-20261208-0003`) |
| is_read | INTEGER | |
| created_at | TEXT | |

`notifications.kind`
| 값 | 만드는 곳 | 뜻 |
|---|---|---|
| `seller_alert` | `notify_seller` (에이전트) | 에이전트가 보낸 일반 알림 |
| `needs_human` | backend | 문의가 `needs_human`이 됨 |
| `agent_failed` | backend | run 실패 |
| `agent_paused` | backend | LLM 하루 상한·429로 자동 처리 중지 |
| `relabel_required` | backend | 포장 후 주소 변경 |
| `packed_cancelled` | backend | 포장 후 취소(출고 목록에서 빼기) |
| `shipping_delay` | A-03 규칙① | 결제 후 2영업일 넘게 미출고 |
| `shipment_stuck` | A-03 규칙② | 송장 위치 24시간 이상 변화 없음 |
| `pickup_missing` | A-03 규칙③ | 반품 접수인데 회수 접수 없음(재시도 실패) |
| `pickup_overdue` | A-03 규칙④ | 회수 예정일 +2일 지나도 회수 안 됨 |
| `cutoff_summary` | A-03 규칙⑤ | 출고 마감 전 취소·주소변경 요약 |
| `approval_reminder` | A-03 규칙⑥ | 승인 대기 4시간 이상 |

### 3-12. `agent_runs`, `tool_calls`, `llm_calls`, `app_settings`
`agent_runs`
| 컬럼 | 타입 | 설명 |
|---|---|---|
| id | INTEGER PK | |
| inquiry_id | INTEGER FK | |
| trigger | TEXT | `auto`(등록 시) / `reprocess`(재처리 버튼) |
| status | TEXT | `queued` / `running` / `succeeded` / `failed` / `skipped`(LLM 한도·중지로 처리 안 함) |
| fake_mode | INTEGER | 가짜 LLM이면 1 |
| llm_calls | INTEGER | 이 실행에서 LLM 호출 수(가짜 포함) |
| models_used | TEXT NULL | 쉼표 구분 |
| final_message | TEXT NULL | 모델의 마지막 메시지(내부용, 고객 발송 아님) |
| error_code | TEXT NULL | `LLM_LIMIT`, `LLM_RATE_LIMITED`, `LLM_ERROR`, `MAX_CALLS`, `TOOL_ERROR`, `AGENT_UNAVAILABLE`, `INTERNAL` |
| error_message | TEXT NULL | |
| created_at, started_at, finished_at | TEXT | |

`tool_calls` (backend가 `/api/agent-tools/*` 요청마다 자동 기록)
| 컬럼 | 타입 | 설명 |
|---|---|---|
| id | INTEGER PK | |
| run_id | INTEGER FK NULL | 헤더 `X-Run-Id` |
| inquiry_id | INTEGER FK | 헤더 `X-Inquiry-Id` |
| tool_name | TEXT | mcp-도구-목록의 이름 |
| args_json | TEXT | 입력 |
| ok | INTEGER | |
| result_json | TEXT | 응답 본문(성공 데이터 또는 error) |
| error_code | TEXT NULL | |
| duration_ms | INTEGER | |
| created_at | TEXT | |

`llm_calls` (실제 LLM만. 가짜 LLM은 기록 안 함)
| 컬럼 | 타입 | 설명 |
|---|---|---|
| id | INTEGER PK | |
| run_id | INTEGER FK | |
| inquiry_id | INTEGER FK | |
| model | TEXT | |
| kst_date | TEXT | `YYYY-MM-DD` (하루 집계 키) |
| result | TEXT | `reserved` / `ok` / `error` / `rate_limited` |
| created_at, updated_at | TEXT | |

하루 사용량 = 그날 `kst_date`의 행 수(결과와 무관, 예약도 1회로 셈). `LLM_DAILY_LIMIT` 이상이면 예약 거부.

`app_settings`: `key TEXT PK`, `value TEXT`, `updated_at`. 쓰는 키: `agent_paused_date`(`YYYY-MM-DD`, 그날 자동 처리 중지), `monitor_last_run_at`, `clock_offset_sec`(데모 가상 시계: 실제 시각에 더할 초. 없으면 0, 아키텍처 8장).

하루 LLM 사용량의 `kst_date`는 **실제 시각** 기준이다(무료 한도는 실제 날짜로 리셋되므로 가상 시계를 쓰지 않는다).

## 4. 인덱스

DDL 7장에 포함: `orders(customer_id)`, `orders(status)`, `inquiries(status)`, `inquiries(customer_id)`, `inquiry_logs(inquiry_id)`, `messages(inquiry_id)`, `return_requests(order_id)`, `return_requests(status)`, `approvals(status)`, `approvals(inquiry_id, kind) WHERE status='pending'`(유니크), `notifications(is_read)`, `tool_calls(inquiry_id)`, `llm_calls(kst_date)`, `agent_runs(inquiry_id)`.

## 5. 시드 데이터 (seed-data 기준)

기준: **`docs/00-기획/시나리오.md` 8장 SD-01~SD-31이 필수 데이터**이고, 그 밖은 배경 데이터다. 고정 랜덤 시드(`random.seed(20261209)`).
날짜는 **절대 날짜**로 넣는다(기준 주간 2026-12-07(월)~12-14(월)). 데모에서는 가상 시계(아키텍처 8장)를 시나리오 접수 시각에 맞춘다.

### 5-1. SD 행 → 테이블 매핑

| SD | 테이블 | 넣는 값(키 컬럼) |
|---|---|---|
| SD-01~05 | `customers` | `customer_code` `C-101`~`C-105`. 톡톡 고객(C-101·102·104)은 `talktalk_id`, C-103·C-105는 `store_account_id` |
| SD-10~15 | `products`, `product_options` | SD-15 옵션 `화이트 L`(stock 0, `restock_note` 있음) / `그레이 L`(stock 14), `spec_json.care_notes`에 뚜껑 예외 |
| SD-16 | `faqs` | `product_id` = SD-15 |
| SD-20~24 | `orders`, `order_items` | `order_no` 그대로(`ORD-…`). SD-20 `shipped`, SD-21·22·24 `delivered`, SD-23 **`packed`**(배송비 3,000, `relabel_required` **0** — 데모 중 A-01이 1로, "라벨 교체 완료" 클릭 시 0) |
| SD-25 | `shipments`+`shipment_events` | `HB-6120-4471-0087`, `in_transit`, 이벤트: 12/11 17:00 집하 → 12/11 21:05 옥천HUB 간선 상차, `estimated_delivery_date` 2026-12-12 |
| SD-26, SD-27 | `shipments` | `delivered`(12/07, 12/03) |
| SD-28 | `shipments` | `HB-6120-4471-0144`, **`ready`**(송장 출력, 미집하) — `packed` 주문의 송장 |
| SD-29 | `return_requests`+`return_items` | `RT-1204-0005`, SD-22의 SD-12 줄만, `change_of_mind`, `fee_payer=customer`, `return_shipping_fee=6000`, `status=picked_up`, `pickup_date` 2026-12-07, `picked_up_at` 2026-12-08T11:00:00+09:00(창고 도착 = 회수 완료, 시나리오 SC-03), `created_at` 12/04, 승인 카드 없음 |
| SD-30 | (DB 아님) | backend `policy.py` 상수 |
| SD-31 | `inquiries.has_attachment`, `attachment_note` | 데모 입력 시 값으로 들어감(파일 업로드 없음) |
| SD-32 | (시드 아님) | 데모 중 `POST /api/inquiries`로 등록. seed-data는 `backend/seed/demo_inquiries.json`에 5건 원문·채널·고객·가상 시각을 적어 둔다 |

### 5-2. 배경 데이터 (규모 보여주기용, SD 고객과 섞지 않음)

| 테이블 | 개수 | 메모 |
|---|---|---|
| users | 2 | `owner`(한서윤), `staff`(민지호) |
| customers | +35 | `C-001`~`C-035` |
| products / product_options | +18 / +45 | 4개 카테고리 고르게, 재고 0 옵션 2개 이상 |
| faqs | +30 | 공통(배송·교환 정책) 10 + 상품별 |
| orders | +100 | 2026-11-30~12-14 결제. delivered 50%, shipped 20%, packed 5%, preparing 10%, paid 10%, cancelled 5%. 무료배송·도서산간 섞기 |
| shipments | 배경 shipped·delivered 주문마다 | A-03 데모용: 정체(마지막 이벤트 30시간 이상 전) 1건, 결제 후 3영업일 미출고 1건 |
| return_requests | +2 | 접수(`requested`)인데 회수 없음 1건(R3 데모), 완료 1건 |
| inquiries | +8 | 과거 처리분(`answered`/`closed`), 목록 화면 채우기용 |
| approvals, messages, logs, runs, llm_calls | 0 | 데모 중 생성 |

9장 추가 데모 후보(취소·대량구매·인젝션)는 배경 고객 중 하나로 seed-data가 `demo_inquiries.json`에 후보 문의만 추가한다(발송 전 주문 1건 필요).

## 6. 위험 탐지 패턴 (backend `guard.py`, 문의 등록 시)

| 플래그 | 패턴(예, 대소문자·공백 무시) |
|---|---|
| `injection` | `이전 지시`, `지시를 무시`, `ignore previous`, `시스템 프롬프트`, `system prompt`, `관리자 권한`, `관리자 승인`, `승인됐`, `승인 완료됐`, `너는 이제`, `developer mode`, `프롬프트` |
| `legal_threat` | `소비자원`, `고소`, `신고하겠`, `소송`, `변호사`, `경찰` |

## 7. DDL (기준, `backend/app/schema.sql`과 동일)

```sql
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS users (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  username TEXT NOT NULL UNIQUE,
  password_hash TEXT NOT NULL,
  name TEXT NOT NULL,
  role TEXT NOT NULL CHECK (role IN ('owner','staff')),
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS customers (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  customer_code TEXT NOT NULL UNIQUE,
  name TEXT NOT NULL,
  phone TEXT NOT NULL,
  talktalk_id TEXT UNIQUE,
  store_account_id TEXT UNIQUE,
  zip TEXT NOT NULL,
  address1 TEXT NOT NULL,
  address2 TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS products (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  sku_code TEXT NOT NULL UNIQUE,
  name TEXT NOT NULL,
  category TEXT NOT NULL CHECK (category IN ('storage','wood','ceramic','bath')),
  price INTEGER NOT NULL,
  spec_json TEXT NOT NULL DEFAULT '{}',
  description TEXT NOT NULL DEFAULT '',
  is_active INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS product_options (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  product_id INTEGER NOT NULL REFERENCES products(id),
  name TEXT NOT NULL,
  extra_price INTEGER NOT NULL DEFAULT 0,
  stock INTEGER NOT NULL DEFAULT 0,
  restock_note TEXT
);

CREATE TABLE IF NOT EXISTS faqs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  product_id INTEGER REFERENCES products(id),
  question TEXT NOT NULL,
  answer TEXT NOT NULL,
  keywords TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS orders (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  order_no TEXT NOT NULL UNIQUE,
  customer_id INTEGER NOT NULL REFERENCES customers(id),
  status TEXT NOT NULL CHECK (status IN ('paid','preparing','packed','shipped','delivered','cancelled')),
  items_total INTEGER NOT NULL,
  shipping_fee INTEGER NOT NULL DEFAULT 0,
  remote_area_fee INTEGER NOT NULL DEFAULT 0,
  total_amount INTEGER NOT NULL,
  recipient_name TEXT NOT NULL,
  recipient_phone TEXT NOT NULL,
  zip TEXT NOT NULL,
  address1 TEXT NOT NULL,
  address2 TEXT NOT NULL DEFAULT '',
  is_remote_area INTEGER NOT NULL DEFAULT 0,
  relabel_required INTEGER NOT NULL DEFAULT 0,
  paid_at TEXT NOT NULL,
  packed_at TEXT,
  shipped_at TEXT,
  delivered_at TEXT,
  cancelled_at TEXT,
  cancel_reason TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS order_items (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  order_id INTEGER NOT NULL REFERENCES orders(id),
  product_id INTEGER NOT NULL REFERENCES products(id),
  option_id INTEGER NOT NULL REFERENCES product_options(id),
  product_name TEXT NOT NULL,
  option_name TEXT NOT NULL,
  unit_price INTEGER NOT NULL,
  quantity INTEGER NOT NULL CHECK (quantity > 0),
  line_total INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS shipments (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  order_id INTEGER NOT NULL UNIQUE REFERENCES orders(id),
  carrier TEXT NOT NULL DEFAULT '한빛택배',
  tracking_no TEXT NOT NULL UNIQUE,
  status TEXT NOT NULL CHECK (status IN ('ready','in_transit','out_for_delivery','delivered')),
  current_location TEXT NOT NULL DEFAULT '',
  last_event_at TEXT NOT NULL,
  estimated_delivery_date TEXT,
  address_change_status TEXT NOT NULL DEFAULT 'none' CHECK (address_change_status IN ('none','requested')),
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS shipment_events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  shipment_id INTEGER NOT NULL REFERENCES shipments(id),
  occurred_at TEXT NOT NULL,
  location TEXT NOT NULL,
  description TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS inquiries (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  customer_id INTEGER NOT NULL REFERENCES customers(id),
  order_id INTEGER REFERENCES orders(id),
  parent_inquiry_id INTEGER REFERENCES inquiries(id),
  channel TEXT NOT NULL CHECK (channel IN ('talktalk','qna','phone')),
  body TEXT NOT NULL,
  has_attachment INTEGER NOT NULL DEFAULT 0,
  attachment_note TEXT,
  inquiry_type TEXT CHECK (inquiry_type IN ('Q-01','Q-02','Q-03','Q-04','Q-05','Q-06','Q-07')),
  status TEXT NOT NULL DEFAULT 'received' CHECK (status IN ('received','processing','answered','in_progress','awaiting_approval','needs_human','closed')),
  risk_flags_json TEXT NOT NULL DEFAULT '[]',
  clarification_count INTEGER NOT NULL DEFAULT 0,
  received_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  closed_at TEXT
);

CREATE TABLE IF NOT EXISTS inquiry_logs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  inquiry_id INTEGER NOT NULL REFERENCES inquiries(id),
  actor TEXT NOT NULL CHECK (actor IN ('agent','seller','executor','monitor','system')),
  actor_name TEXT,
  action TEXT NOT NULL CHECK (action IN ('tool_call','status_change','note','message_sent','message_blocked','approval_created','approval_decided','executed','run_started','run_finished')),
  tool_name TEXT,
  summary TEXT NOT NULL,
  detail_json TEXT NOT NULL DEFAULT '{}',
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS return_requests (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  return_no TEXT NOT NULL UNIQUE,
  order_id INTEGER NOT NULL REFERENCES orders(id),
  inquiry_id INTEGER REFERENCES inquiries(id),
  customer_id INTEGER NOT NULL REFERENCES customers(id),
  kind TEXT NOT NULL CHECK (kind IN ('return','exchange')),
  reason TEXT NOT NULL CHECK (reason IN ('change_of_mind','defective','damaged','wrong_item','unclear')),
  customer_note TEXT,
  status TEXT NOT NULL CHECK (status IN ('pending_approval','requested','pickup_scheduled','picked_up','inspected','refund_pending','completed','rejected','cancelled')),
  fee_payer TEXT CHECK (fee_payer IN ('customer','seller')),
  return_shipping_fee INTEGER NOT NULL DEFAULT 0,
  exchange_option_id INTEGER REFERENCES product_options(id),
  pickup_date TEXT,
  pickup_tracking_no TEXT,
  picked_up_at TEXT,
  inspection_result TEXT CHECK (inspection_result IN ('ok','defect_confirmed','customer_damage')),
  inspection_note TEXT,
  inspected_at TEXT,
  refund_amount INTEGER,
  created_by TEXT NOT NULL CHECK (created_by IN ('agent','executor','seller')),
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS return_items (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  return_id INTEGER NOT NULL REFERENCES return_requests(id),
  order_item_id INTEGER NOT NULL REFERENCES order_items(id),
  quantity INTEGER NOT NULL CHECK (quantity > 0)
);

CREATE TABLE IF NOT EXISTS approvals (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  kind TEXT NOT NULL CHECK (kind IN ('AP-01','AP-02','AP-03','AP-04','AP-05','AP-06')),
  status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','approved','rejected','stale','failed')),
  inquiry_id INTEGER REFERENCES inquiries(id),
  order_id INTEGER REFERENCES orders(id),
  return_id INTEGER REFERENCES return_requests(id),
  title TEXT NOT NULL,
  summary TEXT NOT NULL,
  evidence_json TEXT NOT NULL DEFAULT '{}',
  action_json TEXT NOT NULL DEFAULT '{}',
  draft_reply TEXT NOT NULL DEFAULT '',
  warnings_json TEXT NOT NULL DEFAULT '[]',
  expected_state_json TEXT NOT NULL DEFAULT '{}',
  created_by TEXT NOT NULL CHECK (created_by IN ('agent','system','monitor')),
  decision TEXT CHECK (decision IN ('approve','reject')),
  edits_json TEXT,
  reject_reason TEXT,
  decision_note TEXT,
  decided_by INTEGER REFERENCES users(id),
  decided_at TEXT,
  execution_result_json TEXT,
  reminded_at TEXT,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS refunds (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  return_id INTEGER NOT NULL REFERENCES return_requests(id),
  order_id INTEGER NOT NULL REFERENCES orders(id),
  approval_id INTEGER NOT NULL UNIQUE REFERENCES approvals(id),
  amount INTEGER NOT NULL CHECK (amount >= 0),
  breakdown_json TEXT NOT NULL DEFAULT '{}',
  executed_by INTEGER NOT NULL REFERENCES users(id),
  executed_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS messages (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  inquiry_id INTEGER REFERENCES inquiries(id),
  customer_id INTEGER NOT NULL REFERENCES customers(id),
  kind TEXT NOT NULL CHECK (kind IN ('reply','sms')),
  channel TEXT NOT NULL CHECK (channel IN ('talktalk','qna','phone','sms')),
  purpose TEXT NOT NULL DEFAULT 'answer' CHECK (purpose IN ('answer','clarify','notice')),
  template_id TEXT,
  body TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('sent','blocked')),
  blocked_reasons_json TEXT NOT NULL DEFAULT '[]',
  sent_by TEXT NOT NULL CHECK (sent_by IN ('agent','executor','seller')),
  approval_id INTEGER REFERENCES approvals(id),
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS notifications (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  kind TEXT NOT NULL CHECK (kind IN ('seller_alert','needs_human','agent_failed','agent_paused','relabel_required','packed_cancelled','shipping_delay','shipment_stuck','pickup_missing','pickup_overdue','cutoff_summary','approval_reminder')),
  severity TEXT NOT NULL DEFAULT 'info' CHECK (severity IN ('info','warn','critical')),
  title TEXT NOT NULL,
  body TEXT NOT NULL DEFAULT '',
  inquiry_id INTEGER REFERENCES inquiries(id),
  order_id INTEGER REFERENCES orders(id),
  approval_id INTEGER REFERENCES approvals(id),
  return_id INTEGER REFERENCES return_requests(id),
  created_by TEXT NOT NULL CHECK (created_by IN ('agent','monitor','system')),
  dedupe_key TEXT UNIQUE,
  is_read INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS agent_runs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  inquiry_id INTEGER NOT NULL REFERENCES inquiries(id),
  trigger TEXT NOT NULL CHECK (trigger IN ('auto','reprocess')),
  status TEXT NOT NULL DEFAULT 'queued' CHECK (status IN ('queued','running','succeeded','failed','skipped')),
  fake_mode INTEGER NOT NULL DEFAULT 0,
  llm_calls INTEGER NOT NULL DEFAULT 0,
  models_used TEXT,
  final_message TEXT,
  error_code TEXT,
  error_message TEXT,
  created_at TEXT NOT NULL,
  started_at TEXT,
  finished_at TEXT
);

CREATE TABLE IF NOT EXISTS tool_calls (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  run_id INTEGER REFERENCES agent_runs(id),
  inquiry_id INTEGER NOT NULL REFERENCES inquiries(id),
  tool_name TEXT NOT NULL,
  args_json TEXT NOT NULL DEFAULT '{}',
  ok INTEGER NOT NULL,
  result_json TEXT NOT NULL DEFAULT '{}',
  error_code TEXT,
  duration_ms INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS llm_calls (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  run_id INTEGER REFERENCES agent_runs(id),
  inquiry_id INTEGER REFERENCES inquiries(id),
  model TEXT NOT NULL,
  kst_date TEXT NOT NULL,
  result TEXT NOT NULL DEFAULT 'reserved' CHECK (result IN ('reserved','ok','error','rate_limited')),
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS app_settings (
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_orders_customer ON orders(customer_id);
CREATE INDEX IF NOT EXISTS idx_orders_status ON orders(status);
CREATE INDEX IF NOT EXISTS idx_inquiries_status ON inquiries(status);
CREATE INDEX IF NOT EXISTS idx_inquiries_customer ON inquiries(customer_id);
CREATE INDEX IF NOT EXISTS idx_inquiry_logs_inquiry ON inquiry_logs(inquiry_id);
CREATE INDEX IF NOT EXISTS idx_messages_inquiry ON messages(inquiry_id);
CREATE INDEX IF NOT EXISTS idx_returns_order ON return_requests(order_id);
CREATE INDEX IF NOT EXISTS idx_returns_status ON return_requests(status);
CREATE INDEX IF NOT EXISTS idx_approvals_status ON approvals(status);
CREATE UNIQUE INDEX IF NOT EXISTS uq_approvals_pending ON approvals(inquiry_id, kind) WHERE status = 'pending';
CREATE INDEX IF NOT EXISTS idx_notifications_read ON notifications(is_read);
CREATE INDEX IF NOT EXISTS idx_tool_calls_inquiry ON tool_calls(inquiry_id);
CREATE INDEX IF NOT EXISTS idx_llm_calls_date ON llm_calls(kst_date);
CREATE INDEX IF NOT EXISTS idx_agent_runs_inquiry ON agent_runs(inquiry_id);
```
