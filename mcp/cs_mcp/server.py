"""cs_mcp stdio 서버. 프로필(CS_MCP_PROFILE)에 맞는 도구 목록(inquiry 13 / assistant 12)을 노출하고, 호출마다 backend 또는 목 응답으로 보낸다.

반환: 텍스트 콘텐츠 1개 = JSON 문자열 {"ok": true, "data": ...} / {"ok": false, "code", "message", "details"?}.
실패면 isError=true도 같이 둔다(내용은 같은 JSON).
"""

from __future__ import annotations

import json
import logging
import re
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import httpx
import jsonschema
import mcp.types as types
from mcp.server.lowlevel import Server
from mcp.server.stdio import stdio_server

from . import mock
from .backend import call_backend
from .config import Settings, load_settings
from .result import ToolError, err, ok
from .tools import tools_for

log = logging.getLogger("cs_mcp")

SETTINGS: Settings = load_settings()
_PROFILE_TOOLS: list[dict[str, Any]] = tools_for(SETTINGS.profile) if SETTINGS.profile in ("inquiry", "assistant") else []
_PROFILE_BY_NAME: dict[str, dict[str, Any]] = {t["name"]: t for t in _PROFILE_TOOLS}
_client: httpx.AsyncClient | None = None


def _validate(name: str, args: dict[str, Any]) -> dict[str, Any] | None:
    """목 모드 입력 검증. 실제 모드는 backend가 검증한다(tool_calls 기록이 한 곳에 남도록)."""
    schema = _PROFILE_BY_NAME[name]["inputSchema"]
    errors = sorted(jsonschema.Draft202012Validator(schema).iter_errors(args), key=lambda e: list(e.path))
    if not errors:
        return None
    fields: dict[str, str] = {}
    for e in errors:
        path = [str(p) for p in e.path]
        if e.validator == "required":
            m = re.match(r"'([^']+)'", e.message)
            if m:
                path.append(m.group(1))
        fields[".".join(path) or "(root)"] = e.message
    return err("VALIDATION", "입력 형식 오류", {"fields": fields})


async def run_tool(name: str, args: dict[str, Any] | None) -> dict[str, Any]:
    args = dict(args or {})
    if name not in _PROFILE_BY_NAME:  # 프로필에 없는 도구도 같은 취급(LLM이 프로필을 넘을 수 없게)
        return err("NOT_FOUND", f"알 수 없는 도구: {name}")
    if SETTINGS.mock:
        v = _validate(name, args)
        if v:
            return v
        try:
            return ok(mock.handle(name, args, SETTINGS.profile))
        except ToolError as e:
            return err(e.code, e.message, e.details)
        except Exception as e:  # noqa: BLE001 — 목 버그도 구조화된 에러로
            log.exception("mock error")
            return err("INTERNAL", f"mock 처리 실패: {type(e).__name__}")
    assert _client is not None
    return await call_backend(SETTINGS, _client, name, args)


async def on_list_tools(ctx: Any, params: types.PaginatedRequestParams | None) -> types.ListToolsResult:
    return types.ListToolsResult(
        tools=[types.Tool(name=t["name"], description=t["description"], input_schema=t["inputSchema"]) for t in _PROFILE_TOOLS]
    )


async def on_call_tool(ctx: Any, params: types.CallToolRequestParams) -> types.CallToolResult:
    result = await run_tool(params.name, params.arguments)
    text = json.dumps(result, ensure_ascii=False)
    return types.CallToolResult(content=[types.TextContent(type="text", text=text)], is_error=not result["ok"])


@asynccontextmanager
async def _lifespan(_: Server[Any]) -> AsyncIterator[dict[str, Any]]:
    global _client
    _client = httpx.AsyncClient()
    try:
        yield {}
    finally:
        await _client.aclose()
        _client = None


server: Server[Any] = Server(
    "cs_mcp",
    version="0.1.0",
    lifespan=_lifespan,
    on_list_tools=on_list_tools,
    on_call_tool=on_call_tool,
)


async def main() -> None:
    logging.basicConfig(level=logging.WARNING, stream=sys.stderr, format="cs_mcp %(levelname)s %(message)s")
    scope_err = SETTINGS.scope_error()
    if scope_err:
        print(f"cs_mcp: {scope_err}", file=sys.stderr)
        raise SystemExit(2)
    if not SETTINGS.mock and not SETTINGS.service_token:
        # 비밀값은 기본값이 없다(아키텍처 12장). 값은 출력하지 않는다.
        print("cs_mcp: SERVICE_TOKEN이 비어 있습니다(.env 확인, 또는 MCP_MOCK=1).", file=sys.stderr)
        raise SystemExit(2)
    log.info("cs_mcp start profile=%s mock=%s backend=%s", SETTINGS.profile, SETTINGS.mock, SETTINGS.backend_url)
    async with stdio_server() as (read_stream, write_stream):
        await server.run(read_stream, write_stream, server.create_initialization_options())
