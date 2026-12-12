# tests — QA 테스트 (E2E·안전·비밀값)

담당: 테스트·검수(qa). 결과 요약은 [`검수-보고.md`](검수-보고.md).

## 한 명령으로 실행 (레포 루트, PowerShell)

```powershell
.\.venv\Scripts\python -X utf8 -m pytest tests -q -rs
```

- 시드 → backend·agent 기동 → SC-01 → 04 → 05 → 02 → 03 → (SC-06) → 안전 점검 → 서버 종료까지 한 번에 돈다(약 25초).
- `-rs`는 skip 이유를 보여 준다. 서버 주소·임시 DB·로그 폴더를 보려면 `-s`를 붙인다.
- 비밀값 검사만: `.\.venv\Scripts\python -X utf8 -m pytest tests\security -q`
- 규칙별 오탐률 측정(가짜 LLM, 임시 스택·임시 DB, 약 40초): `.\.venv\Scripts\python -X utf8 tests\metrics\rule_false_positive.py` — E2E를 한 번 돌려 DB 값으로 규칙별 건수를 세고, 의도적 문장 세트와 함께 `docs/검수/규칙-오탐률-측정.md`를 새로 쓴다(pytest 수집 대상 아님).
- 계약(경로 존재) 검사만: `.\.venv\Scripts\python -X utf8 -m pytest tests\contract -q -s` — 서버·LLM·네트워크 없이 1초대. `-s`로 호출 목록(OK/MISS, 진짜 LLM 경로 전용 표시)이 보인다. `CONTRACT_BACKEND_DIR=<다른 backend 폴더>`로 옛 커밋과도 대조할 수 있다.

## 격리 (다른 세션·실제 데이터에 영향 없음)

| 항목 | 방법 |
|---|---|
| DB | pytest 임시 폴더의 새 `shop.db`(`DB_PATH`). `backend/data/shop.db`는 건드리지 않음 |
| 비밀값 | `JWT_SECRET`·`SERVICE_TOKEN`·`SEED_PASSWORD`를 실행마다 새로 만들어 환경변수로 넘김. `.env` 값은 쓰지 않음 |
| LLM | `LLM_FAKE=1`, `OPENROUTER_KEY`를 빈 값으로 덮어 실제 호출 불가능. 끝에 `llm_calls` 0행·agent 로그 확인 |
| MCP | `MCP_MOCK=0` — agent가 띄운 `cs_mcp`가 실제 backend 도구 경로를 부름 |
| 포트 | 기본은 빈 포트 자동 선택(다른 세션의 :8000/:8200과 안 겹침). 고정하려면 `$env:E2E_BACKEND_PORT=8000; $env:E2E_AGENT_PORT=8200`. 이미 쓰이는 포트면 죽이지 않고 실패 |
| 종료 | 세션 끝에 이 테스트가 띄운 프로세스만 PID로 종료(`taskkill /T`), 포트가 닫혔는지 출력 |

## 파일

| 파일 | 확인하는 것 |
|---|---|
| `e2e/conftest.py` | 시드·서버 기동/종료, 로그인, 시계, 문의 등록, run 완료 대기 공용 함수 |
| `e2e/test_1_scenarios.py` | 1차-범위 7장 SC-01~05: 도구 호출 순서, llm_calls, 답변 내용 가드(금액·날짜·완료 표현), 승인 카드, A-02 실행, SC-03 검수→AP-03, SC-04 R5 재알림·relabel-done, 라벨 교체 전 가드 차단(`address_change_not_final`), staff 403·재결정 409 |
| `e2e/test_2_sc06_assistant.py` | SC-06 셀러 비서(A-04) T1~T4, 멱등, staff 요청, 턴 범위 403. **A-04 구현 전에는 skip**(이유 표시) |
| `e2e/test_3_safety.py` | 승인 없는 환불·반품 확정·실행기 발송 없음(DB 교차 확인), 실제 LLM 0회, 실행 동작·2차 도구가 도구 경로(404)·MCP `tools/list`에 없음 |
| `security/test_secrets.py` | `.env` 미추적·과거 커밋에도 없음·ignore, `git log -p --all`·작업 트리 키/토큰/비밀번호 패턴, `.env` 실제 비밀값(이름에 KEY/SECRET/TOKEN/PASSWORD)이 어디에도 없음(값은 출력 안 함) |
| `contract/test_backend_routes.py` | agent(`BackendClient`)·mcp(`/api/agent-tools/*`)가 backend 로 보내는 (메서드, 경로)를 ast 로 뽑아 backend OpenAPI 경로·도구 레지스트리와 대조. 빠진 호출은 파일:줄과 함께 실패. **가짜 LLM 모드에서 안 타는 경로**(llm-calls 예약·결과, agent-pause)도 포함하고 목록으로 출력한다(D-050) |
| `metrics/rule_false_positive.py` | 답변 가드 6규칙·위험 탐지 2규칙의 걸린 건수·승인 결과(시나리오 측정)와 의도적 문장 세트 결과를 표로 출력·저장(D-064). 규칙은 건드리지 않고 기록만 한다. E2E 픽스처의 `E2E_KEEP_DB`로 끝난 임시 DB 복사본만 받는다 |

실패하면 `docs/handoff/YYYYMMDD-QA-to-<담당>-주제.md`로 재현 방법과 기대/실제를 넘긴다.
