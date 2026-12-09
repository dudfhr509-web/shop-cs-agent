# 화면 시안 (docs/02-화면)

새벽살림상점 CS 관리 화면의 **HTML 시안**이다. 목 데이터로 동작하고, 외부 폰트·CDN 없이 브라우저로 바로 열린다. 사용자 확인 뒤 `frontend/`(React + Vite)로 옮긴다. 이 문서에는 화면에서 뺀 **개발 메모(호출 API 등)** 를 모아 둔다.

## 여는 방법

- 시작 파일: **`login.html`** → owner(대표, 승인 권한) 또는 staff(파트타임, 승인 불가)로 로그인. 비밀번호는 시안이라 아무 값이나 된다.
- 파일을 더블클릭해서 열어도 되고(`file://`), 정적 서버로 열어도 된다(`python -m http.server` 후 `http://localhost:8000/login.html`). 앱 내장 브라우저는 `file://`을 정적 스냅숏으로 보여 주므로 스크립트가 돌지 않는다 → 정적 서버로 연다.
- 클릭 결과(승인·검수·라벨 교체·가상 시계·셀러 비서 대화)는 브라우저 localStorage에 저장되어 화면을 옮겨도 이어진다. 왼쪽 메뉴 패널 아래 **"데모 초기화"** 로 처음 상태로 되돌린다.

## 파일

| 파일 | 내용 |
|---|---|
| `common.css` | 공통 스타일(D-033 디자인: 밝은 본문·보라 포인트·둥근 카드, 왼쪽 아이콘 레일 + 메뉴 패널, 위쪽 검색·시계·사용자, 오른쪽 셀러 비서 패널) |
| `common.js` | 목 데이터(SD-xx, api-spec 필드 이름), 상태 저장, API 함수(api-spec 이름), 레이아웃 `Mock.mount()`, 페이지 맥락 `Mock.setContext()` |
| `assistant.js` | 셀러 비서(A-04) 채팅 패널. `mount()`가 모든 화면에 자동으로 붙인다 |
| `*.html` | 화면 1개당 파일 1개 (아래 표) |

## 공통 레이아웃

```
┌ 상단 바: 로고·새벽살림상점 | 위치(그룹/화면) | 주문 검색 | 가상 시각·영업시간/출고 마감 배지 | 시계 | 알림 | [셀러 비서] | 사용자 ┐
├ 아이콘 레일 ┬ 메뉴 패널 ──────┬ 본문 ─────────────────────────┬ 셀러 비서 패널 ─────┤
│ 현황        │ 그룹 제목·하위 메뉴 │ 화면별 내용                    │ 대화·단계 표시       │
│ CS          │ (메뉴 접기 <)      │                               │ 빠른 실행 버튼       │
│ 주문        │ LLM 사용량 카드    │                               │ @현재 페이지 칩      │
│ 데모        │ 시안·데모 초기화   │                               │ 입력창               │
│ 로그아웃    │ 사용자 카드        │                               │ 남은 비서 호출 n/12  │
└─────────────┴───────────────────┴───────────────────────────────┴─────────────────────┘
```

- 메뉴 그룹: **현황**(현황) / **CS**(문의함, 승인 대기) / **주문**(주문 조회, 당일 출고, 반품·검수, 상품 상세) / **데모**(가상 문의 넣기, 가상 시계). 레일 숫자 배지 = 사람 손이 남은 문의 + 승인 대기 + 라벨 교체 필요.
- 메뉴 패널은 `<` 버튼으로 접고 레일의 `>`로 편다. 셀러 비서 패널은 상단 **[셀러 비서]** 버튼이나 패널의 `×`로 접고 편다. 두 상태 모두 저장된다.
- 상단 검색창: 주문번호·고객명 입력 후 Enter → 주문 조회 화면(`orders.html?q=…`).
- 이전 시안의 오른쪽 아래 "화면 시안·목 데이터" 배지는 버튼을 가려서 없앴다. 시안 표시는 로고 옆 **"CS 시안"** 칩과 메뉴 패널의 "화면 시안 · 목 데이터" 카드로 옮겼다.
- 1,380px 이하에서는 메뉴 패널·비서 패널 폭을 줄이고, 1,700px 이하에서는 2단 카드를 1단으로 쌓는다.

