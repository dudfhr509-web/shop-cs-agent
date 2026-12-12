"""정적 계약 검사 2: backend→agent, 리스너→agent, 프론트→backend 호출 경로가 받는 쪽에 있는지.

test_backend_routes.py 는 agent·mcp → backend 를 본다. 여기서는 나머지 방향을 같은 방식(코드만 읽기, 서버·LLM·네트워크 없음)으로 본다.
- backend/app/services/agent_client.py 의 `{agent_url}/runs`·`/assistant-turns`·`/compare` ↔ agent/cs_agent/server.py 의 라우트
- agent/cs_agent/a2a_listener.py 의 `{agent_url}/a2a/agora` ↔ agent 라우트 (Agora 쪽 `POST {AGORA_URL}/a2a` 는 외부라 제외)
- frontend/src/api/index.ts 의 `http('METHOD', '/path')` (실제 모드) ↔ backend OpenAPI 경로 (`/api/dev/compare` 포함)
- agent→backend 의 `/api/internal/llm-calls`(external·custom·A-05 는 body 값만 다르고 같은 경로)는 test_backend_routes.py 가 본다.
"""
from __future__ import annotations

import ast
import re
from pathlib import Path

from test_backend_routes import ROOT, _norm, _str, backend_routes

AGENT_SERVER = ROOT / "agent" / "cs_agent" / "server.py"
AGENT_CLIENT = ROOT / "backend" / "app" / "services" / "agent_client.py"
LISTENER = ROOT / "agent" / "cs_agent" / "a2a_listener.py"
FRONT_API = ROOT / "frontend" / "src" / "api" / "index.ts"
HTTP_METHODS = {"get", "post", "put", "patch", "delete"}


def _match(method: str, path: str, routes: set[tuple[str, str]]) -> bool:
    p = _norm(path)
    return any(m == method and re.fullmatch(re.escape(t).replace(re.escape("{}"), "[^/]+"), p) for m, t in routes)


def agent_routes() -> set[tuple[str, str]]:
    out = set()
    for fn in ast.walk(ast.parse(AGENT_SERVER.read_text(encoding="utf-8"))):
        if isinstance(fn, (ast.AsyncFunctionDef, ast.FunctionDef)):
            for d in fn.decorator_list:
                if (isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute) and d.func.attr in HTTP_METHODS
                        and d.args and isinstance(d.args[0], ast.Constant)):
                    out.add((d.func.attr.upper(), _norm(d.args[0].value)))
    return out


def calls_to_agent(path: Path) -> list[dict]:
    """`<client>.post/get(f"{...agent_url...}/경로", ...)` 형태 호출."""
    out = []
    for n in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in HTTP_METHODS
                and n.args and isinstance(n.args[0], ast.JoinedStr)):
            s = _str(n.args[0]) or ""
            if s.startswith("{}/"):
                out.append({"method": n.func.attr.upper(), "path": s[2:], "where": f"{path.relative_to(ROOT).as_posix()}:{n.lineno}"})
    return out


def frontend_calls() -> list[dict]:
    text = FRONT_API.read_text(encoding="utf-8")
    out = []
    for m in re.finditer(r"http\(\s*'(GET|POST|PUT|PATCH|DELETE)'\s*,\s*(`[^`]*`|'[^']*')", text):
        raw = m.group(2)[1:-1]
        path = re.sub(r"\$\{[^}]*\}", "{}", raw).split("?")[0]
        out.append({"method": m.group(1), "path": "/api" + path, "where": f"{FRONT_API.relative_to(ROOT).as_posix()}:{text[:m.start()].count(chr(10)) + 1}"})
    return out


def _fail_text(missing: list[dict]) -> str:
    return "받는 쪽에 없는 호출(404 위험):\n" + "\n".join(f"  {c['method']} {c['path']}  ← {c['where']}" for c in missing)


def test_backend_to_agent_calls_exist_in_agent():
    calls = calls_to_agent(AGENT_CLIENT)
    assert {c["path"] for c in calls} >= {"/runs", "/assistant-turns", "/compare"}, calls  # 추출기가 새 경로를 놓치지 않는다
    routes = agent_routes()
    assert ("POST", "/runs") in routes, routes
    missing = [c for c in calls if (c["method"], _norm(c["path"])) not in routes]
    assert not missing, _fail_text(missing)


def test_listener_to_agent_call_exists_in_agent():
    calls = calls_to_agent(LISTENER)
    assert [c["path"] for c in calls] == ["/a2a/agora"], calls
    missing = [c for c in calls if (c["method"], _norm(c["path"])) not in agent_routes()]
    assert not missing, _fail_text(missing)


def test_frontend_real_mode_calls_exist_in_backend():
    calls = frontend_calls()
    assert len(calls) >= 25 and any(c["path"] == "/api/dev/compare" for c in calls), f"프론트 호출 추출 수 이상({len(calls)})"
    routes = backend_routes()
    # 2차 엔드포인트: 프론트는 `PHASE2 = MODE === 'mock'` 으로 real 모드에서 버튼을 숨긴다(D-046). 여기에 있는 것만 예외.
    phase2_hidden_in_real = {("POST", "/api/inquiries/{}/reprocess")}
    missing = [c for c in calls if not _match(c["method"], c["path"], routes)
               and (c["method"], _norm(c["path"])) not in phase2_hidden_in_real]
    assert not missing, _fail_text(missing)
