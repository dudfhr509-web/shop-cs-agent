# backend — FastAPI + SQLite (1차 범위)

담당: 백엔드. 기준 문서: `docs/01-설계/1차-범위.md` 3장, `api-spec.md`, `mcp-도구-목록.md`, `db-스키마.md`.

## 실행 (Windows PowerShell, 레포 루트 기준)

```powershell
.\.venv\Scripts\python -m pip install -r backend\requirements.txt   # 처음 한 번
.\.venv\Scripts\python backend\seed\seed.py                         # DB 새로 만들기(서버를 끄고 실행)
cd backend; ..\.venv\Scripts\python -m uvicorn app.main:app --port 8000
```

- 루트 `.env`를 읽는다(`python-dotenv`). 필요한 값: `JWT_SECRET`, `SERVICE_TOKEN`(비면 시작 실패), `SEED_PASSWORD`(시드), 선택 `DB_PATH`(기본 `backend/data/shop.db`), `AGENT_URL`(기본 `http://localhost:8200`), `APP_NOW`(고정 시각).
- API 문서: http://localhost:8000/docs
- 로그인: `POST /api/auth/login {"username": "owner" | "staff", "password": <.env SEED_PASSWORD>}` → `token`을 `Authorization: Bearer`로.

## 테스트

```powershell
cd backend; ..\.venv\Scripts\python -m pytest tests -q
```

- 임시 DB에 시드를 넣고, `JWT_SECRET`·`SERVICE_TOKEN`·비밀번호는 테스트가 매번 새로 만든다(`.env` 값을 쓰지 않음).
- agent 서비스 호출은 가짜로 바꾸고, 테스트가 가짜 LLM과 같은 순서로 도구 경로를 직접 부른다(LLM·네트워크 호출 0).
- `test_scenarios.py`: SC-01·04·05·02·03·06 순서로 이어서(1차-범위 7장 backend 몫). `test_common.py`: 인증 3종, 도구 경로 404/403/409/422, 답변 가드, agent 연결 실패.
- `test_assistant.py`: A-04 셀러 비서 단위 확인(범위 헤더, `NOT_REQUESTED`, `not_in_profile`, 마스킹, 답변 검사·버튼 필터, 턴당 1장, `inspection_first`, `MAX_LLM_CALLS`, 실패·연결 실패, 규칙 모드, `after` 폴링).

## 다른 세션이 실제 backend에 붙을 때

| 누가 | 경로 | 헤더 |
|---|---|---|
| agent(:8200) | `GET /api/internal/inquiries/{id}/context`, `PATCH /api/internal/agent-runs/{run_id}`, `GET /api/internal/assistant-turns/{id}/context`, `PATCH /api/internal/assistant-turns/{id}` | `X-Service-Token: <.env SERVICE_TOKEN>` |
| cs_mcp (A-01) | `POST /api/agent-tools/{도구 이름}` (13개) | `X-Service-Token`, `X-Inquiry-Id`, `X-Run-Id`(선택) |
| cs_mcp (A-04 `assistant`) | `POST /api/agent-tools/{도구 이름}` (12개: 재사용 8 + `search_orders`·`list_pending_approvals`·`get_approval`·`list_delayed_shipments`) | `X-Service-Token`, `X-Assistant-Turn-Id` |
| frontend | 그 밖의 `/api/*` 24개(비서 `POST /api/assistant/turns`, `GET /api/assistant/turns/{id}/events?after=` 포함) | `Authorization: Bearer <JWT>` |

- 범위 헤더는 `X-Inquiry-Id`·`X-Assistant-Turn-Id` 중 **하나만**(둘 다·둘 다 없음 422). 프로필 밖 도구는 403 `details.reason: not_in_profile`.
- 비서 턴: `POST /api/assistant/turns`(202)가 사전 조회까지 하고 `POST {AGENT_URL}/assistant-turns`를 3초 타임아웃으로 부른다. `LLM_FAKE=1`이면 `mode: fake`, A-04 몫(`ASSISTANT_DAILY_LIMIT`, 기본 12)이 없으면 `mode: rule`(agent 안 부름). 단계 이벤트는 backend만 낸다(D-036).

- 문의 등록(`POST /api/inquiries`)은 커밋 후 `POST {AGENT_URL}/runs`를 3초 타임아웃으로 부른다. agent가 꺼져 있으면 201 + `agent_error: "AGENT_UNAVAILABLE"`, run `failed`(D-029).
- 도구 경로에 셀러 JWT를 쓰면 401, 셀러 API에 서비스 토큰을 쓰면 401(D-004).
- 도구 응답은 `mcp-도구-목록.md` 2장 출력 그대로(래퍼 없음). 에러는 `{"error": {code, message, details}}`.

## 구조

```
app/
  main.py            앱, CORS(:5173), 에러 형식, 시작 시 비밀값 확인 + schema 적용
  config.py db.py clock.py auth.py errors.py policy.py templates.py common.py
  routers/
    auth_api.py      POST /api/auth/login, GET /api/auth/me
    inquiries.py     GET/POST /api/inquiries, GET /api/inquiries/{id}, GET /api/customers
    approvals.py     GET /api/approvals, GET /api/approvals/{id}, POST /api/approvals/{id}/decision
    orders.py        GET /api/orders/{no}, POST .../relabel-done, GET /api/returns, POST .../inspection,
                     GET /api/products, GET /api/products/{id}, GET /api/shipping/today
    clock_api.py     GET/PUT /api/clock
    notifications.py GET /api/notifications, POST /api/monitor/run
    internal.py      GET .../context, PATCH .../agent-runs/{run_id}
    agent_tools.py   POST /api/agent-tools/{tool_name} × 13
  services/
    executor.py      A-02 승인 실행기(AP-01/03/06). 실행 동작은 여기만 있고 HTTP 경로 없음
    approvals.py     카드 생성 공용(create_approval, 검수→AP-03, 가드→AP-06), 카드 상세
    guard.py         답변 가드 사유 5개
    refund.py        환불 계산(도구와 AP-03 공용)
    monitor.py       A-03 R5만
    agent_client.py  agent POST /runs, POST /assistant-turns 호출
    assistant.py     A-04 턴: 예산·모드, 사전 조회, step 이벤트, 답변 검사, 버튼 필터, 규칙 답변
    delays.py        지연 배송 판정(미출고 2영업일 초과, 정체 24시간)
```

## 1차 범위와 명세 차이 (결정-기록)

- D-026 문의 상세 `returns` = 이 문의의 반품 + 이 문의 주문의 반품.
- D-027 R5(a) 요약은 평일 15:30~16:00에만. 16:30 이후는 R5(b) 재알림만.
- D-028 1차 밖(반려, AP-01 수정 후 승인, AP-02/04/05, `customer_damage`·교환 검수)은 422 `details.reason = "not_in_phase1"`. `expected_state` 재검증(E-06)은 2차.
- D-029 문의 등록은 COMMIT 후 agent 호출.
- D-032 AP-03 금액 수정 사유는 `edits.edit_reason`, 가드 차단 시 pending AP-06이 있으면 그 카드에 연결.
- D-043 A-04 구현 해석(카드 제목, 마스킹 zip 제거, running 단계 별도 커밋, 기존 카드 반환도 `approval_created`, 문의 없는 AP-06은 `purpose: notice`).
- 2차 엔드포인트(`/api/health`, `DELETE /api/clock`, 대시보드 등)는 없다.
