# API 명세

> backend `http://localhost:8000` (FastAPI). agent 서비스 `http://localhost:8200`은 7장.
> 테이블·필드·상태값 이름은 `db-스키마.md`, 도구 입력·출력은 `mcp-도구-목록.md`와 같다.
> 읽는 범위: frontend-dev 0~4장·8장 / backend-dev 전부 / agent-dev 0·5·7장 / mcp-dev 0·6장 / qa 전부.

---

## 0. 공통

### 0-1. 인증 3종

| 종류 | 헤더 | 쓰는 경로 | 누가 |
|---|---|---|---|
| 셀러 | `Authorization: Bearer <JWT>` | `/api/*` (아래 두 종류 제외) | frontend |
| 서비스 | `X-Service-Token: <SERVICE_TOKEN>` | `/api/internal/*` | agent |
| 서비스 + 문의 범위 | `X-Service-Token`, `X-Inquiry-Id: <문의 ID>`, `X-Run-Id: <run ID, 선택>` | `/api/agent-tools/*` | cs_mcp |
| 없음 | — | `POST /api/auth/login`, `GET /api/health` | |

- JWT: HS256, 키 `JWT_SECRET`, 만료 12시간, payload `{"sub": "<user_id>", "username": "owner", "role": "owner"}`.
- 셀러 토큰으로 `/api/internal/*`, `/api/agent-tools/*`를 부르면 401. 서비스 토큰으로 셀러 API를 부르면 401. (에이전트가 승인 권한을 갖지 못하게, D-004)

### 0-2. 에러 형식 (모든 경로 공통)

```json
{ "error": { "code": "PRECONDITION", "message": "발송된 주문은 취소할 수 없습니다.", "details": { "order_status": "shipped" } } }
```

| HTTP | code | 뜻 |
|---|---|---|
| 401 | `UNAUTHORIZED` | 토큰 없음·만료·종류 틀림 |
| 403 | `FORBIDDEN` | 권한 없음(staff가 승인 결정), **문의 고객의 것이 아닌 주문·반품 접근** |
| 403 | `RISK_HOLD` | 위험 플래그(`injection`, `legal_threat`)가 있는 문의에서 변경 도구 호출 |
| 404 | `NOT_FOUND` | 대상 없음 |
| 409 | `PRECONDITION` | 상태 사전조건 위반(발송 후 취소 등, E-04) |
| 409 | `ALREADY_DECIDED` | 이미 결정된 승인 카드 |
| 409 | `STATE_CHANGED` | 승인 시 재검증 실패(E-06). 카드는 `stale` |
| 409 | `CONFLICT` | 처리 중인 문의 재처리 등 |
| 422 | `VALIDATION` | 입력 형식 오류(FastAPI 기본 422도 이 형식으로 변환, `details.fields`에 필드별 메시지) |
| 503 | `AGENT_UNAVAILABLE` | agent 서비스 연결 실패 |
| 500 | `INTERNAL` | 그 외 |

### 0-3. 형식 규칙

- 시각: KST ISO 8601 `2026-12-14T10:00:00+09:00`. 날짜: `2026-12-14`. 금액: 원 단위 정수.
- 목록: `?page=1&size=20`(size 최대 100) → `{"items": [...], "total": 57, "page": 1, "size": 20}`.
- 필터 값 여러 개는 쉼표: `?status=received,needs_human`.
- 성공 응답은 래퍼 없이 리소스 JSON 그대로. (MCP만 `{ok, data}`로 감쌈 — 6장)
- 고객 이름은 승인 카드·목록에서 마스킹(`김*늘`), 문의 상세·주문 상세에서는 전체 이름. 전화번호는 화면 응답에서 항상 마스킹(`010-0000-**12`).

### 0-4. 공통 객체

`InquirySummary` (목록)
```json
{
  "id": 12, "channel": "talktalk", "status": "awaiting_approval", "inquiry_type": "Q-02",
  "customer": { "id": 7, "name": "김하늘" },
  "order_no": "ORD-20261211-0007",
  "body_preview": "도마가 받자마자 갈라져 있어요. 교환 말고 반품…",
  "has_attachment": true, "risk_flags": [],
  "pending_approval_count": 1,
  "received_at": "2026-12-14T09:12:00+09:00", "updated_at": "2026-12-14T09:12:20+09:00"
}
```

`Inquiry` (상세) = `InquirySummary` + `"body"`, `"attachment_note"`, `"parent_inquiry_id"`, `"clarification_count"`, `"closed_at"` (`body_preview` 없음).

`Order`
```json
{
  "order_no": "ORD-20261211-0007", "status": "delivered",
  "customer": { "id": 7, "name": "김하늘" },
  "items": [
    { "order_item_id": 301, "product_id": 5, "option_id": 14, "product_name": "원목 통도마", "option_name": "월넛 / 대", "unit_price": 28000, "quantity": 1, "line_total": 28000 }
  ],
  "items_total": 28000, "shipping_fee": 3000, "remote_area_fee": 0, "total_amount": 31000,
  "recipient": { "name": "김하늘", "phone": "010-0000-**12", "zip": "04524", "address1": "서울 중구 가상로 12", "address2": "101호" },
  "is_remote_area": false, "relabel_required": false,
  "paid_at": "2026-12-09T14:02:00+09:00", "packed_at": "2026-12-09T15:10:00+09:00",
  "shipped_at": "2026-12-09T17:00:00+09:00", "delivered_at": "2026-12-11T13:40:00+09:00", "cancelled_at": null,
  "shipment": { "...": "Shipment" }
}
```

`Shipment`
```json
{
  "carrier": "한빛택배", "tracking_no": "HB-6120-4471-0031", "status": "delivered",
  "current_location": "서울중구 대리점", "last_event_at": "2026-12-11T13:40:00+09:00",
  "estimated_delivery_date": "2026-12-11", "address_change_status": "none",
  "events": [ { "occurred_at": "2026-12-09T17:00:00+09:00", "location": "경기광주 터미널", "description": "집하" } ]
}
```

