"""정적 계약 검사: agent·mcp 가 backend 로 보내는 HTTP 호출이 backend 라우트에 모두 있는지.

배경: 진짜 LLM 첫 확인에서 agent 가 부르는 `POST /api/internal/llm-calls` 가 backend 에 없어(404) 막혔다.
가짜 LLM(LLM_FAKE=1) 모드는 그 경로를 안 타서 E2E 36개가 못 잡았다. 그래서 "가짜 모드에서 안 타는 경로"를
서버 기동·LLM 호출·네트워크 없이 코드만 읽어 대조한다(결정-기록 D-042).

- 호출 추출: ast 로 `agent/cs_agent/backend.py` 의 `self._req("METHOD", f"/path/{x}")` 와
  `mcp/cs_mcp/backend.py` 의 `/api/agent-tools/{tool_name}`(도구 이름은 mcp/cs_mcp/tools.py 에서 펼침).
- 라우트 추출: backend FastAPI 앱을 별도 프로세스로 import 해 `app.routes` 만 읽는다(서버 기동·LLM·네트워크 없음).
- 환경변수 CONTRACT_BACKEND_DIR 로 다른 backend 체크아웃(예: 옛 커밋 worktree)을 대조할 수 있다.
- 목록을 눈으로 보려면 `-s` 로 실행한다.
"""
from __future__ import annotations

import ast
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
AGENT_BACKEND = ROOT / "agent" / "cs_agent" / "backend.py"
AGENT_LLM = ROOT / "agent" / "cs_agent" / "llm.py"
MCP_BACKEND = ROOT / "mcp" / "cs_mcp" / "backend.py"
MCP_TOOLS = ROOT / "mcp" / "cs_mcp" / "tools.py"
BACKEND_DIR = Path(os.environ.get("CONTRACT_BACKEND_DIR") or ROOT / "backend")


def _norm(path: str) -> str:
    """{변수} 를 모두 {} 로, 쿼리스트링은 버린다."""
    return re.sub(r"\{[^}]*\}", "{}", path.split("?")[0])


def _str(node: ast.AST) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        return "".join(v.value if isinstance(v, ast.Constant) else "{}" for v in node.values)
    return None


def _rel(p: Path) -> str:
    return p.relative_to(ROOT).as_posix()


def agent_calls() -> list[dict]:
    """agent BackendClient 의 모든 `_req(method, path)` 호출."""
    tree = ast.parse(AGENT_BACKEND.read_text(encoding="utf-8"))
    out = []
    for fn in ast.walk(tree):
        if not isinstance(fn, (ast.AsyncFunctionDef, ast.FunctionDef)):
            continue
        for n in ast.walk(fn):
            if (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "_req"
                    and len(n.args) >= 2 and isinstance(n.args[0], ast.Constant)):
                path = _str(n.args[1])
                if path:
                    out.append({"method": n.args[0].value, "path": path, "func": fn.name,
                                "where": f"{_rel(AGENT_BACKEND)}:{n.lineno}"})
    return out


def real_llm_funcs() -> set[str]:
    """진짜 LLM 경로(agent/cs_agent/llm.py)가 부르는 BackendClient 메서드 이름."""
    names = set()
    for n in ast.walk(ast.parse(AGENT_LLM.read_text(encoding="utf-8"))):
        if (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                and isinstance(n.func.value, ast.Attribute) and n.func.value.attr == "backend"):
            names.add(n.func.attr)
    return names


def mcp_tool_names() -> list[str]:
    """tools.py 의 TOOLS 리터럴에 있는 `"name": "<도구>"` 들."""
    names = []
    for n in ast.walk(ast.parse(MCP_TOOLS.read_text(encoding="utf-8"))):
        tgt = n.targets if isinstance(n, ast.Assign) else [n.target] if isinstance(n, ast.AnnAssign) else []
        if n is not None and any(isinstance(t, ast.Name) and t.id == "TOOLS" for t in tgt) and n.value is not None:
            for d in ast.walk(n.value):
                if isinstance(d, ast.Dict):
                    for k, v in zip(d.keys, d.values):
                        if isinstance(k, ast.Constant) and k.value == "name" and isinstance(v, ast.Constant):
                            names.append(v.value)
    return names


def mcp_calls() -> list[dict]:
    """mcp call_backend 의 `/api/agent-tools/{tool_name}` 를 도구 이름별로 펼친다."""
    out = []
    for n in ast.walk(ast.parse(MCP_BACKEND.read_text(encoding="utf-8"))):
        s = _str(n) if isinstance(n, ast.JoinedStr) else None
        if s and "/api/agent-tools/" in s:
            base = s[s.index("/api/agent-tools/"):]
            for name in mcp_tool_names():
                out.append({"method": "POST", "path": base.replace("{}", name), "func": f"mcp:{name}",
                            "where": f"{_rel(MCP_BACKEND)}:{n.lineno}"})
    return out


