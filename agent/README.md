# agent — A-01 CS 처리 에이전트 서비스 (:8200)

> 작업 중(1차). 남은 일은 `docs/handoff/20261209-MCP-to-MCP-에이전트-남은일.md`.

## 구조 (`cs_agent/`)
| 파일 | 하는 일 |
|---|---|
| `server.py` | FastAPI `POST /runs`(X-Service-Token, 202/중복 200), `GET /health` |
| `worker.py` | 순차 큐 1개(run_id 중복 거부) |
| `loop.py` | running 보고 → 컨텍스트 → MCP 세션 → LLM/도구 라운드(최대 `AGENT_MAX_LLM_CALLS`) → succeeded/failed 보고 |
| `fake_llm.py` | `LLM_FAKE=1` 가짜 LLM. 1차-범위 5-2 키워드 → 5-3 고정 도구 순서 |
| `llm.py` | OpenRouter(`:free`·`openrouter/free`만, 예약 후 호출, 예비 모델 1회, 429 두 번이면 agent-pause, SDK 재시도 끔). **1차에서는 호출하지 않음** |
| `mcp_session.py` | `python -m cs_mcp`(cwd `mcp/`)를 stdio 자식으로, `CS_INQUIRY_ID`·`CS_RUN_ID` 전달, tools → OpenAI tools |
| `backend.py` | `/api/internal/*` 호출 |
| `prompts/` | 시스템 프롬프트(`system.md`), `<context>`/`<customer_message>`/`<tool_result>` 감싸기, 태그 흉내 무력화 |

## 실행
```powershell
cd C:\shop-cs-agent\agent; ..\.venv\Scripts\python -m uvicorn cs_agent.server:app --port 8200
```
루트 `.env`를 읽는다. 필수: `SERVICE_TOKEN`. `LLM_FAKE`(기본 1). `LLM_FAKE=0`이면 `OPENROUTER_KEY`, `LLM_MODELS`(모두 `:free` 또는 `openrouter/free`, D-021) 필수.

## 테스트 (실제 LLM·backend 호출 없음)
```powershell
cd C:\shop-cs-agent\agent; ..\.venv\Scripts\python -m pytest -q tests
```
67개. 모두 `LLM_FAKE=1`(또는 목 HTTP), 실제 OpenRouter·backend 호출 0회.

| 파일 | 확인하는 것 |
|---|---|
| `test_fake_scenarios.py` | MCP 스텁(`stub_mcp_server.py`, stdio 자식) + `FakeBackend`로 SC-01~05 도구 순서·llm_calls, 실패 시 SKIPPED→needs_human, 미매칭 Q-07, 상한(E-05) |
| `test_real_cs_mcp.py` | **실제 `cs_mcp`**(`python -m cs_mcp`, `MCP_MOCK=1`)로 SC-01~05 순서와 값(시드와 같은 ID) |
| `test_server.py` | `POST /runs` 401/422/202/중복 200, `GET /health`, 큐 순차 처리, 시작 시 설정 검사 |
| `test_llm.py` | `llm.py` — httpx2 MockTransport로 예비 모델 1회, 429 두 번 → pause, 예약 거부·예약 API 없음 → 호출 안 함, 무료 아닌 모델 거부, `openrouter/free` 허용(D-021) |
