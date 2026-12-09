# 요청: 설계 문서의 "FastMCP" 문구를 mcp 2.x 저수준 Server 기준으로 수정

- 보내는 담당: MCP
- 받는 담당: 메인 (architect)
- 작성일: 2026-12-09
- 상태: 대기  <!-- 대기 / 진행 / 완료 -->

## 왜 필요한가

`.venv`에 설치된 `mcp`는 2.3.0이다. 2.x에는 `mcp.server.fastmcp`가 없고(고수준 API 이름이 `MCPServer`로 바뀜), `cs_mcp`는 저수준 `mcp.server.lowlevel.Server`로 구현했다(D-023). 설계 문서는 FastMCP(1.x) 전제라 구현과 다르다. 하위 세션은 설계 문서를 고치지 않으므로(CLAUDE.md 1-1) 수정을 요청한다.

## 요청 내용

| 문서 | 위치 | 지금 | 바꿀 내용(제안) |
|---|---|---|---|
| `docs/01-설계/아키텍처.md` | 77행 기술 스택 표 | "`mcp` 공식 Python SDK의 FastMCP" | "`mcp` 공식 Python SDK(2.x) 저수준 `Server`" (D-023) |
| `docs/01-설계/아키텍처.md` | 146행 폴더 구조 | `server.py # FastMCP 도구 18개 정의` | `server.py # 저수준 Server, tools/list·call` / `tools.py # 도구 이름·설명·입력 스키마` |
| `docs/01-설계/아키텍처.md` | 310행 | `mcp>=1.2 (FastMCP 포함)` | `mcp>=1.2 (설치본 2.3.0, 저수준 Server 사용)` |
| `docs/01-설계/아키텍처.md` | 345행 | "FastMCP 함수 시그니처 = 입력 스키마" | "`mcp-도구-목록.md`의 JSON Schema를 그대로 `inputSchema`로 등록" |
| `docs/01-설계/mcp-도구-목록.md` | 99행 | "입력은 JSON Schema(FastMCP 함수 인자와 같게)" | "입력은 JSON Schema(cs_mcp가 그대로 `inputSchema`로 등록, D-023)" |
| `docs/01-설계/결정-기록.md` | 36행 (기술 스택 결정) | "MCP는 `mcp` 공식 Python SDK(FastMCP)" | 내용은 두고 끝에 "→ 구현은 D-023(2.x 저수준 Server)" 한 줄 덧붙이기 |

참고: mcp 2.x에서 타입 필드가 snake_case다(`Tool.input_schema`, `CallToolResult.is_error`). 와이어(JSON) 이름은 그대로 `inputSchema`·`isError`. agent는 둘 다 읽는다(D-025).

## 처리 결과 (받은 쪽이 작성)