`Return`
```json
{
  "id": 5, "return_no": "RT-1209-0007", "order_no": "ORD-20261211-0007", "inquiry_id": 12, "kind": "return", "reason": "defective",
  "status": "pending_approval", "fee_payer": null, "return_shipping_fee": 0,
  "items": [ { "order_item_id": 301, "product_name": "원목 통도마", "option_name": "월넛 / 대", "unit_price": 28000, "quantity": 1 } ],
  "exchange_option": null,
  "pickup_date": null, "pickup_tracking_no": null, "picked_up_at": null,
  "inspection_result": null, "inspection_note": null, "inspected_at": null, "refund_amount": null,
  "created_by": "agent", "created_at": "2026-12-14T09:12:15+09:00", "updated_at": "2026-12-14T09:12:15+09:00"
}
```

`Approval` (상세)
```json
{
  "id": 3, "kind": "AP-01", "status": "pending",
  "title": "불량 반품 판정 · 반품 배송비 부담 결정",
  "summary": "수령 후 3일, 7일 이내. 고객이 '받자마자 갈라짐' 사진 첨부. 불량으로 보이며 기본 부담은 판매자.",
  "inquiry": { "id": 12, "channel": "talktalk", "body": "(원문 그대로)", "received_at": "2026-12-14T09:12:00+09:00", "has_attachment": true, "attachment_note": "도마 모서리 갈라짐 사진" },
  "customer": { "id": 7, "name": "김*늘" },
  "order": { "order_no": "ORD-20261211-0007", "status": "delivered", "items": [], "total_amount": 31000, "paid_at": "...", "shipped_at": "...", "delivered_at": "..." },
  "return": { "...": "Return 또는 null" },
  "evidence": { "days_since_delivery": 3, "within_7_days": true, "reason": "defective", "default_fee_payer": "seller" },
  "action": { "return_no": "RT-1209-0007", "order_no": "ORD-20261211-0007", "items": [ { "order_item_id": 301, "quantity": 1 } ], "reason": "defective", "judgement": "defective", "fee_payer": "seller" },
  "planned_steps": ["반품 RT-1209-0007 확정(배송비 판매자 부담)", "회수 접수", "고객 답변 발송(TPL_RETURN_CONFIRMED)", "문자 발송(SMS_PICKUP_SCHEDULED)"],
  "draft_reply": "김하늘님, 주문 ORD-20261211-0007 반품 접수가 완료되었습니다. …",
  "warnings": [],
  "editable_fields": ["fee_payer", "judgement", "reply_body"],
  "reject_reasons": [ { "code": "photo_request", "label": "사진 재요청", "template_id": "TPL_REJECT_PHOTO_REQUEST" } ],
  "created_by": "agent", "created_at": "2026-12-14T09:12:20+09:00", "waiting_minutes": 35,
  "decision": null, "edits": null, "reject_reason": null, "decision_note": null,
  "decided_by": null, "decided_at": null, "execution_result": null
}
```
`ApprovalSummary`(목록) = `id, kind, status, title, inquiry_id, order_no, customer{id,name(마스킹)}, warnings, created_by, created_at, waiting_minutes`.

`Message`
```json
{ "id": 40, "kind": "reply", "channel": "talktalk", "purpose": "answer", "template_id": null, "body": "…", "status": "sent", "blocked_reasons": [], "sent_by": "agent", "approval_id": null, "created_at": "…" }
```

`Log`
```json
{ "id": 90, "actor": "agent", "actor_name": null, "action": "tool_call", "tool_name": "cancel_order", "summary": "주문 ORD-20261212-0003 취소", "detail": {}, "created_at": "…" }
```

`AgentRun`
```json
{ "id": 31, "trigger": "auto", "status": "succeeded", "fake_mode": true, "llm_calls": 3, "models_used": ["fake"], "final_message": "반품 접수와 회수 접수를 마쳤습니다.", "error_code": null, "error_message": null, "created_at": "…", "started_at": "…", "finished_at": "…" }
```

`ToolCall`
```json
{ "id": 120, "run_id": 31, "tool_name": "check_return_eligibility", "args": { "order_no": "ORD-20261211-0007", "reason": "defective" }, "ok": true, "result": { "within_7_days": true }, "error_code": null, "duration_ms": 12, "created_at": "…" }
```

`Notification`
```json
{ "id": 8, "kind": "shipment_stuck", "severity": "warn", "title": "택배 정체 30시간", "body": "주문 ORD-20261210-0021 옥천 HUB에서 30시간 변화 없음", "inquiry_id": null, "order_no": "ORD-20261210-0021", "approval_id": 6, "return_id": null, "created_by": "monitor", "is_read": false, "created_at": "…" }
```

---

## 1. 인증

### `POST /api/auth/login` (인증 없음)
```json
// 요청
{ "username": "owner", "password": "(.env SEED_PASSWORD)" }
// 200
{ "token": "eyJ...", "user": { "id": 1, "username": "owner", "name": "한서윤", "role": "owner" } }
```
에러: 401 `UNAUTHORIZED`(아이디·비밀번호 불일치, 어느 쪽이 틀렸는지 말하지 않음), 422.

### `GET /api/auth/me` (셀러)
200 `{ "id": 1, "username": "owner", "name": "한서윤", "role": "owner" }`

---

## 2. 문의·고객

### `GET /api/inquiries` (셀러)
쿼리: `status`, `inquiry_type`, `channel`, `q`(본문·고객명·주문번호), `has_pending_approval`(0/1), `page`, `size`. 정렬: `received_at` 내림차순.
200 `{ "items": [InquirySummary], "total": 15, "page": 1, "size": 20 }`

