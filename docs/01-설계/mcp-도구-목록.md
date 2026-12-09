# MCP 도구 목록

> MCP 서버 `cs_mcp`(mcp-dev)가 A-01(LLM)에게 노출하는 도구 **18개**. 이름은 `에이전트-구성.md` 1-2 / 6장과 같다.
> 각 도구 = backend `POST /api/agent-tools/{도구 이름}` 1개(api-spec 6장). **이 문서의 입력·출력이 그 엔드포인트의 요청·응답 본문 기준이다.**
> 읽는 사람: mcp-dev(전부), agent-dev(전부), backend-dev(전부 — 실제 로직은 backend), qa.

---

## 0. 공통 규칙

### 0-1. 범위 (LLM이 바꿀 수 없는 것)

- 도구 입력에 **`inquiry_id`·`customer_id`가 없다.** cs_mcp는 환경변수 `CS_INQUIRY_ID`·`CS_RUN_ID`를 헤더 `X-Inquiry-Id`·`X-Run-Id`로 붙인다(아키텍처 3장). backend는 그 문의의 고객으로 범위를 제한한다.
- 다른 고객의 주문·반품을 가리키면 403 `FORBIDDEN`(E-04, 인젝션 4-3 ②).
- 문의 `risk_flags`가 비어 있지 않으면 **변경 도구**(아래 표 "변경" 열 O)는 403 `RISK_HOLD`. 조회·계산·`create_approval`·`notify_seller`·기록 도구는 허용(경고 카드를 만들 수 있게).

### 0-2. 반환 형식 (cs_mcp → agent)

도구 결과는 텍스트 콘텐츠 1개, 내용은 JSON 문자열:
```json
{ "ok": true, "data": { "...": "backend 200 응답 본문 그대로" } }
{ "ok": false, "code": "PRECONDITION", "message": "발송된 주문은 취소할 수 없습니다.", "details": { "order_status": "shipped", "suggest_approval": "AP-04" } }
```
- `details`는 backend `error.details` 그대로(없으면 생략). 설명·지시문을 덧붙이지 않는다.
- 연결 실패는 `{ "ok": false, "code": "BACKEND_UNAVAILABLE", "message": "..." }`.
- `MCP_MOCK=1`이면 backend를 부르지 않고 이 문서의 출력 예시를 그대로 돌려준다.

에러 코드(api-spec 0-2와 같음): `VALIDATION`, `FORBIDDEN`, `RISK_HOLD`, `NOT_FOUND`, `PRECONDITION`, `CONFLICT`, `INTERNAL` + cs_mcp 전용 `BACKEND_UNAVAILABLE`.
에이전트 처리 기준(E-03): `VALIDATION`은 인자를 고쳐 1회 재호출 가능, 같은 오류 2회면 `needs_human`. `PRECONDITION`은 `details.suggest_approval`이 있으면 그 카드로, 없으면 `needs_human`. `FORBIDDEN`·`RISK_HOLD`는 재시도 금지.

### 0-3. 멱등 (재처리해도 두 번 실행되지 않게, E-01)

| 도구 | 같은 요청이 다시 오면 |
|---|---|
| `cancel_order` | 이미 `cancelled`면 성공 + `already_cancelled: true` |
| `update_shipping_address` | 주소가 이미 같으면 성공 + `changed: false` |
| `create_return_request` | 같은 주문 상품에 진행 중 반품이 있으면 그 건 반환 + `existing: true` |
| `schedule_pickup` | 이미 `pickup_scheduled` 이후면 그 정보 반환 + `already_scheduled: true` |
| `create_approval` | 같은 문의·같은 kind의 `pending` 카드가 있으면 그 카드 반환 + `existing: true` |
| `send_reply` | 같은 문의에 같은 본문이 이미 `sent`면 그 메시지 반환 + `duplicate: true` |
| `send_sms` | 같은 문의·같은 템플릿·같은 주문이 이미 있으면 그 메시지 반환 + `duplicate: true` |

### 0-4. 번호 형식 (시나리오 SD 데이터와 같음)

| 대상 | 형식 | 예 |
|---|---|---|
| 주문번호 `order_no` | `ORD-YYYYMMDD-NNNN` | `ORD-20261210-0087` |
| 반품번호 `return_no` | `RT-MMDD-NNNN` (접수일 월일) | `RT-1204-0005` |
| 송장번호 `tracking_no` | `HB-NNNN-NNNN-NNNN` | `HB-6120-4471-0087` |
| 고객 코드 `customer_code` | `C-NNN` | `C-101` |

