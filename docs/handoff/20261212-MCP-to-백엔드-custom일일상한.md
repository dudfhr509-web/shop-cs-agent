# 요청: llm-calls 예약에서 `custom:` 모델을 OpenRouter 한도와 따로 센다 (D-069)

- 보내는 담당: MCP·에이전트
- 받는 담당: 백엔드
- 작성일: 2026-12-12
- 상태: 완료  <!-- 대기 / 진행 / 완료 -->

## 왜 필요한가
agent가 `LLM_MODELS`에 `custom:qwen` 같은 개인 엔드포인트를 쓸 수 있게 됐다(agent `llm.py`). 예약(`POST /api/internal/llm-calls`)은 `model`에 `custom:qwen`을 그대로 보낸다. 지금 backend는 모든 예약을 하루 전체(`LLM_DAILY_LIMIT` 45)·몫별 한도에 섞어 세므로, 개인 서버 호출이 OpenRouter 무료 한도를 갉아먹고 반대로 OpenRouter 한도가 차면 개인 서버도 막힌다.

## 요청 내용
- `reserve_llm_call`에서 `body.model`이 `custom:`으로 시작하면 `daily_limit`·`agent_limit`·`assistant_limit`·`reserve_limit` 검사를 하지 않고, 대신 `custom` 전용 검사만 한다: 오늘(KST) `model LIKE 'custom:%'`인 `llm_calls` 수 < `LLM_CUSTOM_DAILY_LIMIT`(기본 200). 한도 도달 시 `{allowed:false, reason:"custom_daily_limit", used_today, limit}`.
- 반대로 OpenRouter 모델 예약의 `count()`(일일·몫별)에서는 `custom:%` 행을 뺀다(`AND model NOT LIKE 'custom:%'`).
- `PATCH /api/internal/llm-calls/{id}`의 `model`(실제 모델 이름) 저장은 기존 요청서(20261209-MCP-to-백엔드-llm-calls실제모델기록)와 같다. 이때 `custom:` 행의 `model`이 실제 이름으로 바뀌면 위 `LIKE` 집계에서 빠지므로, 집계용으로 `llm_calls`에 `provider TEXT`(`openrouter`|`custom`) 컬럼을 두거나, PATCH가 `model`을 덮어쓰지 않고 별도 `actual_model` 컬럼에 쓰는 쪽을 권한다(백엔드 판단).
- 가짜 LLM 모드는 예약을 부르지 않으므로 영향 없다. agent도 같은 한도를 프로세스 안에서 한 번 더 막는다(재시작하면 초기화되는 안전망).

## 처리 결과 (받은 쪽이 작성)
`model`이 `custom:`으로 시작하면 `LLM_CUSTOM_DAILY_LIMIT`(기본 200)만 검사(`custom_daily_limit`, 전체·몫·중지 검사 안 함). 집계는 `llm_calls.provider`(`openrouter`|`custom`) 컬럼으로 하고 예약 때 정해 PATCH가 `model`을 실제 이름으로 덮어써도 바뀌지 않음. OpenRouter 예약·A-04 예산(`assistant_used`)은 `provider='openrouter'`만 센다. 기존 DB는 시작 시 마이그레이션(custom:% 행은 custom으로). (D-075)
