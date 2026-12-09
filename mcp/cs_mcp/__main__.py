"""python -m cs_mcp → stdio MCP 서버 실행 (cwd 또는 PYTHONPATH에 mcp/ 가 있어야 함)."""

import anyio

from .server import main

if __name__ == "__main__":
    anyio.run(main)