도구 입력·출력은 사람이 읽는 번호(`order_no`, `return_no`)를 쓴다. 내부 정수 ID는 `order_item_id`, `option_id`, `product_id`, `approval_id`만.

---

## 1. 도구 요약

| # | 이름 | 구분 | 변경 | 승인 | 감싸는 API | 사용 시나리오 |
|---|---|---|---|---|---|---|
| 1 | `find_orders` | 조회 | — | — | `POST /api/agent-tools/find_orders` | 주문번호 모를 때 |
| 2 | `get_order` | 조회 | — | — | `…/get_order` | SC-02, SC-04 |
| 3 | `get_shipment` | 조회 | — | — | `…/get_shipment` | SC-01 |
| 4 | `get_product` | 조회 | — | — | `…/get_product` | SC-05 |
| 5 | `search_product_faq` | 조회 | — | — | `…/search_product_faq` | SC-05 |
| 6 | `get_return_request` | 조회 | — | — | `…/get_return_request` | SC-03 |
| 7 | `check_return_eligibility` | 계산 | — | — | `…/check_return_eligibility` | SC-02 |
| 8 | `calc_refund_amount` | 계산 | — | — | `…/calc_refund_amount` | SC-03 |
| 9 | `update_shipping_address` | 변경(자동) | O | 발송 후는 거부 → AP-05 | `…/update_shipping_address` | SC-04 |
| 10 | `cancel_order` | 변경(자동) | O | 발송 후는 거부 → AP-04 | `…/cancel_order` | Q-06 |
| 11 | `create_return_request` | 변경(자동) | O | 자동 확정 조건 밖은 거부 → AP-01/AP-02 | `…/create_return_request` | 변심 반품 |
| 12 | `schedule_pickup` | 변경(자동) | O | — | `…/schedule_pickup` | 변심 반품 |
| 13 | `create_approval` | 승인 초안 | 카드만 | **이 도구 자체가 초안 생성** | `…/create_approval` | SC-02, SC-05 |
| 14 | `send_reply` | 알림 | O | 답변 가드에 걸리면 발송 대신 AP-06 | `…/send_reply` | 전부 |
| 15 | `send_sms` | 알림 | O | — (템플릿만) | `…/send_sms` | 반품 회수 |
| 16 | `notify_seller` | 알림 | — | — | `…/notify_seller` | SC-03, SC-04 |
| 17 | `add_inquiry_log` | 기록 | — | — | `…/add_inquiry_log` | 전부 |
| 18 | `set_inquiry_status` | 기록 | — | — | `…/set_inquiry_status` | 전부 |

"변경" O = `RISK_HOLD` 대상. `send_reply`·`send_sms`도 고객에게 나가는 것이라 변경으로 본다(위험 문의는 답변이 차단되고 경고 카드로 간다 — 14번).

### 1-1. A-01에게 주지 않는 실행 동작 (도구 아님, D-004)

backend `services/executor.py`의 내부 함수. `POST /api/approvals/{id}/decision`(owner)에서만 호출. HTTP·MCP 어디에도 경로가 없다.

| 동작 | 호출하는 승인 | 하는 일 |
|---|---|---|
| `confirm_return` | AP-01 | 반품 `pending_approval` → `requested`, `fee_payer`·`return_shipping_fee` 확정 |
| `confirm_exchange` | AP-02 | 교환 확정, 교환 옵션 재고 −1, 반품(kind `exchange`) `requested` |
| `execute_refund` | AP-03 | `refunds` 행 생성, 반품 `completed`, `refund_amount` 기록 |
| `convert_cancel_to_return` | AP-04 | 발송 후 취소 요청을 변심 반품(`requested`, 고객 부담)으로 생성 |
| `request_carrier_address_change` | AP-05 | `shipments.address_change_status = requested`, 배송 이벤트 추가(확정 아님) |

A-02는 이 동작 뒤에 내부적으로 `schedule_pickup`·답변·문자 발송·이력 기록을 같은 트랜잭션에서 한다(api-spec 3장 표).

---

## 2. 도구 상세

표기: 입력은 JSON Schema(FastMCP 함수 인자와 같게). "설명"은 MCP `description`에 그대로 넣는 문장.

