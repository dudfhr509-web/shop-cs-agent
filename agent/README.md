# agent — A-01 CS 처리 + A-04 셀러 비서 에이전트 서비스 (:8200)

> 1차: SC-01~05(A-01), SC-06(A-04) 가짜 LLM. 요청서 `docs/handoff/20261209-메인-to-MCP-A04셀러비서.md`.

## 구조 (`cs_agent/`)
| 파일 | 하는 일 |
|---|---|
| `server.py` | FastAPI `POST /runs`·`POST /assistant-turns`(X-Service-Token, 202/중복 200), `GET /health`(`current_run_id`·`current_turn_id`) |
| `worker.py` | 순차 큐 1개, A-01 run이 기다리는 A-04 턴보다 먼저(id 중복 거부) |
| `loop.py` | running 보고 → 컨텍스트 → MCP 세션 → LLM/도구 라운드(최대 `AGENT_MAX_LLM_CALLS`) → succeeded/failed 보고 |
| `assistant_loop.py` | A-04 턴: running 보고 → `GET …/assistant-turns/{id}/context` → cs_mcp(`CS_MCP_PROFILE=assistant`) → 라운드 최대 `ASSISTANT_MAX_LLM_CALLS`(3) → `{succeeded, answer, actions}` / 상한이면 `answer: null` + `MAX_LLM_CALLS` / 실패 코드 `LLM_LIMIT`·`LLM_RATE_LIMITED`·`LLM_ERROR`·`INTERNAL`. 단계 이벤트는 backend가 냄 |
| `fake_assistant.py` | A-04 가짜 LLM. 1차-범위 5-4(T4 request_detected > T2 반품 > T3 지연 > T1 승인 > 미매칭), SC-06 합계 llm 8 |
| `fake_llm.py` | `LLM_FAKE=1` 가짜 LLM. 1차-범위 5-2 키워드 → 5-3 고정 도구 순서 |
| `llm.py` | OpenRouter(`:free`·`openrouter/free`만, `custom:이름` 개인 OpenAI 호환 엔드포인트 예외(D-069, 아래), 예약 후 호출, 예비 모델 1회, 429 두 번이면 agent-pause, SDK 재시도 끔). **1차에서는 호출하지 않음** |
| `mcp_session.py` | `python -m cs_mcp`(cwd `mcp/`)를 stdio 자식으로. A-01 `CS_MCP_PROFILE=inquiry` + `CS_INQUIRY_ID`·`CS_RUN_ID`, A-04 `assistant` + `CS_ASSISTANT_TURN_ID`. tools → OpenAI tools |
| `backend.py` | `/api/internal/*` 호출 |
| `prompts/` | A-01 `system.md`, A-04 `assistant.md`(1차 초안), `<context>`/`<customer_message>`/`<page_context>`/`<seller_message>`/`<history>`/`<tool_result>` 감싸기, 태그 흉내 무력화, 실제 LLM 답변 끝 `<actions>[…]</actions>` 분리 |

## 실행
```powershell
cd C:\shop-cs-agent\agent; ..\.venv\Scripts\python -m uvicorn cs_agent.server:app --port 8200
```
루트 `.env`를 읽는다. 필수: `SERVICE_TOKEN`. `LLM_FAKE`(기본 1). `LLM_FAKE=0`이면 `OPENROUTER_KEY`, `LLM_MODELS`(모두 `:free` 또는 `openrouter/free`, D-021) 필수.

## 테스트 (실제 LLM·backend 호출 없음)
```powershell
cd C:\shop-cs-agent\agent; ..\.venv\Scripts\python -m pytest -q tests
```
102개. 모두 `LLM_FAKE=1`(또는 목 HTTP), 실제 OpenRouter·backend 호출 0회.

| 파일 | 확인하는 것 |
|---|---|
| `test_fake_scenarios.py` | MCP 스텁(`stub_mcp_server.py`, stdio 자식) + `FakeBackend`로 SC-01~05 도구 순서·llm_calls, 실패 시 SKIPPED→needs_human, 미매칭 Q-07, 상한(E-05) |
| `test_real_cs_mcp.py` | **실제 `cs_mcp`**(`python -m cs_mcp`, `MCP_MOCK=1`)로 SC-01~05 순서와 값(시드와 같은 ID) |
| `test_server.py` | `POST /runs` 401/422/202/중복 200, `GET /health`, 큐 순차 처리, 시작 시 설정 검사 |
| `test_assistant.py` | A-04: SC-06 T1~T4 도구 순서·llm_calls(2/3/1/2 = 8)·답변·버튼(실제 cs_mcp assistant 목), 맥락 없는 T4·이름 없는 T2 → 1회, `NOT_REQUESTED` → 답변으로 종료, 상한 → `answer: null`, LLM 실패 코드, 큐 A-01 우선, `POST /assistant-turns` |
| `test_custom.py` | `custom:` — 로컬 가짜 OpenAI 호환 서버로 `.env` 주소·키·모델 사용, `:free` 검사 면제 범위, 도구 미지원 400 → 예비 1회, 429 정책, 일일 상한, 키·주소 마스킹 |
| `test_llm.py` | `llm.py` — httpx2 MockTransport로 예비 모델 1회, 429 두 번 → pause, 예약 거부·예약 API 없음 → 호출 안 함, 무료 아닌 모델 거부, `openrouter/free` 허용(D-021) |

## custom: 개인 엔드포인트 (D-069)
`LLM_MODELS=custom:qwen,custom:gemma`처럼 적으면 `.env`의 `LLM_CUSTOM_<이름>_BASE_URL`(…/v1), `_API_KEY`, `_MODEL`로 OpenAI 호환 API를 부른다. `custom:` 항목만 `:free` 검사를 면제하고 OpenRouter 모델은 계속 무료만. custom만 쓰면 `OPENROUTER_KEY`는 필요 없다. 앞 2개만 쓰고(기본+예비 1회), 도구 호출(tools)을 거절하면(HTTP 400) 경고 로그를 남기고 예비로 1회 넘긴다. 예약은 `custom:이름`으로, 결과 보고·`models_used`에는 실제 모델 이름. 일일 상한 `LLM_CUSTOM_DAILY_LIMIT`(기본 200)은 backend 예약이 정식, agent는 프로세스 안 안전망으로 한 번 더 막는다. 주소·키는 로그·오류 문구에 내지 않는다.
