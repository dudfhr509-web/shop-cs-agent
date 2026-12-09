# cs_mcp — shop-cs-agent MCP 서버

A-01(CS 에이전트)·A-04(셀러 비서)에게 도구를 주는 stdio MCP 서버. 도구 1개 = backend `POST /api/agent-tools/{도구 이름}` 1개.
DB에 직접 접근하지 않는다. 기준 문서: `docs/01-설계/mcp-도구-목록.md`, `api-spec.md` 6장, `아키텍처.md` 3·9장, `1차-범위.md` 4장.

## 실행

루트 `.venv`를 같이 쓴다(`mcp/requirements.txt`: mcp 2.x, httpx, python-dotenv, jsonschema).

```powershell
# 확인 스크립트 (공식 SDK stdio client로 서버를 띄워 tools/list + 호출)
.venv\Scripts\python.exe mcp\scripts\try_tools.py            # MCP_MOCK=1, backend 없이
.venv\Scripts\python.exe mcp\scripts\try_tools.py -v         # 결과 전체 출력
.venv\Scripts\python.exe mcp\scripts\try_tools.py --real --inquiry-id 1   # 실제 backend(:8000), 조회 도구만
.venv\Scripts\python.exe mcp\scripts\try_tools.py --profile assistant          # A-04 프로필 12개, 목
.venv\Scripts\python.exe mcp\scripts\try_tools.py --profile assistant --real --turn 3   # 실제 backend, 턴이 running이어야 함

# 서버 단독 실행 (보통은 agent가 자식 프로세스로 띄운다)
cd mcp
..\.venv\Scripts\python.exe -m cs_mcp
```

agent에서 띄울 때: `StdioServerParameters(command=<python>, args=["-m", "cs_mcp"], cwd="<루트>/mcp", env={...})`.
`cwd`를 `mcp/`로 두거나 `PYTHONPATH`에 `mcp/`를 넣어야 `cs_mcp`가 import된다.

### 환경변수

| 이름 | 설명 |
|---|---|
| `MCP_MOCK` | `1`이면 backend를 부르지 않고 고정 응답(시나리오 SD 데이터). 기본 0 |
| `BACKEND_URL` | 기본 `http://localhost:8000` |
| `SERVICE_TOKEN` | `X-Service-Token`. 실제 모드에서 비어 있으면 시작 시 종료(코드 2) |
| `CS_MCP_PROFILE` | `inquiry`(기본, A-01) / `assistant`(A-04). 도구 목록과 범위 헤더가 바뀐다(D-037) |
| `CS_INQUIRY_ID` | `inquiry` 프로필의 `X-Inquiry-Id`. 없으면 시작 시 종료(코드 2) |
| `CS_RUN_ID` | `X-Run-Id`(있을 때만) |
| `CS_ASSISTANT_TURN_ID` | `assistant` 프로필의 `X-Assistant-Turn-Id`(이때 `X-Inquiry-Id`·`X-Run-Id`는 안 붙임). 없으면 시작 시 종료 |

루트 `.env`를 python-dotenv로 읽지만, 부모 프로세스(agent)가 넘긴 환경변수가 우선한다.

## 프로필 (mcp-도구-목록 1-2)

| 프로필 | 1차 `tools/list` |
|---|---|
| `inquiry` | 아래 13개 (19~22번 없음) |
| `assistant` | 재사용 8개(`get_order`, `get_shipment`, `get_product`, `search_product_faq`, `get_return_request`, `check_return_eligibility`, `calc_refund_amount`, `create_approval` — 설명만 비서용) + 신규 `search_orders`, `list_pending_approvals`, `get_approval`, `list_delayed_shipments` = **12개**. 발송·변경·기록 도구 없음 |

프로필에 없는 도구를 부르면 `NOT_FOUND`. backend도 범위 헤더로 다시 검사한다(`not_in_profile`).

## 도구 (inquiry 프로필, 1차 13개)

| # | 도구 | 구분 | 쓰는 SC |
|---|---|---|---|
| 2 | `get_order` | 조회 | SC-02, SC-04 |
| 3 | `get_shipment` | 조회 | SC-01 |
| 4 | `get_product` | 조회 | SC-05 |
| 5 | `search_product_faq` | 조회 | SC-05 |
| 6 | `get_return_request` | 조회 | SC-03 |
| 7 | `check_return_eligibility` | 계산 | SC-02 |
| 8 | `calc_refund_amount` | 계산 | SC-03 |
| 9 | `update_shipping_address` | 변경(자동, 발송 후는 거부 → AP-05) | SC-04 |
| 13 | `create_approval` | 승인 초안(카드만 만들고 실행 안 함) | SC-02, SC-05 |
| 14 | `send_reply` | 알림(가드에 걸리면 AP-06 카드) | 전부 |
| 16 | `notify_seller` | 알림 | SC-03 |
| 17 | `add_inquiry_log` | 기록 | SC-01, SC-04 |
| 18 | `set_inquiry_status` | 기록 | 전부 |