### `POST /api/inquiries` (셀러) — 가상 고객 문의 등록(데모용 시뮬레이터)
```json
// 요청
{ "customer_id": 7, "channel": "talktalk", "body": "도마가 받자마자 갈라져 있어요. 반품하고 싶어요.",
  "has_attachment": true, "attachment_note": "도마 모서리 갈라짐 사진", "parent_inquiry_id": null, "auto_process": true }
// 201
{ "inquiry": Inquiry, "run": { "id": 31, "status": "queued" }, "agent_error": null }
```
- `received_at`은 가상 시계(4-1) 값. backend 동작: 위험 탐지(db-스키마 6장) → `risk_flags_json` 저장 → `auto_process=true`면 `agent_runs`(trigger `auto`, `queued`) 생성 후 `POST {AGENT_URL}/runs`.
- agent 연결 실패: 여전히 201, `"run": {"id": 31, "status": "failed"}`, `"agent_error": "AGENT_UNAVAILABLE"`, 문의는 `received`.
- 에러: 404(고객 없음), 422.

### `GET /api/inquiries/{id}` (셀러) — 문의 상세 = "에이전트 처리 결과" 화면 한 번에
```json
{
  "inquiry": Inquiry,
  "customer": { "id": 7, "name": "김하늘", "phone": "010-0000-**12", "talktalk_id": "tt_a1b2" },
  "order": Order,                       // 특정된 주문 없으면 null
  "runs": [AgentRun],                   // 최신순
  "tool_calls": [ToolCall],             // 최신 run 것만, 호출순
  "messages": [Message],                // 시간순
  "logs": [Log],                        // 시간순
  "approvals": [ApprovalSummary],
  "returns": [Return]
}
```

### `PATCH /api/inquiries/{id}` (셀러)
```json
// 요청 (모두 선택)
{ "status": "closed", "inquiry_type": "Q-07", "note": "전화로 처리함" }
// 200
Inquiry
```
- 셀러는 모든 상태로 바꿀 수 있다. `note`는 `inquiry_logs`(actor `seller`, action `note`).
- 에러: 409 `CONFLICT`(문의가 `processing`일 때).

### `POST /api/inquiries/{id}/replies` (셀러) — 사람이 직접 답변
```json
// 요청
{ "body": "확인해 보니 …", "set_status": "answered" }
// 201
Message   // sent_by "seller", 답변 가드 적용 안 함(사람이 쓴 문장)
```

### `POST /api/inquiries/{id}/reprocess` (셀러) — "에이전트 재처리" 버튼
202 `{ "run": { "id": 32, "status": "queued" } }`
- 문의를 `received`로 되돌리고 run(trigger `reprocess`) 생성 → agent 호출. 이미 실행된 변경 도구는 도구 쪽 멱등 규칙으로 중복 실행되지 않음(mcp-도구-목록 0-3).
- 에러: 409 `CONFLICT`(`processing` 중 또는 `queued`/`running` run 있음), 503 `AGENT_UNAVAILABLE`.

### `GET /api/customers` (셀러) — 시뮬레이터용 고객 선택
쿼리: `q`. 200 `{ "items": [ { "id": 7, "customer_code": "C-102", "name": "이수아", "phone": "010-0000-**12", "talktalk_id": "tt_c102", "store_account_id": null, "order_count": 1 } ] }` (페이지 없음, 최대 100)

---

## 3. 승인 카드 (A-02)

### `GET /api/approvals` (셀러)
쿼리: `status`(기본 `pending`), `kind`, `page`, `size`. 정렬: `created_at` 오름차순(오래 기다린 것 먼저).
200 `{ "items": [ApprovalSummary], "total": 3, "page": 1, "size": 20 }`

### `GET /api/approvals/{id}` (셀러)
200 `Approval` (0-4)

### `POST /api/approvals/{id}/decision` (셀러, **owner만**)
```json
// 승인
{ "decision": "approve", "note": "" }
// 수정 후 승인
{ "decision": "approve", "edits": { "fee_payer": "customer", "reply_body": "…" }, "note": "사진상 사용 흔적" }
// 반려
{ "decision": "reject", "reject_reason": "photo_request", "note": "", "reply_body": null }
```
200
```json
{
  "approval": Approval,                       // status approved / rejected
  "inquiry": { "id": 12, "status": "in_progress" },
  "execution_result": {
    "steps": [
      { "action": "confirm_return", "ok": true, "detail": { "return_no": "RT-1209-0007", "fee_payer": "seller" } },
      { "action": "schedule_pickup", "ok": true, "detail": { "pickup_date": "2026-12-15" } },
      { "action": "send_reply", "ok": true, "detail": { "message_id": 41, "template_id": "TPL_RETURN_CONFIRMED" } },
      { "action": "send_sms", "ok": true, "detail": { "message_id": 42, "template_id": "SMS_PICKUP_SCHEDULED" } }
    ]
  }
}
```

처리 순서(backend `executor.py`, 한 트랜잭션):
1. `status != pending` → 409 `ALREADY_DECIDED`.
2. 사용자 role이 `owner`가 아니면 403.
3. `edits` 검증(아래 표). 실패 422.
4. 승인이면 `expected_state_json`과 현재 주문·반품 상태 비교 → 다르면 카드 `stale`, 경고 `state_changed`, 409 `STATE_CHANGED`(실행 안 함, E-06).
5. 실행 동작(아래 표) → 고객 안내(`edits.reply_body`가 있으면 그 문장, 없으면 템플릿을 **확정 값으로 다시 렌더링**) → `messages`, `inquiry_logs`(actor `executor`) → 문의 상태 변경.
6. 실행 중 예외 → 롤백, 카드 `failed`, 문의 `needs_human`, 알림 `agent_failed` 아님(`needs_human`), 500이 아니라 200 + `execution_result.steps[].ok=false`.

종류별 승인 동작 / 수정 가능 값 / 승인 후 문의 상태