## 화면 목록

| 화면 | 파일 | 목적 | 쓰이는 시나리오 | 시연 체크포인트 | 호출 API |
|---|---|---|---|---|---|
| 로그인 | `login.html` | owner/staff 로그인. 시연 계정 버튼으로 아이디 자동 선택 | 전부 | 실패 시 "아이디 또는 비밀번호가 올바르지 않습니다."만(어느 쪽이 틀렸는지 말하지 않음) | `POST /api/auth/login` → JWT를 localStorage `token`에 저장 |
| 현황 | `dashboard.html` | 승인 대기·사람 손이 남은 문의·에이전트가 끝낸 문의·안 읽은 알림 숫자, 알림(읽음), 진행 중, 에이전트·LLM 상태, A-03 "지금 점검" | SC-03·SC-04(알림), SC-04 선택(16:30 재알림) | SC-04 라벨 교체 알림, A-03 점검 결과 | `GET /api/dashboard`, `GET /api/notifications`, `POST /api/notifications/{id}/read`, `POST /api/monitor/run` |
| 문의함 | `inquiries.html` | 문의 목록(상태 필터) + 상세(원문, 승인 대기 안내, 사용한 도구·순서·결과·JSON, 자동 답변/승인 초안, 대화, 처리 이력, 연결 주문·반품·카드). "처리 과정 재생"으로 received→processing→최종 상태 | SC-01~05, SC-06 배경(문의 #6 단체 견적) | SC-01 `get_shipment`→`send_reply`, SC-02 A-01 도구 목록에 `confirm_return` 없음, SC-04 접수 안내 1건만·`in_progress`, SC-05 자동 답변 1 + 카드 1 | `GET /api/inquiries?status=…`, `GET /api/inquiries/{id}`(상세·runs·tool_calls·messages·logs·approvals·returns 한 번에, `received`·`processing` 동안 2초 폴링), `POST /api/inquiries/{id}/replies`, `POST /api/inquiries/{id}/reprocess`, `PATCH /api/inquiries/{id}` |
| 승인 대기 | `approvals.html` | 카드 목록(오래 기다린 순) + 상세(원문/에이전트 근거 구분, 사진 자리, AP-01 부담·판정, AP-03 계산 내역·금액 수정+사유 필수, AP-06 약속 칸 강조·`[ … 입력]` 칸 채워야 승인), 승인/수정 후 승인/반려(사유). 셀러 비서가 만든 카드는 **"비서 요청"** 배지·요청자·요청 문장 원문 표시 | SC-02(AP-01), SC-03(AP-03), SC-05(AP-06), SC-06(배경 견적 AP-06, T4 비서 요청 AP-06) | 결정 후 버튼 비활성(멱등), staff는 결정 불가(403), AP-03 금액 바꾸면 사유 필수 | `GET /api/approvals?status=pending`(오래 기다린 순), `GET /api/approvals/{id}`, `POST /api/approvals/{id}/decision`(owner만, 409 `ALREADY_DECIDED`·`STATE_CHANGED` 처리) |
| 주문 조회 | `orders.html` | 주문번호·고객명 검색, 목록에서 고객명 마스킹. 시나리오 주문 7건 + 배경 주문 | 전부 | — | `GET /api/orders?q=…&status=…&page=1&size=20` |
| 주문 상세 | `order-detail.html` | 상품·금액·배송지·송장·배송 이벤트, 라벨 교체 필요 배너 + "라벨 교체 완료", 배송지 변경 이력, 연결 문의·반품 | SC-04, SC-06(T3 버튼으로 이동, T4 입력 화면) | SC-04 주소 변경 전/후 이력, 라벨 교체 완료 → 문의 #4 종료·완료 답변. SC-06 `@현재 페이지: 주문 ORD-20261204-0052` 칩 | `GET /api/orders/{order_no}`(Order + returns + inquiries), `POST /api/orders/{order_no}/relabel-done`(owner·staff 모두, 두 번째는 409 `PRECONDITION`) |
| 당일 출고 | `shipping-today.html` | 오늘 출고할 주문, 라벨 교체 필요 표시, 취소 제외 | SC-04 | 라벨 교체 필요 표시 | `GET /api/shipping/today` (시안은 12/09(수) 기준 고정) |
| 반품·검수 | `returns.html` | 회수 완료 처리(가상 택배), 검수 결과 입력 → AP-03 카드 자동 생성 | SC-02(회수 대기), SC-03 | 검수 "이상 없음" → AP-03 카드 생성 | `GET /api/returns`, `POST /api/returns/{id}/picked-up`, `POST /api/returns/{id}/inspection` → `{ return, approval }` |
| 상품 상세 | `product-detail.html` | 스펙·옵션별 재고·FAQ | SC-05 | 화이트 L 0 / 그레이 L 14 | `GET /api/products`, `GET /api/products/{id}` (시안은 상품 id 15만 상세) |
| 가상 문의 넣기 | `simulator.html` | 고객이 톡톡·Q&A로 문의한 것처럼 등록(SC-01~05 프리셋, 시계 맞추기) | 데모 진행 | 등록 응답 후 해당 문의로 이동 | `GET /api/customers`, `POST /api/inquiries` → 201 `{ inquiry, run: {status: "queued"}, agent_error }`. agent 연결 실패면 `agent_error: "AGENT_UNAVAILABLE"`, 문의는 `received`로 남음 |
| 가상 시계 | `clock.html` | 시나리오 시각 프리셋, 실제 시각 복귀. 상단 바에 시각과 "영업시간 외"·"출고 마감 전" 배지 | SC-01(금 22:40), SC-04(15:40), SC-06(수 16:10) | SC-01 금요일 22:40 표시 | `GET /api/clock`, `PUT /api/clock {"now": "…+09:00"}`, `DELETE /api/clock` |
| 셀러 비서 패널 | `assistant.js` (모든 화면 오른쪽) | 대표·직원이 말로 시키는 A-04. 아래 절 참고 | SC-06 | 아래 절 참고 | 아래 절 참고 |

## 화면 간 이동

```
login ─▶ dashboard ─┬─▶ approvals ◀──(카드 링크)── inquiries ──▶ order-detail
                    │        ▲                          │              │
                    │        │ AP-03 자동 생성            └─▶ returns ◀──┘
                    │        └────────── returns(검수 입력)
                    ├─▶ shipping-today ─▶ order-detail (라벨 교체 완료)
                    └─▶ simulator ─▶ inquiries?id=새 문의 / clock
셀러 비서 패널(모든 화면) ─빠른 실행 버튼─▶ approvals?id= · order-detail?no= · inquiries?id= · returns · shipping-today
상단 검색 ─▶ orders?q=
```

URL 인자: `inquiries.html?id=`, `approvals.html?id=`, `order-detail.html?no=`, `orders.html?q=`.

## 셀러 비서(A-04) 채팅 패널

설계: `docs/01-설계/에이전트-구성.md` 7장(D-022), 시나리오: `docs/00-기획/시나리오.md` SC-06(D-031).

**동작**
- 모든 화면 오른쪽. 상단 [셀러 비서] 버튼·패널 `×`로 접기/펼치기. 대화는 저장되어 화면을 옮겨도 이어지고, 패널의 ↺ 버튼으로 지운다.
- 폭에 따른 기본값(사용자가 직접 접거나 펼치면 그 선택이 우선): 1500px 미만은 왼쪽 메뉴 패널을 접고 아이콘 레일만 보인다. 1200px 미만은 셀러 비서 패널도 접힌 채로 시작한다. 1440×900·1280×800에서 목록·상세·비서 패널이 겹치지 않게 확인했다. 표가 넓으면 카드 안에서 가로로 스크롤된다.
- **예시 요청 4개(SC-06 T1~T4)** 를 누르면 그 문장을 보내 재생한다. 주문을 보고 있는 화면에서는 "이 주문 요약해줘"가 하나 더 붙는다. 입력창에 직접 써도 같은 키워드 규칙(가짜 LLM 모드 7-10, 우선순위: 카드 요청 표현 > 반품 > 지연 > 승인 대기)으로 답한다.
- **단계 표시**(7-4 `step` 이벤트): "도구 실행 중 2/2 단계 — 승인 카드 상세 조회". total은 지금까지 요청된 도구 수라 진행 중에 1/1 → 2/2로 늘어난다. 각 단계에 라벨·도구 이름·결과 요약·시간, 사전 조회·페이지 맥락 단계에는 **"사전 조회 · LLM 아님"** 표시. 끝나면 "LLM n회 · 도구 n회 · 남은 비서 호출 n/12".
- **빠른 실행 버튼**: 답변 아래. 승인 카드 열기·주문 상세·문의·반품·당일 출고로 **이동만** 한다. 상태를 바꾸는 버튼은 없다.
- **@현재 페이지 칩**: 입력창 위. 화면이 `Mock.setContext()`로 알려 준 맥락(예: `@현재 페이지: 주문 상세 · 주문 ORD-20261204-0052`, `승인 대기 · APV-1 AP-01`, `문의함 · 문의 #2 · 주문 …`). `×`로 빼면 맥락 없이 보낸다.
- **조회는 바로, 변경은 카드만**: T1~T3은 조회 결과로 바로 답한다. T4처럼 고객에게 갈 답변·약속은 `create_approval`로 **AP-06 카드 초안만** 만들고 "승인 카드(AP-06)로 만들었습니다 … 승인하면 발송" + [승인 카드 열기]. 같은 주문에 대기 중인 비서 카드가 있으면 새로 만들지 않고 그 카드를 돌려준다(멱등). 주문 맥락 없이 T4를 보내면 카드를 만들지 않고 후보 주문 버튼을 보여 준다(7-9).
- 패널 하단 "오늘 남은 비서 호출": 시나리오 표의 턴별 LLM 수(T1 2, T2 3, T3 1, T4 2)로 12 → 10 → 7 → 6 → 4. (실제 가짜 LLM 모드는 카운터를 올리지 않는다 — 시안은 실제 모드 기준으로 보여 준다.)

**SC-06 재생 순서**: 가상 시계 12/09(수) 16:10 → 문의함에서 T1·T2·T3 → T3 답변의 [주문 상세 (ORD-20261204-0052)] → T4 → [승인 카드 열기] → "비서 요청" 배지·요청자·요청 원문·약속 항목 확인 → (선택) 승인.

**도구 이름**(에이전트-구성 7-5, `assistant.js`의 `TOOLS` 한 곳): `list_pending_approvals`, `get_approval`, `search_orders`, `get_return_request`, `list_delayed_shipments`, `get_order`(페이지 맥락), `create_approval`. 그 밖에 `get_today_summary`, `check_return_eligibility` 등은 라벨만 정의.

**구현 때 필요한 API**(에이전트-구성 7-4, api-spec에 추가 예정): 대화 턴 생성 + 단계 이벤트 스트림(`turn_started`·`step`·`approval_created`·`answer`·`actions`·`budget`·`error`·`turn_done`), 대화 기록, 예산 조회. 요청 본문의 `page_context`는 `{page, order_no, inquiry_id, approval_id, return_no, product_id}` 구조화 값만 보낸다(화면 텍스트를 보내지 않음).

## 목 데이터 메모

- 시나리오 주문 5건(SC-01~05) + SC-06 배경 시드: 고객 C-106 오세린(문의 #6 단체 견적 + AP-06 카드 APV-7, 단가·합계 칸 비어 있음), C-107 문하준 `ORD-20261204-0052`(결제완료, 미출고 3영업일), C-108 배지안 `ORD-20261207-0071`(대전HUB 30시간 정체). 셀러 비서가 만든 카드는 APV-101부터.
- AP-06 초안의 `[ … 입력]` 칸이 남아 있으면 승인 버튼이 비활성이고 API도 `VALIDATION`으로 막는다(재입고 날짜·단가·합계 공통).
- 시나리오 시각이 서로 다르다(SC-01은 12/11 금 22:40, 나머지는 12/09). 시계를 12/09로 둔 채 SC-01 문의에 연결된 처리를 하면 시각 순서가 어색할 수 있다.
