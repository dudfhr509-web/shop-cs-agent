# frontend — 셀러 관리 화면 (React 18 + Vite + TypeScript)

`docs/02-화면/` 시안(사용자 확인, D-033)을 React로 옮긴 관리 화면. 화면 구성·문구·레이아웃은 시안과 같다.

## 실행

```powershell
cd frontend
npm install
npm run dev        # http://localhost:5173  (고객센터 `/`, 관리자 `/admin`)
npm run build      # 타입 검사 + 빌드 (dist/)
```

- 목 모드(기본)는 backend 없이 돈다. 목 데이터의 ID는 실제 시드·시나리오 순서와 같다(문의 #1·APV-1 = 시드 SD-36·37 견적, 이후 SC-01→04→05→02→03 순으로 문의 #2~6, APV-2 AP-06·APV-3 AP-01·APV-4 AP-03). 로그인 화면에서 owner/staff를 고르고 비밀번호는 아무 값이나 넣으면 된다.
- 실제 모드는 루트 `.env`에 `VITE_API_MODE=real`을 넣고 backend(:8000)를 먼저 띄운다. 비밀번호는 `.env`의 `SEED_PASSWORD`이다(코드에 없음).

## API 모드 전환 (환경변수 하나)

| `VITE_API_MODE` | 동작 |
|---|---|
| `mock` (기본, 비어 있어도) | `src/api/mock/`의 목 데이터. 클릭 결과는 브라우저 localStorage에 저장. 메뉴 패널의 "데모 초기화"로 지운다 |
| `real` | `/api/*` 호출 → Vite 프록시 → `http://localhost:8000`. JWT는 localStorage `token`, 401이면 로그인 화면 |

- `vite.config.ts`의 `envDir: '..'`로 루트 `.env`의 `VITE_*`만 읽는다(아키텍처 7·11장).
- 화면은 `src/api/index.ts`의 `api.*`만 부른다. 함수 하나가 mock/real 두 갈래를 가진다.

## 폴더

```
src/
├─ main.tsx              라우터 (로그인 외 화면은 Layout 안 — 셀러 비서 패널이 화면을 옮겨도 유지)
├─ store.tsx             로그인 사용자, 갱신 신호(bump), 셀러 비서 page_context, useLoad
├─ types.ts              api-spec 0-4 공통 객체, 4-2 셀러 비서 타입
├─ styles.css            시안 common.css + 화면별 스타일
├─ api/index.ts          API 레이어 (mock/real 전환)
├─ api/client.ts         fetch + Bearer 토큰 + 에러 형식(api-spec 0-2)
├─ api/mock/db.js        시안 common.js의 목 데이터·목 API를 그대로 옮김 (SC-01~06 시드)
├─ api/mock/assistant.ts 셀러 비서 목: 턴을 만들면 4-2 이벤트를 0.5초 간격으로 흘려보냄
├─ components/Layout.tsx       상단 바 + 아이콘 레일 + 메뉴 패널 + 셀러 비서 패널
├─ components/AssistantPanel.tsx 셀러 비서(A-04) 채팅 패널
├─ lib/format.tsx        라벨 표, 배지, 날짜·금액, 답변용 마크다운(목록·굵게·코드만)
└─ pages/                화면들
```

## 화면 ↔ 경로 ↔ API

| 화면 | 경로 | API (api-spec) |
|---|---|---|
> **주소 구조:** `/` = 고객센터(고객 로그인부터), `/admin/...` = 관리자 사이트. 아래 표의 관리자 경로는 모두 앞에 `/admin`이 붙는다(예: `/admin/login`, `/admin/dashboard`). 관리자 라우터는 `basename="/admin"`이라 코드 안의 링크는 `/dashboard`처럼 그대로 쓴다. 옛 `/customer`·`/shop`·`/simulator` 는 `/` 로 이동한다.

| 로그인 | `/login` | `POST /auth/login`, `GET /auth/me` |
| 현황 | `/dashboard` | `GET /dashboard`, `GET /notifications`, `POST /notifications/{id}/read`, `POST /monitor/run` |
| 문의함·문의 상세(에이전트 처리 결과) | `/inquiries?id=` | `GET /inquiries`, `GET /inquiries/{id}`(처리 중 2초 폴링), `POST /inquiries/{id}/reprocess`, `POST /inquiries/{id}/replies` |
| 승인 대기 | `/approvals?id=` | `GET /approvals`, `GET /approvals/{id}`, `POST /approvals/{id}/decision`, `GET /customers` |
| 주문 조회·상세 | `/orders?q=`, `/orders/:no` | `GET /orders`, `GET /orders/{no}`, `POST /orders/{no}/relabel-done` |
| 당일 출고 | `/shipping-today` | `GET /shipping/today` |
| 반품·검수 | `/returns?no=` | `GET /returns`, `POST /returns/{id}/picked-up`, `POST /returns/{id}/inspection` |
| 상품 상세 | `/products?id=` | `GET /products`, `GET /products/{id}` |
| 데모: 시각 설정 | `/clock` | `GET/PUT/DELETE /clock` |
| 고객센터 `/`(관리자와 별개 레이아웃·세션 `customer_session`) | `/` 한 화면 | 로그인(고객 선택) 후 2단: 왼쪽 내 주문(`GET /customer/customers/{id}/orders`, '이 주문 문의'), 오른쪽 문의 채팅(`POST /customer/messages` + `order_no`, `GET /customer/conversations/{id}/messages?after=` 1초 폴링, 답변 아래 주문 카드). 위쪽 '데모' 영역(접힘)에 SC-01~05·데모 시각. mock 은 `src/api/mock/customer.ts`. 옛 `/customer`·`/shop`·`/simulator` 는 `/` 로 이동 |
| 셀러 비서 패널(모든 화면) | — | `POST /assistant/turns`, `GET /assistant/turns/{id}/events?after=` |

## 셀러 비서 패널 (api-spec 4-2)

- 보내면 `POST /assistant/turns {message, page_context, conversation_id}` → `done`까지 **0.7초 간격** `events?after=next_after` 폴링.
- `page_context`는 화면이 `usePageContext()`로 알린 라우트 값(DOM 텍스트 아님). 칩의 ×로 빼면 `null`.
  - 주문 상세 `order_detail+order_no`, 승인 카드 `approval_detail+approval_id`, 문의 상세 `inquiry_detail+inquiry_id(+order_no)`, 반품 `returns+return_no`, 상품 `products+product_id`, 당일 출고 `shipping_today`, 현황 `notifications`.
- `step`은 같은 `n`을 마지막 상태로 덮어쓰고, 줄마다 `n/total`(가장 최근 `total`)로 그린다. `kind: context`는 "사전 조회 · LLM 아님" 표시.
- 답변(`answer.text`)은 목록·굵게·인라인 코드만 그린다. 버튼은 `actions[]`(backend가 걸러 준 것)만 그리고, 누르면 해당 화면으로 이동만 한다.
- 비서가 만든 카드는 `origin === 'assistant'`로 판별(`created_by` 아님)하고 `requested_by`·`request_text`를 보여 준다.
- `approval_created`가 오면 메뉴 건수를 다시 읽고 알림을 띄운다. 대화는 메모리에만 둔다(1차, 대화 다시 열기는 2차).
- 남은 호출은 `turn_started`·`turn_done`의 `budget`. 가짜 모드는 `assistant_used`를 세지 않는다(4-2).

## 완료 기준 확인 (목 모드)

1. 로그인(owner) → 승인 대기 → APV-3 AP-01 **승인** → 실행 결과 4단계 표시, 문의 #5 후속 진행 중.
2. 주문 `ORD-20261204-0052` 상세 → 셀러 비서 T4 예시 → 단계 2/2 → APV-101 카드 생성 → 버튼으로 승인 카드 이동(비서 요청·요청 문장 표시).
3. APV-1 AP-06(시드 SD-37 견적 카드)은 `[단가]`·`[합계]` 빈칸을 채워야 승인 버튼이 켜진다.
4. staff 로그인은 승인·반려 버튼이 꺼진다.