| kind | 실행 동작(내부 함수) | `edits` 가능 키 | 답변 템플릿 / 문자 | 승인 후 문의 |
|---|---|---|---|---|
| AP-01 | `confirm_return`(반품 `requested`, `fee_payer`, `return_shipping_fee` 6000/0) → `schedule_pickup` | `fee_payer`, `judgement`, `reply_body` | `TPL_RETURN_CONFIRMED` / `SMS_PICKUP_SCHEDULED` | `in_progress` |
| AP-02 | `confirm_exchange`(교환 옵션 재고 −1, 반품 `requested`) → `schedule_pickup` | `exchange_option_id`, `fee_payer`, `reply_body` | `TPL_EXCHANGE_CONFIRMED` / `SMS_PICKUP_SCHEDULED` | `in_progress` |
| AP-03 | `execute_refund`(`refunds` 행, 반품 `completed`, `refund_amount`) | `refund_amount`(바꾸면 `edit_reason` 필수, 0 이상·결제액 이하), `reply_body` | `TPL_REFUND_DONE` / `SMS_REFUND_DONE` | `closed` |
| AP-04 | `convert_cancel_to_return`(반품 `requested`, 변심·고객 부담) → 주문이 `delivered`면 `schedule_pickup`, 아니면 수령 후 회수 | `reply_body` | `TPL_CANCEL_TO_RETURN` | `in_progress` |
| AP-05 | `request_carrier_address_change`(`shipments.address_change_status=requested`, 배송 이벤트 "배송지 변경 요청") | `new_address`, `reply_body` | `TPL_CARRIER_ADDRESS_REQUESTED` | `answered` |
| AP-06 | `send_reply`(셀러가 확인한 문장, 가드 생략) | `reply_body` | (문장 그대로) | `closed`(다른 `pending` 카드가 남아 있으면 `awaiting_approval` 유지, 시나리오 SC-05) |

- "변심으로 처리"(에이전트-구성 3-1의 AP-01 반려 선택지)는 반려가 아니라 **수정 후 승인** `edits: {"fee_payer": "customer", "judgement": "change_of_mind"}` 이다.
- 문의가 없는 카드(A-03이 만든 AP-06)는 문의 상태 변경 없음.

### 3-4. 반려 사유 코드

| kind | `reject_reason` | 화면 | 동작 |
|---|---|---|---|
| AP-01 | `photo_request` | 사진 재요청 | 반품 `rejected`, `TPL_REJECT_PHOTO_REQUEST` 발송, 문의 `answered` |
| AP-01 | `period_expired` | 기간 초과 불가 | 반품 `rejected`, `TPL_REJECT_PERIOD_EXPIRED`, 문의 `answered` |
| AP-02 | `suggest_refund` | 반품(환불)으로 제안 | 반품 `rejected`, `TPL_REJECT_EXCHANGE_SUGGEST_REFUND`, 문의 `answered` |
| AP-02 | `not_possible` | 교환 불가 | 반품 `rejected`, `TPL_REJECT_EXCHANGE_NOT_POSSIBLE`, 문의 `answered` |
| AP-03 | `hold` | 보류 | 반품은 `refund_pending` 유지, 발송 없음, 문의 `needs_human` |
| AP-04 | `suggest_refusal` | 수취 거절 안내 | `TPL_REJECT_SUGGEST_REFUSAL`, 문의 `answered` |
| AP-05 | `suggest_return_reship` | 수령 후 반품·재발송 안내 | `TPL_REJECT_SUGGEST_RETURN_RESHIP`, 문의 `answered` |
| 모든 kind | `manual` | 사람이 직접 처리 | 발송 없음, 문의 `needs_human` |

`reply_body`를 주면 템플릿 대신 그 문장을 보낸다. AP-01·AP-02 반려는 연결된 반품을 `rejected`로.

---

## 4. 주문·반품·상품·알림·감시·대시보드

### `GET /api/orders` (셀러)
쿼리: `status`, `q`(주문번호·고객명), `customer_id`, `from`, `to`(결제일), `page`, `size`.
200 `{ "items": [ { "order_no": "ORD-20261211-0007", "status": "delivered", "customer": {"id":7,"name":"김하늘"}, "items_summary": "원목 통도마 외 0건", "total_amount": 31000, "paid_at": "…", "shipped_at": "…", "delivered_at": "…", "relabel_required": false, "open_return_count": 1 } ], "total": 120, "page": 1, "size": 20 }`

### `GET /api/orders/{order_no}` (셀러)
200 `Order` + `"returns": [Return]`, `"inquiries": [ { "id": 12, "status": "awaiting_approval", "inquiry_type": "Q-02", "received_at": "…" } ]`. 에러 404.

### `GET /api/returns` (셀러)
쿼리: `status`, `kind`, `page`, `size`. 200 `{ "items": [Return], ... }`

### `GET /api/returns/{id}` (셀러)
200 `Return` + `"approvals": [ApprovalSummary]`

### `POST /api/returns/{id}/picked-up` (셀러) — 가상 택배 회수 완료 처리
요청 `{}`. 200 `Return`(status `picked_up`, `picked_up_at`). 에러 409 `PRECONDITION`(`pickup_scheduled`가 아님).

### `POST /api/returns/{id}/inspection` (셀러) — 검수 결과 입력
```json
// 요청
{ "result": "ok", "note": "포장 상태 양호" }
// 200
{ "return": Return, "approval": ApprovalSummary }   // 승인 카드가 안 생기면 approval: null
```
| kind | result | 반품 상태 | 추가 동작 |
|---|---|---|---|
| return | `ok`, `defect_confirmed` | `refund_pending` | `calc_refund_amount` 규칙으로 계산 → **AP-03 카드 자동 생성**(created_by `system`) |
| return | `customer_damage` | `inspected` | 알림 `seller_alert`(사람 판단), 카드 없음 |
| exchange | `ok`, `defect_confirmed` | `completed` | 교환품 발송 처리(가상), `messages`에 `TPL_EXCHANGE_SHIPPED` |
| exchange | `customer_damage` | `inspected` | 알림 |