- 이름·설명·입력 스키마는 `mcp/cs_mcp/tools.py`에 문서 그대로. enum 속성에 `"type": "string"`만 덧붙였다(OpenAI tools 호환).
- 2차 도구(`find_orders`, `cancel_order`, `create_return_request`, `schedule_pickup`, `send_sms`)와 실행 동작 5개(`execute_refund`, `confirm_return`, `confirm_exchange`, `convert_cancel_to_return`, `request_carrier_address_change`)는 목록에 **없다**. 호출하면 `NOT_FOUND`.

## 반환 형식

텍스트 콘텐츠 1개, 내용은 JSON 문자열. 실패면 `isError: true`도 함께.

```json
{ "ok": true, "data": { "...": "backend 200 응답 본문 그대로" } }
{ "ok": false, "code": "PRECONDITION", "message": "...", "details": { "order_status": "shipped", "suggest_approval": "AP-05" } }
```

- 코드: backend `error.code` 그대로(`VALIDATION`, `FORBIDDEN`, `RISK_HOLD`, `NOT_FOUND`, `PRECONDITION`, `CONFLICT`, `INTERNAL` …). 에러 본문이 0-2 형식이 아니면 HTTP 상태로 추정(401→`UNAUTHORIZED`, 403→`FORBIDDEN`, 404→`NOT_FOUND`, 409→`PRECONDITION`, 422→`VALIDATION`, 그 외 `INTERNAL`).
- 연결 실패·시간 초과(15초): `BACKEND_UNAVAILABLE`.
- 설명문·지시문은 덧붙이지 않는다.

## 목 모드 (`MCP_MOCK=1`)

- `cs_mcp/mock.py`. SD-10~16(상품·FAQ), SD-20~28(주문·배송), SD-29(반품) 기준 고정 데이터. 상태를 저장하지 않는다(같은 입력 → 같은 출력).
- "현재 시각"은 주문마다 그 시나리오의 문의 시각(`1차-범위.md` 2-3). 예: SC-01 주문 `hours_since_last_event` 1.6, SC-02 `days_since_delivery` 2.
- `check_return_eligibility`, `calc_refund_amount`(SC-03 → 10,000원), `update_shipping_address`(`packed` → `after_relabel`, 발송 후 → 409 `PRECONDITION` + `suggest_approval: AP-05`)는 문서 규칙대로 계산한다.
- `send_reply`는 가드를 흉내 내지 않고 항상 `sent: true`. 가드는 backend에서 확인한다.
- 입력은 목 모드에서만 JSON Schema로 검증(`VALIDATION`, `details.fields`). 실제 모드는 backend가 검증한다.
- ID·주소·시각·스펙은 `backend/seed/seed.py` 시드 값과 같다(D-024). 목은 상태를 저장하지 않고, 목 `send_reply`는 가드를 흉내 내지 않는다(항상 sent).

## 파일

```
mcp/
├─ cs_mcp/
│  ├─ __main__.py   # python -m cs_mcp
│  ├─ server.py     # 저수준 Server(on_list_tools/on_call_tool) + stdio
│  ├─ tools.py      # 도구 17개 이름·설명·inputSchema, 프로필별 목록(tools_for)
│  ├─ backend.py    # httpx 호출 + 에러 변환
│  ├─ mock.py       # MCP_MOCK=1 고정 응답
│  ├─ config.py     # .env 로드, 설정
│  └─ result.py     # {ok, data} / {ok:false, code, message, details}
├─ scripts/try_tools.py
└─ requirements.txt
```

## A-04 목 응답 (`assistant` 프로필)
- 신규 4개는 mcp-도구-목록 19~22번 예시 = SC-06 시계(12/09 16:10) 값: 승인 대기 SD-37(id 1) 1장, 지연 배송 2건(`ORD-20261204-0052` 미출고 3영업일, `ORD-20261207-0071` 대전HUB 30.7시간), `search_orders("이수아")` → `RT-1209-0007` 회수 대기.
- SC-06 주문·고객(C-106~108, 주문 6·7, 주문 상품 7·8, 송장 `HB-6120-4471-0171`, 문의 1, 카드 1)도 시드(dae5755) 값과 같다(D-024).
- `get_order`는 assistant 범위 마스킹(전화 `010-****-0107`, 주소 시·구까지). `create_approval`은 `order_no` 필수, AP-06은 `approval_id: 7` 예시. `request_detected`를 모르므로 `NOT_REQUESTED`는 흉내 내지 않는다(backend가 판단).