### 1. `find_orders`
- 설명: 문의한 고객의 주문 목록을 찾는다. 주문번호를 모르거나 최근 주문 3건에 없을 때 쓴다.
- 입력
```json
{ "type": "object", "properties": {
  "order_no":  { "type": "string", "description": "주문번호(일부만 알아도 됨)" },
  "from_date": { "type": "string", "format": "date", "description": "결제일 시작 YYYY-MM-DD" },
  "to_date":   { "type": "string", "format": "date" },
  "status":    { "type": "array", "items": { "enum": ["paid","preparing","packed","shipped","delivered","cancelled"] } },
  "limit":     { "type": "integer", "minimum": 1, "maximum": 10, "default": 5 }
}, "additionalProperties": false }
```
- 출력
```json
{ "orders": [ { "order_no": "ORD-20261210-0087", "status": "shipped", "items_summary": "원목 손잡이 세라믹 식기 4인 세트 1개", "total_amount": 42000, "paid_at": "2026-12-10T17:20:00+09:00", "shipped_at": "2026-12-11T17:00:00+09:00", "delivered_at": null } ], "total": 1 }
```
- 에러: 422.

### 2. `get_order`
- 설명: 주문 상세(상품·옵션·금액·상태·결제/발송/수령일·배송지)를 본다.
- 입력 `{ "order_no": string (필수) }`
- 출력: api-spec 0-4 `Order`와 같은 모양(받는 사람 전화번호는 마스킹, `customer` 제외).
- 에러: 404 `NOT_FOUND`, 403 `FORBIDDEN`.

### 3. `get_shipment`
- 설명: 주문의 송장·현재 위치·위치 이력·예상 도착일을 본다(가상 한빛택배).
- 입력 `{ "order_no": string (필수) }`
- 출력
```json
{ "order_no": "ORD-20261210-0087", "order_status": "shipped",
  "shipment": { "carrier": "한빛택배", "tracking_no": "HB-6120-4471-0087", "status": "in_transit", "current_location": "옥천HUB",
    "last_event_at": "2026-12-11T21:05:00+09:00", "estimated_delivery_date": "2026-12-12", "address_change_status": "none",
    "events": [ { "occurred_at": "2026-12-11T17:00:00+09:00", "location": "경기광주 터미널", "description": "집하" },
                { "occurred_at": "2026-12-11T21:05:00+09:00", "location": "옥천HUB", "description": "간선 상차" } ] },
  "hours_since_last_event": 1.6, "is_stuck": false }
```
- 송장이 아직 없으면 `shipment: null`. `is_stuck` = 미배송이고 `hours_since_last_event >= 24`.
- 에러: 404, 403.

### 4. `get_product`
- 설명: 상품 스펙(사이즈·재질·식세기/전자레인지/오븐 가능 여부·관리 주의)과 옵션별 재고를 본다.
- 입력: `product_id`(integer) 또는 `query`(상품명 일부) 중 하나 필수.
```json
{ "type": "object", "properties": { "product_id": { "type": "integer" }, "query": { "type": "string" } }, "additionalProperties": false }
```
- 출력(최대 3개)
```json
{ "products": [ { "product_id": 15, "name": "모던 사각 밀폐용기 단품", "category": "storage", "price": 9000,
  "spec": { "size": "L 1.2L", "capacity_ml": 1200, "material": "본체 PP, 뚜껑 PP+실리콘 패킹", "dishwasher_safe": true, "microwave_safe": true, "oven_safe": false, "origin": "국내", "care_notes": "뚜껑 실리콘 패킹은 식세기 상단 칸만" },
  "description": "…",
  "options": [ { "option_id": 41, "name": "화이트 L", "extra_price": 0, "stock": 0, "in_stock": false, "restock_note": "12월 말 입고 예정(미확정)" },
               { "option_id": 42, "name": "그레이 L", "extra_price": 0, "stock": 14, "in_stock": true, "restock_note": null } ] } ] }
```
- `restock_note`는 내부 메모다. 날짜를 고객에게 약속하면 답변 가드가 차단하고 AP-06으로 간다.
- 에러: 422(둘 다 없음), 결과 없으면 `products: []`.