- AP-03 카드의 `inquiry_id`: 반품의 `inquiry_id`가 있으면 그것, 없으면 이 주문(`inquiries.order_id`)에 연결된 가장 최근 문의 중 `closed`가 아닌 것(SC-03: 시드 반품 `RT-1204-0005`는 `inquiry_id`가 없고, 11:30 문의가 `get_return_request`로 주문에 연결됨). 연결된 문의가 있으면 그 문의를 `awaiting_approval`로 바꾼다. 없으면 NULL.

에러: 409 `PRECONDITION`(`picked_up`이 아님), 422.

### `GET /api/products` (셀러)
쿼리: `category`, `q`. 200 `{ "items": [ { "id": 5, "sku_code": "WD-CB-002", "name": "원목 통도마", "category": "wood", "price": 28000, "is_active": true, "total_stock": 14 } ] }`

### `GET /api/products/{id}` (셀러)
200 `{ "id": 5, "sku_code": "…", "name": "…", "category": "wood", "price": 28000, "spec": { "size": "…", "capacity_ml": null, "material": "월넛", "dishwasher_safe": false, "microwave_safe": false, "oven_safe": false, "origin": "국내" }, "description": "…", "options": [ { "id": 14, "name": "월넛 / 대", "extra_price": 0, "stock": 6, "restock_note": null } ], "faqs": [ { "id": 3, "question": "…", "answer": "…" } ] }`

### `GET /api/shipping/today` (셀러) — 당일 출고 목록(P-05)
200
```json
{
  "date": "2026-12-14", "cutoff": "16:00",
  "to_ship": [ { "order_no": "ORD-20261214-0002", "status": "packed", "recipient_name": "박*연", "address1": "…", "items_summary": "…", "relabel_required": true } ],
  "excluded": [ { "order_no": "ORD-20261214-0005", "reason": "cancelled", "cancelled_at": "…" } ]
}
```
`to_ship` = 오늘 16:00 이전 결제 + 상태 `paid`/`preparing`/`packed`. `excluded` = 오늘 취소된 발송 전 주문.

### `GET /api/notifications` (셀러)
쿼리: `unread`(0/1), `kind`, `page`, `size`. 200 `{ "items": [Notification], "total": 6, "unread_count": 4, "page": 1, "size": 20 }`

### `POST /api/notifications/{id}/read` (셀러)
200 `{ "id": 8, "is_read": true }`

### `POST /api/monitor/run` (셀러) — A-03 "지금 점검"
200
```json
{
  "ran_at": "2026-12-14T10:05:00+09:00",
  "results": [
    { "rule": "R1_shipping_delay", "notifications": 1, "approvals": 0, "actions": [] },
    { "rule": "R2_shipment_stuck", "notifications": 1, "approvals": 1, "actions": [] },
    { "rule": "R3_pickup_missing", "notifications": 0, "approvals": 0, "actions": [ { "action": "schedule_pickup", "return_no": "RT-1208-0002", "ok": true } ] },
    { "rule": "R4_pickup_overdue", "notifications": 0, "approvals": 0, "actions": [] },
    { "rule": "R5_cutoff_summary", "notifications": 1, "approvals": 0, "actions": [] },
    { "rule": "R6_approval_reminder", "notifications": 0, "approvals": 0, "actions": [] }
  ]
}
```
규칙(에이전트-구성 A-03): R1 결제 후 2영업일 초과 미출고 → `shipping_delay` / R2 송장 `last_event_at` 24시간 이상 + 미배송 → `shipment_stuck` + AP-06 카드(문의 없음, `TPL_PROACTIVE_DELAY` 초안) / R3 반품 `requested`인데 회수 없음 → `schedule_pickup` 재시도, 실패 시 `pickup_missing` / R4 `pickup_date`+2일 지나고 `pickup_scheduled` → `pickup_overdue` / R5 (a) 시계 15:30 이후 첫 실행 또는 수동 실행 시 오늘 취소·주소변경·라벨교체 요약 → `cutoff_summary`(dedupe `cutoff_summary:날짜`), (b) 시계 16:30 이후 `relabel_required=1`인 발송 전 주문이 남아 있으면 주문마다 critical 재알림 `cutoff_summary`(dedupe `relabel_late:주문번호`, 시나리오 SC-04) / R6 `pending` 카드 4시간 이상 + `reminded_at` 없음 → `approval_reminder`. 모두 `dedupe_key`로 1회만.

### `GET /api/dashboard` (셀러)
200
```json
{
  "inquiries_by_status": { "received": 2, "processing": 0, "answered": 6, "in_progress": 3, "awaiting_approval": 3, "needs_human": 1, "closed": 0 },
  "pending_approvals": 3,
  "unread_notifications": 4,
  "in_progress": [ { "type": "return", "id": 2, "order_no": "ORD-20261208-0011", "status": "pickup_scheduled", "since": "2026-12-12T11:00:00+09:00" } ],
  "llm_usage": { "date": "2026-12-14", "used": 12, "limit": 45, "paused": false },
  "agent": { "reachable": true, "fake_mode": true },
  "clock": { "now": "2026-12-11T22:40:00+09:00", "virtual": true, "is_business_hours": false, "before_shipping_cutoff": false }
}
```
`agent`는 `GET {AGENT_URL}/health`(타임아웃 1초) 결과.

### `GET /api/llm-usage` (셀러)
200 `{ "date": "2026-12-14", "used": 12, "limit": 45, "remaining": 33, "paused": false, "fake_mode": true, "by_model": [ { "model": "…:free", "count": 12 } ], "recent": [ { "id": 88, "run_id": 31, "inquiry_id": 12, "model": "…:free", "result": "ok", "created_at": "…" } ] }`

### `GET /api/health` (인증 없음)
200 `{ "ok": true, "db": "ok", "now": "2026-12-14T10:00:00+09:00" }` (`now`는 가상 시계 값)

