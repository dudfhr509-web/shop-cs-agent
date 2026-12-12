"""A-05(외부 응대)용 읽기 전용 도구: list_docs / read_doc / search_docs (D-070, a2a-연동.md 2·5장).

- 허용 경로(화이트리스트)만 읽는다: README.md, docs/00-기획·01-설계·발표·devlog, backend/app, agent/cs_agent,
  mcp/cs_mcp, tests. 그 밖(.env, *.db, backend/data, .git, logs, handoff 등)과 `..`·절대경로 탈출은 거부.
- 읽은 줄에 키·토큰 패턴이 있으면 그 줄을 통째로 가린다. 답변 출력 필터(`mask_output`)도 여기 둔다.
- 쓰기·DB·셸·네트워크는 하지 않는다. 이 모듈에는 open(..., "w")가 없다.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from .config import ROOT_DIR

ALLOWED_FILES = ("README.md",)
ALLOWED_DIRS = ("docs/00-기획", "docs/01-설계", "docs/발표", "docs/devlog", "backend/app", "agent/cs_agent",
                "mcp/cs_mcp", "tests")
ALLOWED_EXT = {".md", ".py", ".json", ".sql", ".txt", ".toml", ".yml", ".yaml", ".ps1"}
DENIED_PARTS = {".git", "logs", "data", "__pycache__", "node_modules", ".venv", "venv", ".pytest_cache"}
DENIED_SUFFIX = (".db", ".sqlite", ".sqlite3", ".pem", ".key", ".p12", ".pfx", ".crt")

MAX_READ_CHARS = 9000
MAX_READ_LINES = 220
MAX_HITS = 20
MAX_LIST = 60
MAX_SCAN_BYTES = 400_000

MASKED_LINE = "[가려진 줄: 키·토큰 패턴]"

# 줄 전체를 가리는 비밀값 패턴
_SECRET_LINE_RES = [
    re.compile(r"sk-[A-Za-z0-9_\-]{8,}"),
    re.compile(r"(?i)bearer\s+[A-Za-z0-9_\-\.=]{12,}"),
    re.compile(r"(?i)(secret|token|password|passwd|api[_-]?key|authorization)\w*\s*[:=]\s*[\"']?[A-Za-z0-9_\-\./+=]{12,}"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"(?=[A-Za-z0-9_\-]*\d)(?=[A-Za-z0-9_\-]*[A-Za-z])[A-Za-z0-9_\-]{40,}"),
]
# 답변에서 값만 가리는 패턴(출력 필터)
_ENV_LINE_RE = re.compile(r"(?m)^([A-Z][A-Z0-9_]{3,})=(\S.*)$")
_ABS_PATH_RES = [
    re.compile(r"[A-Za-z]:[\\/][^\s\"'`)>\]]+"),
    re.compile(r"(?<![\w.])/(?:home|Users|root|var|etc|opt|tmp|mnt)/[^\s\"'`)>\]]+"),
]
_INLINE_SECRET_RES = [
    re.compile(r"sk-[A-Za-z0-9_\-]{8,}"),
    re.compile(r"(?i)bearer\s+[A-Za-z0-9_\-\.=]{12,}"),
    re.compile(r"(?i)((?:secret|token|password|passwd|api[_-]?key)\w*\s*[:=]\s*[\"']?)[A-Za-z0-9_\-\./+=]{12,}"),
    re.compile(r"(?=[A-Za-z0-9_\-]*\d)(?=[A-Za-z0-9_\-]*[A-Za-z])[A-Za-z0-9_\-]{40,}"),
]


class DocError(Exception):
    """도구 오류. code는 모델에게 그대로 보인다(경로 값은 넣지 않는다)."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def _under_allowed(rel: str) -> bool:
    return rel in ALLOWED_FILES or any(rel == d or rel.startswith(d + "/") for d in ALLOWED_DIRS)