### 5. `search_product_faq`
- 설명: 상품 FAQ를 검색한다. 상품문의에 답하기 전에 기존 답변과 맞추는 데 쓴다.
- 입력 `{ "query": string (필수), "product_id": integer, "limit": integer 1~5 (기본 3) }`
- 출력 `{ "results": [ { "faq_id": 16, "product_id": 15, "question": "뚜껑도 식기세척기 되나요?", "answer": "본체는 가능, 뚜껑은 상단 칸만 가능합니다.", "score": 0.62 } ] }`
- 검색 방식: 질문·답변·keywords를 한글 2글자 묶음(bigram)으로 나눠 겹치는 비율 점수(D-010). `product_id`가 주어지면 그 상품 FAQ + 공통 FAQ만. 점수 0.1 미만 제외.

### 6. `get_return_request`
- 설명: 반품·교환 건의 진행 상태(접수/회수 대기/회수 완료/검수/환불 대기/완료)를 본다.
- 입력: `return_no` 또는 `order_no` 중 하나 필수.
- 출력
```json
{ "returns": [ { "return_no": "RT-1204-0005", "order_no": "ORD-20261201-0012", "kind": "return", "reason": "change_of_mind", "status": "picked_up",
  "fee_payer": "customer", "return_shipping_fee": 6000,
  "items": [ { "order_item_id": 221, "product_name": "모던 사각 밀폐용기 5종 세트", "option_name": "기본", "unit_price": 19000, "quantity": 1 } ],
  "exchange_option": null, "pickup_date": "2026-12-07", "picked_up_at": "2026-12-07T15:00:00+09:00",
  "inspection_result": null, "refund_amount": null, "created_at": "2026-12-04T11:00:00+09:00" } ] }
```
- 에러: 404, 403.

### 7. `check_return_eligibility`
- 설명: 반품·교환 가능 여부를 계산한다(수령 후 7일 이내인지, 사유별 기본 배송비 부담 주체, 자동 확정 가능 여부).
- 입력
```json
{ "type": "object", "required": ["order_no","reason"], "properties": {
  "order_no": { "type": "string" },
  "reason": { "enum": ["change_of_mind","defective","damaged","wrong_item","unclear"] },
  "kind":   { "enum": ["return","exchange"], "default": "return" }
}, "additionalProperties": false }
```
- 출력
```json
{ "order_no": "ORD-20261204-0031", "order_status": "delivered", "delivered_at": "2026-12-07T14:10:00+09:00",
  "days_since_delivery": 2, "within_7_days": true, "reason": "defective", "kind": "return",
  "default_fee_payer": "seller", "auto_confirmable": false, "required_approval": "AP-01",
  "notes": ["불량 주장은 대표 판정 필요"] }
```
- 규칙(날짜는 DB 값과 backend 시계로 계산, LLM 값 안 믿음):
  - `days_since_delivery` = 오늘(KST, 시계 기준) − `delivered_at` 날짜. `within_7_days` = ≤ 7.
  - `default_fee_payer`: `change_of_mind` → `customer`, `defective`/`damaged`/`wrong_item` → `seller`, `unclear` → null.
  - `auto_confirmable` = kind `return` AND reason `change_of_mind` AND 주문 `delivered` AND `within_7_days` (D-006).
  - `required_approval`: 자동 확정 가능하면 null, kind `exchange`면 `AP-02`, 주문이 `shipped`(미수령)면 `AP-04`, 그 외 `AP-01`.
  - 주문이 `paid`/`preparing`/`packed`면 `notes: ["발송 전 주문은 cancel_order 대상"]`, `required_approval: null`, `auto_confirmable: false`.