### `POST /api/orders/{order_no}/relabel-done` (셀러, owner·staff 모두) — 라벨 교체 완료 → 주소 변경 완료 답변 발송(SC-04, D-017)
승인 카드가 아니라 **작업 완료 확인 버튼**이다. 포장완료 주문의 "배송지 변경 완료" 답변은 이 호출에서만 나간다(A-01은 접수 안내만 보냄).
```json
// 요청
{}
// 200
{ "order_no": "ORD-20261209-0044", "relabel_required": false,
  "closed_inquiry_ids": [21],
  "messages": [ { "inquiry_id": 21, "message_id": 57, "template_id": "TPL_ADDRESS_CHANGED" } ] }
```
처리 순서(backend, 한 트랜잭션, LLM 0회):
1. 주문 없음 → 404. `relabel_required=0` 또는 주문 상태가 `packed`가 아님 → 409 `PRECONDITION`(`details: {"relabel_required": false, "order_status": "packed"}`).
2. `orders.relabel_required=0`, `updated_at`.
3. 이 주문에 연결된(`inquiries.order_id`) 문의 중 `status=in_progress` AND `inquiry_type=Q-05`인 것마다:
   - `messages` 1행: kind `reply`, channel = 문의 채널, purpose `notice`, template_id `TPL_ADDRESS_CHANGED`(8-2, 현재 배송지로 렌더링), status `sent`, sent_by `seller`. 답변 가드 적용 안 함(고정 템플릿).
   - `inquiry_logs`: actor `seller`(actor_name = 누른 사용자), action `message_sent`, summary "라벨 교체 완료 → 배송지 변경 완료 안내 발송".
   - 문의 `closed`, `closed_at`.
4. 연결된 문의가 없으면(셀러가 직접 바꾼 주소 등) 답변 없이 `relabel_required`만 내리고 `closed_inquiry_ids: []`, `messages: []`.
5. 같은 주문의 `relabel_required` 알림은 읽음 처리(`is_read=1`). A-03 R5(b) 재알림은 `relabel_required=0`이면 더 생기지 않음.
- 멱등: 두 번 누르면 2번째는 409 `PRECONDITION`(답변 중복 없음). 화면은 버튼을 숨긴다.

### 4-1. 데모 가상 시계 (`/api/clock`, 셀러)

영업시간 외 판단(SC-01 금 22:40)과 출고 마감 판단(SC-04 15:40)을 데모에서 재현하려고, backend의 "현재 시각"을 바꿀 수 있다. backend 안의 모든 시각 계산(접수 시각, 7일 판정, 다음 영업일, A-03 규칙, 출고 마감, 메시지 시각)은 `clock.now_kst()` 하나를 쓰고, agent는 시각을 직접 재지 않고 컨텍스트의 `clock`을 쓴다(5장). **LLM 하루 사용량 날짜만 실제 시각**(무료 한도는 실제 날짜로 리셋).

우선순위: `PUT /api/clock`으로 설정한 값 > `.env` `APP_NOW`(고정, 흐르지 않음 — 자동 테스트용) > 실제 시각.

#### `GET /api/clock`
200
```json
{ "now": "2026-12-11T22:40:05+09:00", "source": "api", "real_now": "2026-12-09T02:40:05+09:00", "offset_sec": 244800,
  "is_business_hours": false, "before_shipping_cutoff": false, "weekday": "fri" }
```
`source`: `api` / `env` / `real`. `is_business_hours` = 평일 10:00~17:00, 12:00~13:00 제외. `before_shipping_cutoff` = 평일 16:00 이전.

#### `PUT /api/clock`
요청 `{ "now": "2026-12-11T22:40:00+09:00" }` → 200 `GET /api/clock`과 같은 모양.
- 실제 시각과의 차이를 `app_settings.clock_offset_sec`에 저장한다. 설정 뒤 **시계는 그 시각부터 계속 흐른다**(데모 중 1분 뒤 답변 시각이 자연스럽게 찍힘).
- 과거로 돌려도 기존 데이터는 바꾸지 않는다. 에러: 422(형식, +09:00 없음).

#### `DELETE /api/clock`
200 `{ "now": "…", "source": "env" | "real", ... }` (오프셋 삭제)

---

## 5. 내부 API (agent → backend, `X-Service-Token`)

### `GET /api/internal/inquiries/{id}/context`
```json
{
  "inquiry": { "id": 12, "channel": "talktalk", "body": "(원문)", "has_attachment": true, "attachment_note": "도마 모서리 갈라짐 사진", "received_at": "…", "risk_flags": [], "clarification_count": 0, "parent_inquiry_id": null, "parent_body": null },
  "customer": { "id": 7, "name": "김하늘" },
  "recent_orders": [
    { "order_no": "ORD-20261211-0007", "status": "delivered", "items_summary": "원목 통도마(월넛 / 대) 1개", "total_amount": 31000, "paid_at": "…", "shipped_at": "…", "delivered_at": "…" }
  ],
  "policy": { "shipping_fee": 3000, "free_shipping_threshold": 30000, "remote_area_fee": 3000, "return_fee_round_trip": 6000, "return_window_days": 7, "shipping_cutoff": "16:00", "cs_hours": "평일 10:00~17:00 (점심 12~13시)" },
  "now": "2026-12-11T22:40:05+09:00",
  "clock": { "now": "2026-12-11T22:40:05+09:00", "is_business_hours": false, "before_shipping_cutoff": false, "weekday": "fri" },
  "agent_paused": false
}
```
`recent_orders`: 결제일 최신순 최대 3건(에이전트-구성 A-01 입력 ③).

### `PATCH /api/internal/agent-runs/{run_id}`
```json
{ "status": "running" }
{ "status": "succeeded", "llm_calls": 3, "fake_mode": true, "models_used": ["fake"], "final_message": "…" }
{ "status": "failed", "llm_calls": 2, "error_code": "LLM_RATE_LIMITED", "error_message": "…" }
{ "status": "skipped", "error_code": "LLM_LIMIT" }
```
200 `{ "run": AgentRun, "inquiry_status": "processing" }`. backend 부수 효과:

