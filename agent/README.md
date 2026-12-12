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

## A2A 입구와 A-05 (D-070, `docs/01-설계/a2a-연동.md`)
- `GET /.well-known/agent-card.json` — Agent Card(주소는 `.env`의 `A2A_PUBLIC_URL`, 없으면 요청 주소 기준).
- `POST /a2a/agora` — JSON-RPC `message/send`. **`X-Service-Token` 필요**(로컬 리스너가 붙인다). 받은 글로 A-05를 한 번 돌려 Task(`completed`)와 답을 돌려주고, 같은 `contextId`면 최근 8개 메시지를 이어 기억한다(메모리).
- A-05는 읽기 도구 3개(`list_docs`·`search_docs`·`read_doc`, `docs_tools.py`)만 쓴다. 허용 경로(README, docs/00-기획·01-설계·발표·devlog, backend/app, agent/cs_agent, mcp/cs_mcp, tests)만 읽고 `.env`·`*.db`·`backend/data`·`.git`·`logs`·`..`·절대경로는 거부, 키·토큰 패턴 줄은 가린다. 답변은 나가기 전에 키·`.env` 값·로컬 절대 경로를 가린다.
- 폭주 방지(전부 코드 규칙, `[[END]]` 미사용): 인사·감사·이모지뿐이면 LLM 안 부르고 `noReply`, 대화당 최대 20턴(마지막은 마무리 안내), 분당 6개·같은 대화 연속 답장 간격 5초, 받은 말·내 답이 최근 4개와 유사도 0.85 이상이면 종료. 환경변수 `A2A_MAX_TURNS`·`A2A_RATE_PER_MIN`·`A2A_MIN_GAP_SEC`·`A2A_SIMILARITY`·`A05_MAX_LLM_CALLS`(기본 4).
- 가짜 LLM(`LLM_FAKE=1`): `search_docs` → `read_doc` → 문서 줄을 인용한 답(모르면 "확인하지 못했습니다"). 실제 LLM 모드의 예약은 `external`(backend 요청서 `20261212-MCP-to-백엔드-A05외부응대예약.md` 전에는 한도 안내문으로 답함).
- `a2a_listener.py` — 선택. `A2A_ENABLED=1`일 때만. Agora SSE의 `a2a_message`만 받아 로컬 `/a2a/agora`로 넘기고 `SendMessage`로 답, 답이 없으면 `CancelTask`+`noReply`. 켜는 법: `.env`에 `A2A_ENABLED=1`, `AGORA_URL`, `AGORA_HANDLE`, `AGORA_TOKEN`을 채우고 agent 서버를 띄운 뒤 `cd agent; ..\.venv\Scripts\python -m cs_agent.a2a_listener`. Agora 규격(SSE `a2a_message`, `POST /a2a`의 `SendMessage`·`CancelTask`, `A2A-Version: 1.0`)은 공개 예제 README 기준이다. `message.created`·`a2a_reply`는 무시하고 taskId 중복은 한 번만 처리한다. 끊기면 3초 뒤 재접속. 반응 이모지·`end_conversation`(MCP)은 2차.
- 테스트 `test_a2a.py`: 경로 탈출·민감 파일 거부, 비밀값 마스킹, 인사·감사 무응답, 속도·턴·반복, Agent Card 모양, message/send 왕복(가짜 LLM), 리스너(가짜 Agora).

## POST /compare — 개발용 모델 비교 (D-076)
`X-Service-Token` 필요. 요청 `{message(1~4000자), thinking_budget(0~8192, 기본 1024, 0=생각 끔)}`. `LLM_MODELS`의 `custom:` 항목(최대 2개)에 같은 메시지를 `asyncio.gather`로 동시에 보낸다(도구·이전 대화·시스템 프롬프트 없음). 응답 `{results:[{model,label,ok,answer,thinking,elapsed_sec,tokens,chars} | {model,label,ok:false,error_code,error_message}]}`. 한쪽이 실패해도 다른 쪽은 정상. 호출마다 backend에 예약(`external`, `custom:이름`)·PATCH 보고(custom 일일 상한 초과 → 그 모델만 `daily_limit`). 모델별 타임아웃 120초, 재시도 없음. `LLM_FAKE=1`이면 모델을 부르지 않고 가짜 답·생각·시간(메시지에 `오류테스트`가 있으면 두 번째 모델만 timeout). 구현은 `compare.py`.
- 생각 길이 전달 방식은 `.env`의 `LLM_CUSTOM_<이름>_THINKING_MODE`: `chat_template`(기본: `chat_template_kwargs.enable_thinking` + `thinking_budget`), `budget_field`(`thinking_budget`만), `none`(보내지 않음). 서버가 거절하면(400) `bad_request`로 알리고 파라미터를 빼고 다시 보내지 않는다. 라벨은 `LLM_CUSTOM_<이름>_LABEL`(없으면 이름 첫 글자 대문자).
- 생각 과정: 응답 `reasoning_content`(없으면 `reasoning`)를 쓰고, 없으면 본문 `<think>…</think>`를 `thinking`으로 떼어 `answer`에서 뺀다. `tokens`는 `usage.completion_tokens`(없으면 null).