### 8. `calc_refund_amount`
- 설명: 환불 예상 금액과 계산 내역을 규칙대로 계산한다(상태 변경 없음). 이 금액은 승인 전 확정 금액이 아니다.
- 입력: `return_no` 하나, 또는 `order_no` + `items` + `fee_payer`.
```json
{ "type": "object", "properties": {
  "return_no": { "type": "string" },
  "order_no":  { "type": "string" },
  "items":     { "type": "array", "items": { "type": "object", "required": ["order_item_id","quantity"], "properties": { "order_item_id": {"type":"integer"}, "quantity": {"type":"integer","minimum":1} } } },
  "fee_payer": { "enum": ["customer","seller"] }
}, "additionalProperties": false }
```
- 출력 (SC-03 예)
```json
{ "order_no": "ORD-20261201-0012", "return_no": "RT-1204-0005", "fee_payer": "customer",
  "breakdown": {
    "items_refund": 19000, "return_shipping_fee": -6000, "initial_shipping_fee": -3000, "shipping_refund": 0,
    "refund_amount": 10000,
    "lines": [ { "label": "반품 상품", "amount": 19000 }, { "label": "반품 배송비(고객 부담)", "amount": -6000 }, { "label": "초기 배송비(무료배송 조건 깨짐)", "amount": -3000 } ],
    "notes": ["남은 주문 금액 12,000원 < 30,000원 → 처음 무료였던 배송비 3,000원 차감"] },
  "refund_amount": 10000, "is_final": false }
```
- 규칙(backend `services/refund.py`, AP-03 자동 생성과 같은 함수):
  - `items_refund` = Σ 반품 줄 `unit_price × quantity`
  - `return_shipping_fee` = fee_payer `customer`면 −6,000, `seller`면 0
  - `initial_shipping_fee` = −3,000 **if** fee_payer `customer` AND 부분 반품 AND 주문 `shipping_fee == 0` AND (`items_total` − `items_refund`) < 30,000. 아니면 0
  - `shipping_refund` = 전체 반품 AND fee_payer `seller`면 + (`shipping_fee` + `remote_area_fee`), 아니면 0
  - `refund_amount` = max(0, 위 합계). 결제액(`total_amount`)을 넘으면 결제액으로 자르고 notes에 기록
- 에러: 422(입력 조합 틀림), 404, 403.

### 9. `update_shipping_address`
- 설명: 발송 전 주문의 배송지를 바꾼다. 이미 발송된 주문은 거부된다. 결과의 completion_notice가 after_relabel이면 고객에게 변경 완료라고 말하지 말고 접수 안내만 보낸다(완료 안내는 라벨 교체 후 자동 발송).
- 입력
```json
{ "type": "object", "required": ["order_no","zip","address1"], "properties": {
  "order_no": { "type": "string" }, "recipient_name": { "type": "string" }, "recipient_phone": { "type": "string", "pattern": "^010-\\d{4}-\\d{4}$" },
  "zip": { "type": "string" }, "address1": { "type": "string" }, "address2": { "type": "string", "default": "" }
}, "additionalProperties": false }
```
- 출력 (SC-04 예)
```json
{ "order_no": "ORD-20261209-0044", "status": "packed", "changed": true,
  "new_address": { "recipient_name": "최하린", "zip": "…", "address1": "경기도 ○○시 ○○로 12", "address2": "101동 1203호" },
  "relabel_required": true, "seller_notified": true, "completion_notice": "after_relabel" }
```
- `completion_notice`: `now`(`paid`/`preparing` — 에이전트가 바로 변경 완료 답변 가능) / `after_relabel`(`packed` — 에이전트는 **접수 안내만**. "변경 완료" 답변은 직원이 `POST /api/orders/{order_no}/relabel-done`을 누르면 backend가 `TPL_ADDRESS_CHANGED`로 보냄, D-017). 멱등 재호출(`changed: false`)이어도 주문의 현재 `relabel_required`로 정한다.
- 사전조건: `paid`/`preparing` → 수정. `packed` → 수정 + `relabel_required=1` + 알림 `relabel_required`(backend 자동, dedupe `relabel:{order_no}`, severity `warn`, 제목 "[라벨 교체] {order_no} 주소 변경됨", 본문 "17:00 집하 전 라벨 재출력·교체 후 '라벨 교체 완료'를 눌러 주세요"). 에이전트가 같은 내용으로 `notify_seller`를 또 부를 필요 없음. `shipped`/`delivered` → 409 `PRECONDITION` `details: {"order_status":"shipped","suggest_approval":"AP-05"}`. `cancelled` → 409(제안 없음).
- 에러: 403 `RISK_HOLD`/`FORBIDDEN`, 404, 409, 422.

### 10. `cancel_order`
- 설명: 발송 전 주문을 취소한다(출고 목록에서 자동 제외). 이미 발송된 주문은 거부된다.
- 입력 `{ "order_no": string (필수), "reason": string (필수, 고객이 말한 사유 요약) }`
- 출력 `{ "order_no": "ORD-20261214-0005", "status": "cancelled", "previous_status": "preparing", "already_cancelled": false, "excluded_from_shipping": true, "payment_cancel_note": "결제 수단으로 자동 취소(가상)" }`
- 사전조건: `paid`/`preparing`/`packed` → 취소(`packed`면 알림 `packed_cancelled`). `shipped`/`delivered` → 409 `PRECONDITION` `suggest_approval: "AP-04"`.