| 보고 | 문의 상태 | 그 밖 |
|---|---|---|
| `running` | `processing` | 로그 `run_started` |
| `succeeded` | 문의가 아직 `processing`이면 `needs_human`(+알림 `needs_human`) | 로그 `run_finished` |
| `failed` | `needs_human` | 알림 `agent_failed` |
| `skipped` | `received` | 그날 첫 skip이면 알림 `agent_paused` |

에러: 409 `PRECONDITION`(이미 끝난 run).

### `POST /api/internal/llm-calls` — 실제 LLM 호출 1회 예약
```json
// 요청
{ "run_id": 31, "model": "모델ID:free" }
// 200 허용
{ "allowed": true, "call_id": 88, "used_today": 13, "limit": 45 }
// 200 거부
{ "allowed": false, "reason": "daily_limit", "used_today": 45, "limit": 45 }   // reason: daily_limit | paused
```
`LLM_DAILY_LIMIT`(기본 45), KST 날짜 기준. 예약하면 결과와 무관하게 1회로 센다.

### `PATCH /api/internal/llm-calls/{call_id}`
요청 `{ "result": "ok" }` (`ok` / `error` / `rate_limited`). 200 `{ "id": 88, "result": "ok" }`

### `POST /api/internal/agent-pause` — 오늘 자동 처리 중지(E-02)
요청 `{ "reason": "rate_limited", "detail": "예비 모델까지 429" }`. 200 `{ "paused_date": "2026-12-14" }` + 알림 `agent_paused`(critical). 다음 날 자동 해제(`app_settings.agent_paused_date`가 오늘이 아니면 중지 아님).

---

## 6. 에이전트 도구 API (cs_mcp → backend)

- 경로: **`POST /api/agent-tools/{tool_name}`** — 도구 18개 각각. `tool_name`은 `mcp-도구-목록.md`의 이름 그대로.
- 헤더: `X-Service-Token`, `X-Inquiry-Id`(필수), `X-Run-Id`(있으면 `tool_calls.run_id`).
- 요청 본문 = 도구 입력 JSON, 200 응답 본문 = 도구 출력 JSON. 형식은 **`mcp-도구-목록.md` 2장이 기준**(여기에 다시 적지 않는다).
- 에러는 0-2 형식. 도구별 에러 코드도 `mcp-도구-목록.md`.
- 공통 서버 검증: ① `X-Inquiry-Id` 문의가 없으면 404 ② 주문·반품이 문의 고객 것이 아니면 403 `FORBIDDEN` ③ 변경 도구이고 문의 `risk_flags`가 비어 있지 않으면 403 `RISK_HOLD` ④ 문의 상태 `closed`면 변경 도구 409 `PRECONDITION`.
- 자동 기록: 모든 호출 → `tool_calls`. 변경 도구 성공 → `inquiry_logs`(actor `agent`, action `tool_call`). 주문을 다룬 첫 도구가 성공하면 `inquiries.order_id`를 그 주문으로 채움.
- 알 수 없는 `tool_name` → 404. **실행 동작 5개(`execute_refund` 등)는 이 경로에 없다**(요청하면 404).

---

## 7. agent 서비스 API (`http://localhost:8200`, agent-dev 구현)

### `POST /runs` (`X-Service-Token`)
```json
// 요청 (backend가 보냄)
{ "run_id": 31, "inquiry_id": 12, "trigger": "auto" }
// 202
{ "accepted": true, "queue_position": 1 }
// 200 (같은 run_id가 이미 큐/실행 중)
{ "accepted": false, "reason": "duplicate" }
```
- 큐에 넣고 바로 응답. 워커 1개가 순차 처리(아키텍처 10장).

### `GET /health` (인증 없음)
200 `{ "ok": true, "fake_mode": true, "models": ["…:free", "…:free"], "queue_length": 0, "current_run_id": null }`

---

## 8. 템플릿과 카드 형식

### 8-1. `approvals.action_json` 형식 (저장 형식. `create_approval` 입력은 mcp-도구-목록 13번 — AP-01·02는 입력에 `return_no`가 없고 backend가 채움, AP-03 입력은 `return_no`만)

| kind | `action` | 필수 연결 |
|---|---|---|
| AP-01 | `{ "return_no": "RT-1209-0007", "order_no": "ORD-…", "items": [ { "order_item_id": 301, "quantity": 1 } ], "reason": "defective", "judgement": "defective", "fee_payer": "seller" }` judgement: `change_of_mind`/`defective`/`damaged`/`wrong_item` | `create_approval`이 반품(`pending_approval`)을 만들고 `return_no`를 채움 |
| AP-02 | `{ "return_no": "RT-…", "order_no": "ORD-…", "items": [...], "reason": "defective", "exchange_option_id": 31, "fee_payer": "seller" }` | 위와 같음(kind `exchange`), 옵션 재고 ≥ 1 |
| AP-03 | `{ "return_no": "RT-1204-0005", "refund_amount": 10000, "breakdown": { … calc_refund_amount 결과 … } }` | 반품 `refund_pending`. 금액은 backend 계산 |
| AP-04 | `{ "order_no": "ORD-20261212-0003", "items": [ { "order_item_id": 410, "quantity": 1 } ] }` | 주문 `shipped`/`delivered` |
| AP-05 | `{ "order_no": "ORD-20261212-0009", "new_address": { "recipient_name": "…", "recipient_phone": "010-0000-1234", "zip": "…", "address1": "…", "address2": "…" } }` | 주문 `shipped` |
| AP-06 | `{ "reply_body": "…", "promises": [ { "type": "date", "text": "12월 28일 재입고 예정" } ], "order_no": null }` | — |

`expected_state_json`은 backend가 생성 시 채운다: `{"order_status": …, "return_status": …}`(해당하는 것만).
`draft_reply`: AP-01~05는 backend가 템플릿으로 렌더링(에이전트가 준 초안은 무시), AP-06은 에이전트가 준 `reply_body`.

