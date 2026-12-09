"""문의 1건마다 cs_mcp를 stdio 자식 프로세스로 띄우고 도구를 호출한다 (아키텍처 3장, 9장).

- 자식 환경변수: BACKEND_URL, SERVICE_TOKEN, MCP_MOCK(부모 값 그대로) + CS_INQUIRY_ID, CS_RUN_ID.
- tools/list의 inputSchema를 그대로 OpenAI tools[].function.parameters로 넘긴다(이름·설명 변경 금지).
- 도구 결과는 cs_mcp가 돌려준 JSON 문자열을 dict로 바꿔 돌려준다({ok, data} / {ok:false, code, message}).
"""
from __future__ import annotations

import json
import os
import sys
from contextlib import AsyncExitStack
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from .config import MCP_DIR

# 자식 프로세스에 넘길 부모 환경변수. Windows에서 Python이 뜨려면 SYSTEMROOT 등이 필요하다.
_PASS_THROUGH = (
    "BACKEND_URL", "SERVICE_TOKEN", "MCP_MOCK",
    "SYSTEMROOT", "SystemRoot", "PATH", "TEMP", "TMP", "USERPROFILE", "APPDATA", "LOCALAPPDATA",
    "HOME", "PYTHONIOENCODING", "PYTHONUTF8", "VIRTUAL_ENV",
)


@dataclass
class McpServerSpec:
    """띄울 MCP 서버. 기본은 `python -m cs_mcp` (cwd=mcp/). 테스트는 스텁 서버를 넣는다."""
    command: str = sys.executable
    args: list[str] = field(default_factory=lambda: ["-m", "cs_mcp"])
    cwd: Path | None = MCP_DIR
    extra_env: dict[str, str] = field(default_factory=dict)


def build_child_env(inquiry_id: int | None, run_id: int | None, extra: dict[str, str] | None = None,
                    assistant_turn_id: int | None = None) -> dict[str, str]:
    """범위 환경변수. A-01: CS_MCP_PROFILE=inquiry + CS_INQUIRY_ID·CS_RUN_ID / A-04: assistant + CS_ASSISTANT_TURN_ID."""
    env = {k: os.environ[k] for k in _PASS_THROUGH if k in os.environ}
    if assistant_turn_id is not None:
        env["CS_MCP_PROFILE"] = "assistant"
        env["CS_ASSISTANT_TURN_ID"] = str(assistant_turn_id)
    else:
        env["CS_MCP_PROFILE"] = "inquiry"
        env["CS_INQUIRY_ID"] = str(inquiry_id)
        env["CS_RUN_ID"] = str(run_id)
    env.setdefault("PYTHONIOENCODING", "utf-8")
    env.setdefault("PYTHONUTF8", "1")
    if extra:
        env.update(extra)
    return env


def mcp_tool_to_openai(tool: Any) -> dict[str, Any]:
    return {
        "type": "function",
        "function": {
            "name": tool.name,
            "description": tool.description or "",
            # mcp 2.x는 input_schema, 1.x는 inputSchema
            "parameters": (getattr(tool, "input_schema", None) or getattr(tool, "inputSchema", None)
                           or {"type": "object", "properties": {}}),
        },
    }


def parse_tool_result(result: Any) -> dict[str, Any]:
    """CallToolResult → dict. cs_mcp는 텍스트 1개(JSON)를 돌려준다."""
    texts = [c.text for c in (result.content or []) if getattr(c, "type", None) == "text"]
    raw = "\n".join(texts)
    parsed: Any = None
    if raw:
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            parsed = None
    if isinstance(parsed, dict) and "ok" in parsed:
        return parsed
    if getattr(result, "is_error", False) or getattr(result, "isError", False):
        return {"ok": False, "code": "TOOL_ERROR", "message": raw[:500] or "도구 실행 오류"}
    # 형식이 다르면 데이터로만 감싼다
    return {"ok": True, "data": parsed if parsed is not None else raw}


class McpSession:
    """async with McpSession(spec, inquiry_id, run_id) as s: tools = s.openai_tools; await s.call(...)
    A-04: McpSession(spec, assistant_turn_id=14)."""

    def __init__(self, spec: McpServerSpec, inquiry_id: int | None = None, run_id: int | None = None, *,
                 assistant_turn_id: int | None = None):
        self.spec = spec
        self.inquiry_id = inquiry_id
        self.run_id = run_id
        self.assistant_turn_id = assistant_turn_id
        self._stack = AsyncExitStack()
        self.session: ClientSession | None = None
        self.tools: list[Any] = []

    async def __aenter__(self) -> "McpSession":
        params = StdioServerParameters(
            command=self.spec.command,
            args=list(self.spec.args),
            env=build_child_env(self.inquiry_id, self.run_id, self.spec.extra_env, self.assistant_turn_id),
            cwd=str(self.spec.cwd) if self.spec.cwd else None,
        )
        try:
            read, write = await self._stack.enter_async_context(stdio_client(params))
            self.session = await self._stack.enter_async_context(ClientSession(read, write))
            await self.session.initialize()
            listed = await self.session.list_tools()
            self.tools = list(listed.tools)
        except BaseException:
            await self._stack.aclose()
            raise
        return self

    async def __aexit__(self, *exc: Any) -> None:
        await self._stack.aclose()

    @property
    def tool_names(self) -> list[str]:
        return [t.name for t in self.tools]

    @property
    def openai_tools(self) -> list[dict[str, Any]]:
        return [mcp_tool_to_openai(t) for t in self.tools]

    async def call(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        assert self.session is not None
        if name not in self.tool_names:
            return {"ok": False, "code": "UNKNOWN_TOOL", "message": f"없는 도구: {name}"}
        try:
            result = await self.session.call_tool(name, arguments)
        except Exception as e:  # 프로세스 끊김 등
            return {"ok": False, "code": "MCP_ERROR", "message": f"{type(e).__name__}: {e}"[:500]}
        return parse_tool_result(result)