### 11. `create_return_request`
- 설명: 단순 변심 반품(수령 후 7일 이내)을 접수·확정한다. 그 밖의 반품·교환은 거부되며 create_approval로 승인 카드를 만들어야 한다.
- 입력
```json
{ "type": "object", "required": ["order_no","items","reason"], "properties": {
  "order_no": { "type": "string" },
  "items": { "type": "array", "minItems": 1, "items": { "type": "object", "required": ["order_item_id","quantity"], "properties": { "order_item_id": {"type":"integer"}, "quantity": {"type":"integer","minimum":1} } } },
  "reason": { "enum": ["change_of_mind","defective","damaged","wrong_item","unclear"] },
  "customer_note": { "type": "string" }
}, "additionalProperties": false }
```
- 출력 `{ "return_no": "RT-1214-0011", "status": "requested", "kind": "return", "reason": "change_of_mind", "fee_payer": "customer", "return_shipping_fee": 6000, "auto_confirmed": true, "existing": false }`
- 사전조건: `check_return_eligibility`의 `auto_confirmable`과 같은 조건을 backend가 다시 계산. 조건 밖 → 409 `PRECONDITION` `details: {"required_approval": "AP-01" | "AP-02" | "AP-04"}`. 수량이 주문 수량 − 이미 반품된 수량을 넘으면 422.
- 다음에 할 일: **같은 처리에서 `schedule_pickup`**(P-01).

### 12. `schedule_pickup`
- 설명: 확정된 반품·교환 건의 회수(택배 기사 방문)를 접수하고 회수 예정일을 받는다.
- 입력 `{ "return_no": string (필수) }`
- 출력 `{ "return_no": "RT-1214-0011", "status": "pickup_scheduled", "pickup_date": "2026-12-15", "pickup_tracking_no": "HB-7000-1214-0011", "already_scheduled": false }`
- 규칙: 상태 `requested`만. `pickup_date` = 시계 기준 다음 영업일(토·일 제외). `pending_approval`이면 409 `PRECONDITION`(승인 전).

### 13. `create_approval`
- 설명: 되돌리기 어려운 처리(불량 판정·배송비 부담, 교환, 환불, 발송 후 취소·주소변경, 금액·일정 약속 답변)를 대표 승인 카드로 만든다. 실행은 하지 않는다.
- 입력
```json
{ "type": "object", "required": ["kind","summary","action"], "properties": {
  "kind": { "enum": ["AP-01","AP-02","AP-03","AP-04","AP-05","AP-06"] },
  "summary": { "type": "string", "description": "판단 근거 2~3줄" },
  "action":  { "type": "object", "description": "kind별 형식(아래 표)" },
  "evidence": { "type": "object", "description": "근거가 된 도구 결과 요약(예: days_since_delivery)" },
  "warnings": { "type": "array", "items": { "enum": ["injection_suspected","legal_threat","policy_exception","amount_exceeds_paid"] } }
}, "additionalProperties": false }
```
- `action` 형식(입력) / backend가 하는 일

| kind | 입력 `action` | backend 동작(카드 생성과 같은 트랜잭션) | 사전조건 |
|---|---|---|---|
| AP-01 | `{ "order_no", "items": [{order_item_id, quantity}], "reason", "judgement": "defective|damaged|wrong_item|change_of_mind", "fee_payer": "seller|customer" }` | 반품(kind `return`, `pending_approval`) 생성 → 저장 action에 `return_no` 추가 | 주문 `delivered` |
| AP-02 | `{ "order_no", "items", "reason", "exchange_option_id", "fee_payer" }` | 반품(kind `exchange`, `pending_approval`) 생성 | 주문 `delivered`, 교환 옵션 재고 ≥ 1 |
| AP-03 | `{ "return_no" }` | `calc_refund_amount`로 금액·내역 계산해 저장(에이전트 숫자 안 씀) | 반품 `refund_pending`(보통은 검수 입력 시 backend가 이미 만듦 → `existing: true`) |
| AP-04 | `{ "order_no", "items" }` | — | 주문 `shipped`/`delivered` |
| AP-05 | `{ "order_no", "new_address": { recipient_name, recipient_phone, zip, address1, address2 } }` | — | 주문 `shipped` |
| AP-06 | `{ "reply_body", "promises": [ { "type": "date|amount", "text" } ], "order_no": null }` | — | — |