### 8-2. 답변 템플릿 (`messages.kind=reply`, backend `templates.py`)

변수는 `{이름}`. 금액은 `28,000원` 형식으로 렌더링.

| template_id | 쓰는 곳 | 문장 요지 | 변수 |
|---|---|---|---|
| `TPL_RETURN_CONFIRMED` | AP-01 승인, 자동 확정 반품 안내 참고 | 반품 접수 완료, 배송비 부담, 회수 예정일, 포장 방법 | customer_name, order_no, fee_text, pickup_date |
| `TPL_EXCHANGE_CONFIRMED` | AP-02 승인 | 교환 접수 완료, 교환 옵션, 회수일, 회수 확인 후 교환품 발송 | customer_name, order_no, option_name, fee_text, pickup_date |
| `TPL_EXCHANGE_SHIPPED` | 교환 검수 완료 | 교환품 발송 | customer_name, order_no, option_name |
| `TPL_REFUND_DONE` | AP-03 승인 | 환불 금액, 카드사 반영 3~5영업일 | customer_name, order_no, refund_amount |
| `TPL_CANCEL_TO_RETURN` | AP-04 승인 | 이미 발송되어 반품으로 접수, 왕복 6,000원 고객 부담, 수령 후 회수 | customer_name, order_no, pickup_date_or_text |
| `TPL_CARRIER_ADDRESS_REQUESTED` | AP-05 승인 | 택배사에 변경 요청함, **확정 아님** | customer_name, order_no |
| `TPL_ADDRESS_CHANGED` | `POST /api/orders/{order_no}/relabel-done`(SC-04, D-017) | 배송지 변경 완료 + 포장된 상품 송장 교체 완료. 출고 일정 약속 없음 | customer_name, order_no, address_text(`address1 address2`) |
| `TPL_PROACTIVE_DELAY` | A-03 R2 카드 초안 | 배송 지연 선제 안내(날짜 약속 없음) | customer_name, order_no, current_location |
| `TPL_REJECT_PHOTO_REQUEST` | AP-01 반려 | 상품 상태 사진 요청 | customer_name, order_no |
| `TPL_REJECT_PERIOD_EXPIRED` | AP-01 반려 | 수령 후 7일 경과로 반품 불가 | customer_name, order_no, delivered_date |
| `TPL_REJECT_EXCHANGE_SUGGEST_REFUND` | AP-02 반려 | 교환 대신 반품(환불) 제안 | customer_name, order_no |
| `TPL_REJECT_EXCHANGE_NOT_POSSIBLE` | AP-02 반려 | 교환 불가 안내 | customer_name, order_no |
| `TPL_REJECT_SUGGEST_REFUSAL` | AP-04 반려 | 수취 거절 안내 | customer_name, order_no |
| `TPL_REJECT_SUGGEST_RETURN_RESHIP` | AP-05 반려 | 수령 후 반품·재발송 안내 | customer_name, order_no |

fee_text: 판매자 부담이면 `판매자 부담`, 고객 부담이면 `6,000원(고객 부담, 환불 금액에서 차감)`.

### 8-3. 문자 템플릿 (`messages.kind=sms`)

| template_id | 에이전트 `send_sms` 허용 | 문장 요지 | 변수(backend가 DB에서 채움) |
|---|---|---|---|
| `SMS_PICKUP_SCHEDULED` | O | 회수 예정일·택배사 | order_no, pickup_date |
| `SMS_PACKING_GUIDE` | O | 반품 포장 방법 | order_no |
| `SMS_ORDER_CANCELLED` | O | 주문 취소 완료 | order_no |
| `SMS_ADDRESS_CHANGED` | O(주문 `relabel_required=0`일 때만 — 포장완료 건은 라벨 교체 전 409, D-017) | 배송지 변경 완료 | order_no |
| `SMS_REFUND_DONE` | **X**(A-02만) | 환불 완료 금액 | order_no, refund_amount |

---

## 9. 엔드포인트 요약 (backend 54개 + agent 2개)

| 그룹 | 수 | 엔드포인트 |
|---|---|---|
| 인증 | 2 | `POST /api/auth/login`, `GET /api/auth/me` |
| 문의·고객 | 7 | `GET/POST /api/inquiries`, `GET/PATCH /api/inquiries/{id}`, `POST /api/inquiries/{id}/replies`, `POST /api/inquiries/{id}/reprocess`, `GET /api/customers` |
| 승인 | 3 | `GET /api/approvals`, `GET /api/approvals/{id}`, `POST /api/approvals/{id}/decision` |
| 주문·반품·상품 | 10 | `GET /api/orders`, `GET /api/orders/{order_no}`, `POST /api/orders/{order_no}/relabel-done`, `GET /api/returns`, `GET /api/returns/{id}`, `POST /api/returns/{id}/picked-up`, `POST /api/returns/{id}/inspection`, `GET /api/products`, `GET /api/products/{id}`, `GET /api/shipping/today` |
| 가상 시계 | 3 | `GET /api/clock`, `PUT /api/clock`, `DELETE /api/clock` |
| 알림·감시·현황 | 6 | `GET /api/notifications`, `POST /api/notifications/{id}/read`, `POST /api/monitor/run`, `GET /api/dashboard`, `GET /api/llm-usage`, `GET /api/health` |
| 내부(agent용) | 5 | `GET /api/internal/inquiries/{id}/context`, `PATCH /api/internal/agent-runs/{run_id}`, `POST /api/internal/llm-calls`, `PATCH /api/internal/llm-calls/{call_id}`, `POST /api/internal/agent-pause` |
| 에이전트 도구 | 18 | `POST /api/agent-tools/{tool_name}` × 18 (mcp-도구-목록) |
| **backend 합계** | **54** | |
| agent 서비스(:8200) | 2 | `POST /runs`, `GET /health` |
