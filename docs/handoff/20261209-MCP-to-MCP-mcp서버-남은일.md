# 요청: MCP 서버(cs_mcp) 1차 남은 일

- 보내는 담당: MCP
- 받는 담당: MCP
- 작성일: 2026-12-09
- 상태: 완료  <!-- 대기 / 진행 / 완료 -->

## 왜 필요한가

작업 방식이 하위 세션으로 바뀌어 동작하는 지점에서 멈췄다. 다음 MCP 세션이 이어받을 수 있게 남긴다.

## 요청 내용

### 끝난 것
- `mcp/cs_mcp/`: stdio 서버(mcp 2.3 저수준 `Server`), 1차 도구 13개(이름·설명·입력 스키마 = mcp-도구-목록 2장), `{ok,data}`/`{ok:false,code,message,details}` 반환 + 실패 시 `isError`, `BACKEND_UNAVAILABLE`, `MCP_MOCK=1` 고정 응답(SD 데이터, 13개 모두), 실제 모드 httpx 호출(`X-Service-Token`·`X-Inquiry-Id`·`X-Run-Id`).
- `mcp/scripts/try_tools.py`: 공식 SDK stdio client로 tools/list 13개·2차 도구 5개 없음·실행 동작 5개 없음 확인 + 목 호출 14건 + 에러 4건(NOT_FOUND, PRECONDITION+AP-05, VALIDATION, 실행 동작 호출 NOT_FOUND) → 모두 PASS.
- `mcp/README.md`, `mcp/requirements.txt`.

### 남은 것 (1차-범위 4장 기준)
- 실제 backend(:8000) 연동 확인: `try_tools.py --real --inquiry-id <id>`. 2026-12-09 02:47 기준 backend 서버 미실행이라 3건 모두 `BACKEND_UNAVAILABLE`(연결 실패 처리 자체는 확인됨). backend `POST /api/agent-tools/{tool}` 13개가 커밋되면 다시 실행해 응답 모양이 mcp-도구-목록 2장과 같은지 확인.
- 결정-기록에 MCP 판단 추가(아래 "알려진 문제"의 1~3번) — 이번 커밋에는 넣지 못함(D 번호 충돌 방지 위해 메인 확인 후).
- agent-dev와 확인: `cwd=mcp/`로 `python -m cs_mcp` 실행, 실패 결과에 `isError: true`가 붙는 점.

### 알려진 문제 / 명세와 다른 점
1. FastMCP 대신 저수준 `Server` 사용: 설치된 mcp 2.3에는 `mcp.server.fastmcp`가 없고(`MCPServer`로 이름 변경), 함수 시그니처 기반 스키마로는 `additionalProperties:false`·`pattern`·enum을 문서 그대로 못 맞춤. 아키텍처 4장 "FastMCP 도구 18개" 문구와 다름.
2. enum만 있던 속성에 `"type":"string"` 추가, 약식 입력(`send_reply` 1~1000자, `notify_seller` title 60자, `add_inquiry_log` 300자)은 minLength/maxLength로 옮김. `get_product`·`get_return_request`·`calc_refund_amount`의 "둘 중 하나 필수" 조합은 스키마가 아니라 목/백엔드 검증으로 처리.
3. 입력 JSON Schema 검증은 목 모드에서만. 실제 모드는 backend가 검증(tool_calls 기록이 한 곳에 남게).
4. 목 데이터의 정수 ID(order_item_id 201/211/222/231/241, option 30~34 등)는 목용 값. 실제 seed 값과 다를 수 있음(문서 예시 값 15·41·42·16·221만 맞춤). 목 `send_reply`는 가드를 흉내 내지 않음(항상 sent).

## 처리 결과 (받은 쪽이 작성)

- 2026-12-09 MCP 하위 세션: "알려진 문제" 1~3은 결정-기록 D-023, 4(목 ID)는 목 데이터를 시드 값으로 맞추고 D-024로 기록(a734bd3, 8c859df). 아키텍처 문서 FastMCP 문구는 `20261209-MCP-to-메인-FastMCP-문구수정.md`로 요청. agent와 연결 확인 완료(`cwd=mcp/`, `python -m cs_mcp`, isError 처리) — `agent/tests/test_real_cs_mcp.py`. **남은 것: 실제 backend(:8000) 연동(`try_tools.py --real`)은 backend 커밋 후.**
- 2026-12-09 03:55 실제 backend(b313225) 연동 확인: `try_tools.py --real` 3건 PASS, agent E2E에서 도구 13개 중 SC가 쓰는 전부 ok. 완료.