# FastAPI 신버전은 include_router 를 지연 래핑(_IncludedRouter)해서 app.routes 에 경로가 안 보인다 → openapi() 로 읽는다.
_DUMP = """
import json, sys
from app.main import app
from app.routers.agent_tools import TOOLS
r = [{'path': p, 'methods': [m.upper() for m in ops if m.lower() in ('get', 'post', 'put', 'patch', 'delete')]}
     for p, ops in app.openapi()['paths'].items()]
sys.stdout.write('ROUTES=' + json.dumps({'routes': r, 'tools': sorted(TOOLS)}))
"""


def backend_dump() -> dict:
    env = {**os.environ, "PYTHONUTF8": "1", "PYTHONPATH": str(BACKEND_DIR)}
    p = subprocess.run([sys.executable, "-c", _DUMP], cwd=BACKEND_DIR, env=env,
                       capture_output=True, text=True, timeout=60)
    assert p.returncode == 0, "backend 앱 import 실패:\n" + p.stderr[-1500:]
    return json.loads(p.stdout.split("ROUTES=", 1)[1])


def backend_routes() -> set[tuple[str, str]]:
    return {(m, _norm(r["path"])) for r in backend_dump()["routes"] for m in r["methods"]}


def test_agent_and_mcp_calls_exist_in_backend(capsys):
    a_calls, m_calls = agent_calls(), mcp_calls()
    assert len(a_calls) >= 7, f"agent 호출 추출 수가 이상하다({len(a_calls)}) — 검사기가 깨졌다"
    assert len(m_calls) >= 13, f"mcp 도구 호출 추출 수가 이상하다({len(m_calls)}) — 검사기가 깨졌다"
    routes = backend_routes()
    real = real_llm_funcs()
    assert real, "llm.py 에서 backend 호출을 못 찾았다 — 검사기가 깨졌다"

    def ok(c: dict) -> bool:
        # 경로 변수({}) 자리는 어떤 한 구간과도 맞는다(예: 호출 /agent-tools/get_order ↔ 라우트 /agent-tools/{tool_name}).
        for m, tpl in routes:
            if m == c["method"] and re.fullmatch(re.escape(tpl).replace(re.escape("{}"), "[^/]+"), _norm(c["path"])):
                return True
        return False

    with capsys.disabled():
        print("\n[contract] agent → backend 호출 (backend:", BACKEND_DIR.name, ")")
        for c in a_calls:
            tag = "  ← 진짜 LLM 경로에서만 탄다" if c["func"] in real else ""
            print(f"  {'OK  ' if ok(c) else 'MISS'} {c['method']:<6} {c['path']:<52} {c['where']} ({c['func']}){tag}")
        miss_m = [c for c in m_calls if not ok(c)]
        print(f"[contract] mcp → backend: POST /api/agent-tools/<도구> {len(m_calls)}개 중 "
              f"{len(m_calls) - len(miss_m)}개 존재 ({m_calls[0]['where']})")
        print("[contract] 진짜 LLM 경로 전용 호출:",
              ", ".join(f"{c['method']} {c['path']}" for c in a_calls if c["func"] in real))

    missing = [c for c in a_calls + m_calls if not ok(c)]
    assert not missing, "backend 에 없는 호출(404 위험):\n" + "\n".join(
        f"  {c['method']} {c['path']}  ← {c['where']} ({c['func']})" for c in missing)


def test_real_llm_path_calls_are_covered():
    """진짜 LLM 경로 전용 호출(예약·결과·한도 정지)이 추출 대상에 실제로 들어 있다 — 검사기가 이 경로를 놓치지 않는다."""
    paths = {_norm(c["path"]) for c in agent_calls() if c["func"] in real_llm_funcs()}
    assert "/api/internal/llm-calls" in paths and "/api/internal/llm-calls/{}" in paths, paths
    assert "/api/internal/agent-pause" in paths, paths


def test_mcp_tools_registered_in_backend():
    """`/api/agent-tools/{tool_name}` 는 경로 하나로 받아 안에서 분기하므로, 도구 이름이 backend 레지스트리에 있는지 따로 본다."""
    registry = set(backend_dump()["tools"])
    missing = [n for n in mcp_tool_names() if n not in registry]
    assert not missing, f"MCP 가 노출하지만 backend agent-tools 레지스트리에 없는 도구(404): {missing}"
