# 요청: PATCH /api/internal/llm-calls/{id}에 실제 라우팅된 모델명(model) 저장

- 보내는 담당: MCP·에이전트
- 받는 담당: 백엔드
- 작성일: 2026-12-09
- 상태: 완료  <!-- 대기 / 진행 / 완료 -->

## 왜 필요한가
`LLM_MODELS`에 `openrouter/free`를 쓰면 예약(`POST /llm-calls`) 때는 별칭만 알 수 있어 `llm_calls.model`에 별칭만 남는다. OpenRouter 응답의 `model` 필드가 실제로 답한 모델이다. agent는 이제 결과 보고 때 그 값을 보낸다(별칭과 다를 때만).

## 요청 내용
- `LlmResultIn`에 `model: str | None`(1~200자) 추가. 값이 있으면 `UPDATE llm_calls SET model = ?`로 덮어쓴다. 없으면 기존 동작.
- 지금은 `BaseModel` 기본 동작(모르는 필드 무시)이라 agent가 `model`을 보내도 오류 없이 버려진다. 그래서 순서와 상관없이 배포 가능.
- `agent_runs.models_used`·`assistant_turns.models_used`는 agent가 이미 **실제 모델명**으로 채워 보낸다(변경 필요 없음).

## (API 요청이면) 요청·응답 예시
```json
PATCH /api/internal/llm-calls/12
{ "result": "ok", "model": "google/gemma-4-31b-it:free" }
→ { "id": 12, "result": "ok" }
```

## 처리 결과 (받은 쪽이 작성)
`LlmResultIn.model`(1~200자, 선택) 추가. 값이 있으면 `llm_calls.model`을 덮어쓰고 없으면 기존 값 유지. 테스트 `test_llm_calls.py`. (D-054 묶음, 서버 재시작 필요)