def resolve_allowed(path: str, root: Path | None = None) -> Path:
    """상대 경로를 검사하고 실제 Path를 돌려준다. 허용 밖이면 DocError(FORBIDDEN)."""
    root = (root or ROOT_DIR).resolve()
    raw = (path or "").strip().replace("\\", "/")
    if not raw or "\x00" in raw:
        raise DocError("INVALID_PATH", "경로가 비어 있습니다.")
    if raw.startswith("/") or re.match(r"^[A-Za-z]:", raw) or raw.startswith("~"):
        raise DocError("FORBIDDEN", "절대 경로는 읽을 수 없습니다. 저장소 기준 상대 경로를 쓰세요.")
    parts = [p for p in raw.split("/") if p not in ("", ".")]
    if any(p == ".." for p in parts):
        raise DocError("FORBIDDEN", "'..'가 든 경로는 읽을 수 없습니다.")
    rel = "/".join(parts)
    if any(p in DENIED_PARTS or p.lower().startswith(".env") for p in parts) or rel.lower().endswith(DENIED_SUFFIX):
        raise DocError("FORBIDDEN", "읽을 수 없는 경로입니다(비밀값·DB·내부 폴더).")
    if not _under_allowed(rel):
        raise DocError("FORBIDDEN", "허용된 문서·소스 경로가 아닙니다. list_docs로 읽을 수 있는 곳을 확인하세요.")
    target = (root / rel).resolve()
    try:
        relr = target.relative_to(root).as_posix()  # 심볼릭 링크·정션으로 밖으로 나가는지 다시 확인
    except ValueError:
        raise DocError("FORBIDDEN", "저장소 밖 경로입니다.") from None
    if not _under_allowed(relr) or any(p in DENIED_PARTS or p.lower().startswith(".env") for p in relr.split("/")):
        raise DocError("FORBIDDEN", "허용된 경로가 아닙니다.")
    return target


def _line_has_secret(line: str) -> bool:
    return any(r.search(line) for r in _SECRET_LINE_RES)


def mask_lines(lines: list[str]) -> list[str]:
    return [MASKED_LINE if _line_has_secret(l) else l for l in lines]


def mask_output(text: str) -> str:
    """답변 출력 필터: 키·토큰 패턴, .env 식 `NAME=값` 줄의 값, 로컬 절대 경로를 가린다."""
    if not text:
        return text
    out = text
    for r in _INLINE_SECRET_RES:
        out = r.sub(lambda m: (m.group(1) + "***") if m.lastindex else "***", out)
    out = _ENV_LINE_RE.sub(lambda m: f"{m.group(1)}=***", out)
    for r in _ABS_PATH_RES:
        out = r.sub("<로컬 경로>", out)
    return out


def _readable_files(root: Path):
    for f in ALLOWED_FILES:
        p = root / f
        if p.is_file():
            yield p
    for d in ALLOWED_DIRS:
        base = root / d
        if not base.is_dir():
            continue
        for p in sorted(base.rglob("*")):
            if p.is_file():
                yield p


def _is_readable(p: Path, root: Path) -> str | None:
    """읽을 수 있는 파일이면 상대 경로(posix), 아니면 None."""
    try:
        rel = p.resolve().relative_to(root).as_posix()
    except ValueError:
        return None
    parts = rel.split("/")
    if p.suffix.lower() not in ALLOWED_EXT or not _under_allowed(rel):
        return None
    if any(x in DENIED_PARTS or x.lower().startswith(".env") for x in parts) or rel.lower().endswith(DENIED_SUFFIX):
        return None
    return rel


def list_docs(path: str = "", root: Path | None = None) -> dict[str, Any]:
    root = (root or ROOT_DIR).resolve()
    raw = (path or "").strip().replace("\\", "/").strip("/")
    if not raw:
        return {"allowed_roots": list(ALLOWED_FILES) + [d + "/" for d in ALLOWED_DIRS],
                "note": "path에 폴더를 주면 그 안의 파일을 보여 줍니다."}
    target = resolve_allowed(raw, root)
    if target.is_file():
        rel = _is_readable(target, root)
        if not rel:
            raise DocError("FORBIDDEN", "읽을 수 없는 파일 형식입니다.")
        return {"files": [rel]}
    if not target.is_dir():
        raise DocError("NOT_FOUND", "그런 폴더가 없습니다.")
    files = [r for p in sorted(target.rglob("*")) if p.is_file() and (r := _is_readable(p, root))]
    return {"path": raw, "count": len(files), "files": files[:MAX_LIST], "truncated": len(files) > MAX_LIST}


def read_doc(path: str, start_line: int = 1, end_line: int | None = None, root: Path | None = None) -> dict[str, Any]:
    root = (root or ROOT_DIR).resolve()
    target = resolve_allowed(path, root)
    rel = _is_readable(target, root) if target.exists() else None
    if not target.exists():
        raise DocError("NOT_FOUND", "그런 파일이 없습니다. list_docs·search_docs로 먼저 찾아 보세요.")
    if not target.is_file():
        raise DocError("INVALID_PATH", "폴더입니다. list_docs를 쓰세요.")
    if not rel:
        raise DocError("FORBIDDEN", "읽을 수 없는 파일 형식입니다.")
    try:
        text = target.read_text(encoding="utf-8", errors="replace")
    except OSError:
        raise DocError("READ_FAILED", "파일을 읽지 못했습니다.") from None
    lines = text.splitlines()
    total = len(lines)
    start = max(int(start_line or 1), 1)
    end = min(int(end_line) if end_line else start + MAX_READ_LINES - 1, total, start + MAX_READ_LINES - 1)
    chunk = mask_lines(lines[start - 1:end])
    body = "\n".join(f"{start + i}: {l}" for i, l in enumerate(chunk))
    truncated = False
    if len(body) > MAX_READ_CHARS:
        body, truncated = body[:MAX_READ_CHARS], True
    return {"path": rel, "start_line": start, "end_line": end, "total_lines": total, "truncated": truncated or end < total,
            "text": body}