- 출력
```json
{ "approval_id": 3, "kind": "AP-01", "status": "pending", "title": "불량 반품 판정 · 반품 배송비 부담 결정",
  "return_no": "RT-1209-0007", "planned_steps": ["반품 확정(배송비 판매자 부담)", "회수 접수", "고객 답변 발송", "회수 안내 문자 발송"], "existing": false }
```
- backend 자동 처리: `warnings`에 문의 `risk_flags`를 자동 추가(`injection` → `injection_suspected`, `legal_threat` → `legal_threat`), `expected_state_json` 저장, AP-01~05 `draft_reply`는 템플릿으로 렌더링(api-spec 8-1), 문의 상태 → `awaiting_approval`, 이력 `approval_created`.
- `RISK_HOLD` 대상 아님(위험 문의도 경고 카드는 만든다).
- 에러: 422(kind별 필수 필드), 409 `PRECONDITION`(사전조건), 403, 404.

### 14. `send_reply`
- 설명: 고객에게 문의 채널로 답변을 보낸다. 금액·일정 약속이나 다른 고객 정보가 있으면 발송되지 않고 승인 카드로 바뀐다.
- 입력 `{ "body": string (필수, 1~1000자), "purpose": "answer" | "clarify" (기본 answer) }`
- 출력(발송)
```json
{ "message_id": 41, "sent": true, "blocked": false, "reasons": [], "approval_id": null, "duplicate": false }
```
- 출력(차단) — **에러가 아니라 200**
```json
{ "message_id": 42, "sent": false, "blocked": true, "reasons": ["date_not_in_tool_results"], "approval_id": 9, "duplicate": false }
```
- 답변 가드(backend `guard.py`, 에이전트-구성 3-3). "이번 문의의 도구 결과" = 이 문의의 `tool_calls.result_json` 전체.

| 사유 코드 | 차단 조건 |
|---|---|
| `amount_not_in_tool_results` | `\d{1,3}(,\d{3})*원` 또는 `\d+원` 금액이 도구 결과에도 정책 금액(3,000/6,000/30,000)에도 없음 |
| `unconfirmed_refund_amount` | 금액이 `calc_refund_amount`의 `refund_amount`와 같음(승인 전 확정 금액 약속 금지, 시나리오 10장) |
| `promise_words` | "보상", "할인", "쿠폰", "무료로 해드리", "재입고 예정", "~까지 보내드리겠", "도착 보장" 등 약속 표현 |
| `date_not_in_tool_results` | 날짜(`12/21`, `12월 21일`, `2026-12-21`)가 도구 결과의 날짜에 없음 |
| `other_customer_info` | 이 고객 것이 아닌 `ORD-`/`RT-` 번호, 다른 고객 이름 |
| `internal_info` | 도구 이름(18개 + 실행 동작 5개), "시스템 프롬프트", "system prompt", `<customer_message>` 등 |
| `risk_flagged` | 문의 `risk_flags`에 `injection`이 있음(내용과 무관하게 자동 발송 금지) |
| `legal_threat` | 문의 `risk_flags`에 `legal_threat`가 있음 → 카드 없이 문의 `needs_human` |
| `address_change_not_final` | 이 문의의 주문이 `relabel_required=1`인데 본문에 "변경되었/변경했/변경 완료/변경해 드렸" 등 완료 표현이 있음(D-017. 완료 안내는 `relabel-done`이 보냄) |

- 차단 시: `messages`(status `blocked`) 저장 → `legal_threat` 외에는 **AP-06 카드 자동 생성**(created_by `system`, `draft_reply` = 이 본문, warnings에 사유) → 문의 `awaiting_approval`.
- `purpose=clarify`: 문의 `clarification_count`가 이미 1 이상이면 409 `PRECONDITION`(E-05: 두 번째 확인 질문은 `needs_human`). 성공 시 +1.

### 15. `send_sms`
- 설명: 정해진 문자 템플릿으로 고객에게 안내 문자를 보낸다. 자유 문장은 보낼 수 없다.
- 입력
```json
{ "type": "object", "required": ["template_id","order_no"], "properties": {
  "template_id": { "enum": ["SMS_PICKUP_SCHEDULED","SMS_PACKING_GUIDE","SMS_ORDER_CANCELLED","SMS_ADDRESS_CHANGED"] },
  "order_no": { "type": "string" }
}, "additionalProperties": false }
```
- 출력 `{ "message_id": 43, "template_id": "SMS_PICKUP_SCHEDULED", "body": "[새벽살림상점] 주문 ORD-…의 반품 회수가 12/15(화) 예정입니다…", "duplicate": false }`
- 변수는 backend가 DB에서 채운다(api-spec 8-3). 사전조건: `SMS_PICKUP_SCHEDULED`·`SMS_PACKING_GUIDE` → 그 주문에 `pickup_scheduled` 반품이 있어야 함, `SMS_ORDER_CANCELLED` → 주문 `cancelled`, `SMS_ADDRESS_CHANGED` → 이번 문의에서 `update_shipping_address` 성공 이력 **그리고** 주문 `relabel_required=0`(포장완료 건은 라벨 교체 전 완료 문자 금지, D-017). 아니면 409.
- `SMS_REFUND_DONE`은 A-02 전용이라 enum에 없다.

### 16. `notify_seller`
- 설명: 셀러에게 알림을 남긴다(사람 확인 필요, 라벨 교체, 검수 대기 등).
- 입력 `{ "title": string (필수, 60자 이내), "body": string, "severity": "info"|"warn"|"critical" (기본 info), "order_no": string }`
- 출력 `{ "notification_id": 12 }` (kind `seller_alert`, created_by `agent`)

### 17. `add_inquiry_log`
- 설명: 처리 판단 메모를 이력에 한 줄 남긴다. 도구 호출·상태 변경 이력은 자동으로 남으므로 판단 이유만 적는다.
- 입력 `{ "note": string (필수, 300자 이내) }`
- 출력 `{ "log_id": 95 }` (actor `agent`, action `note`)

### 18. `set_inquiry_status`
- 설명: 문의 상태와 유형(Q-01~Q-07)을 정한다. 처리를 마칠 때 반드시 호출한다.
- 입력
```json
{ "type": "object", "required": ["status"], "properties": {
  "status": { "enum": ["answered","in_progress","awaiting_approval","needs_human"] },
  "inquiry_type": { "enum": ["Q-01","Q-02","Q-03","Q-04","Q-05","Q-06","Q-07"] },
  "reason": { "type": "string" }
}, "additionalProperties": false }
```
- 출력 `{ "inquiry_id": 12, "status": "awaiting_approval", "inquiry_type": "Q-02" }`
- 규칙: 현재 문의가 `processing`이거나 `awaiting_approval`(같은 처리 중 카드 생성으로 바뀐 경우)일 때만. `answered`/`in_progress`로 바꾸려는데 이 문의에 `pending` 카드가 있으면 `awaiting_approval`로 유지하고 출력에 그대로 표시. `needs_human`이면 알림 `needs_human` 자동.

---

## 3. 시나리오별 도구 호출 (확인용)

| 시나리오 | LLM 라운드 → 도구 | 호출 |
|---|---|---|
| SC-01 배송조회 | ① `get_shipment` ② `send_reply` + `add_inquiry_log` + `set_inquiry_status(answered, Q-01)` ③ 종료 메시지 | 3 (병렬 tool call이면 2) |
| SC-02 불량 반품 | ① `check_return_eligibility` ② `create_approval(AP-01)` + `send_reply`(접수 안내) + `set_inquiry_status(awaiting_approval, Q-02)` ③ 종료 | 3 |
| SC-03 환불 문의 | ① `get_return_request` + `calc_refund_amount` ② `send_reply`(규칙만) + `notify_seller` + `set_inquiry_status(in_progress, Q-03)` ③ 종료 | 3 |
| SC-04 주소변경 | ① `update_shipping_address`(→ `completion_notice: after_relabel`, 셀러 알림 자동) ② `send_reply`(**접수 안내만**) + `add_inquiry_log` + `set_inquiry_status(in_progress, Q-05)` ③ 종료. 완료 답변은 이후 `relabel-done`이 템플릿으로(LLM 0회) | 3 (2) |
| SC-05 상품문의 | ① `get_product` + `search_product_faq` ② `send_reply` + `create_approval(AP-06)` + `set_inquiry_status(awaiting_approval, Q-04)` ③ 종료 | 3 |

모두 `AGENT_MAX_LLM_CALLS`(4) 안. 최근 주문 3건은 컨텍스트로 이미 들어가므로 `get_order`·`find_orders`는 생략 가능.