def search_docs(query: str, path: str = "", root: Path | None = None) -> dict[str, Any]:
    root = (root or ROOT_DIR).resolve()
    q = (query or "").strip()
    if len(q) < 2:
        raise DocError("INVALID_QUERY", "검색어는 2자 이상이어야 합니다.")
    base = resolve_allowed(path, root) if (path or "").strip() else None
    words = [w for w in re.split(r"\s+", q.lower()) if w]
    hits: list[dict[str, Any]] = []
    scanned = 0
    for p in _readable_files(root):
        rel = _is_readable(p, root)
        if not rel:
            continue
        if base is not None and not (p.resolve() == base or base in p.resolve().parents):
            continue
        try:
            if p.stat().st_size > MAX_SCAN_BYTES:
                continue
            lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        scanned += 1
        for i, line in enumerate(lines, 1):
            low = line.lower()
            if all(w in low for w in words):
                shown = MASKED_LINE if _line_has_secret(line) else line.strip()[:200]
                hits.append({"path": rel, "line": i, "text": shown})
                if len(hits) >= MAX_HITS:
                    return {"query": q, "hits": hits, "truncated": True, "files_scanned": scanned}
    return {"query": q, "hits": hits, "truncated": False, "files_scanned": scanned}


# ---------------------------------------------------------------- OpenAI tools 정의와 실행기
A05_TOOLS: list[dict[str, Any]] = [
    {"type": "function", "function": {
        "name": "list_docs",
        "description": "읽을 수 있는 문서·소스 목록을 본다. path 없이 부르면 허용된 최상위 위치를, 폴더를 주면 그 안의 파일을 보여 준다(읽기 전용).",
        "parameters": {"type": "object", "properties": {"path": {"type": "string", "description": "저장소 기준 상대 경로. 예: docs/01-설계"}},
                       "additionalProperties": False}}},
    {"type": "function", "function": {
        "name": "search_docs",
        "description": "허용된 문서·소스에서 단어를 찾아 `경로:줄번호: 내용`으로 돌려준다. 여러 단어는 모두 들어 있는 줄만(읽기 전용).",
        "parameters": {"type": "object", "required": ["query"],
                       "properties": {"query": {"type": "string"}, "path": {"type": "string", "description": "좁힐 폴더·파일(선택)"}},
                       "additionalProperties": False}}},
    {"type": "function", "function": {
        "name": "read_doc",
        "description": "허용된 문서·소스 파일 하나를 줄 번호와 함께 읽는다(최대 220줄씩, start_line/end_line으로 이어 읽기). 읽기 전용.",
        "parameters": {"type": "object", "required": ["path"],
                       "properties": {"path": {"type": "string"}, "start_line": {"type": "integer", "minimum": 1},
                                      "end_line": {"type": "integer", "minimum": 1}},
                       "additionalProperties": False}}},
]
A05_TOOL_NAMES = {t["function"]["name"] for t in A05_TOOLS}


def run_tool(name: str, args: dict[str, Any], root: Path | None = None) -> dict[str, Any]:
    """도구 실행. 항상 {"ok": bool, ...}를 돌려주고 예외를 밖으로 내지 않는다."""
    if name not in A05_TOOL_NAMES:
        return {"ok": False, "code": "NOT_FOUND", "message": "없는 도구입니다."}
    try:
        if name == "list_docs":
            data = list_docs(str(args.get("path") or ""), root)
        elif name == "search_docs":
            data = search_docs(str(args.get("query") or ""), str(args.get("path") or ""), root)
        else:
            data = read_doc(str(args.get("path") or ""), _int(args.get("start_line"), 1), _opt_int(args.get("end_line")), root)
        return {"ok": True, "data": data}
    except DocError as e:
        return {"ok": False, "code": e.code, "message": e.message}
    except Exception:  # noqa: BLE001 — 서버가 죽지 않게. 내용은 노출하지 않는다.
        return {"ok": False, "code": "INTERNAL", "message": "도구 처리 중 오류가 났습니다."}


def _int(v: Any, default: int) -> int:
    try:
        return int(v)
    except (TypeError, ValueError):
        return default


def _opt_int(v: Any) -> int | None:
    try:
        return int(v) if v not in (None, "") else None
    except (TypeError, ValueError):
        return None
