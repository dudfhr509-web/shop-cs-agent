"""비밀값 검사 (CLAUDE.md 5번). 서버 없이 git·파일만 본다.

1) `.env`가 추적되지 않고, 과거 커밋에도 한 번도 들어간 적 없고, .gitignore에 걸린다.
2) `git log -p --all` 전체와 작업 트리(추적 + 무시되지 않은 새 파일)에서 키·토큰·비밀번호 패턴 검색.
3) `.env`의 실제 값(python-dotenv로만 읽음, 8자 이상)이 히스토리·작업 트리 어디에도 없는지.
   값은 절대 출력하지 않는다. 실패 메시지에는 변수 이름과 파일/커밋 위치만 쓴다.
"""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]

PATTERNS = {
    "openrouter_key": re.compile(r"sk-or-v1-[0-9a-fA-F]{20,}"),
    "anthropic_key": re.compile(r"sk-ant-[A-Za-z0-9_-]{20,}"),
    "openai_style_key": re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9]{32,}"),
    "aws_access_key": re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    "github_token": re.compile(r"\b(?:ghp|gho|ghs|ghu)_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,}"),
    "tavily_key": re.compile(r"\btvly-[A-Za-z0-9]{20,}"),
    "slack_token": re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}"),
    "private_key": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    # 개인 엔드포인트 주소(RunPod·터널). 레포가 Public이라 실제 주소는 .env 에만 둔다(D-069). 'RunPod' 단어만 쓰는 설명은 통과.
    "private_endpoint": re.compile(r"\b[a-z0-9-]+(?:\.[a-z0-9-]+)*\.(?:runpod\.(?:net|io|ai)|ngrok(?:-free)?\.(?:app|io|dev)|trycloudflare\.com|loca\.lt)\b", re.I),
    "jwt": re.compile(r"\beyJ[A-Za-z0-9_-]{15,}\.eyJ[A-Za-z0-9_-]{15,}\.[A-Za-z0-9_-]{15,}"),
    # .env 형식 대입에 실제 값이 붙은 줄 (예: OPENROUTER_KEY=abc...). 이름만 있는 줄(.env.example)은 통과.
    # `=` 앞뒤 공백은 [ \t]만: \s 면 re.M 에서 줄바꿈을 넘어 다음 줄 이름을 '값'으로 읽는 오탐이 난다.
    "env_assignment": re.compile(
        r"^[+ ]?[ \t]*(?:export[ \t]+)?(?:OPENROUTER_KEY|JWT_SECRET|SERVICE_TOKEN|SEED_PASSWORD|[A-Z_]*API_KEY|[A-Z_]*_PASSWORD)"
        r"[ \t]*=[ \t]*['\"]?(?!\$|<|\{|os\.|your|xxx|change)[^\s'\"#]{6,}", re.M),
}


def git(*args: str) -> str:
    r = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return r.stdout


def worktree_files() -> list[Path]:
    out = git("ls-files", "-co", "--exclude-standard", "-z")
    files = [ROOT / p for p in out.split("\0") if p]
    return [f for f in files if f.is_file() and f.name != ".env" and f.suffix.lower() not in (".db", ".png", ".jpg", ".ico", ".pyc")]


def env_values() -> dict[str, str]:
    env_file = ROOT / ".env"
    if not env_file.exists():
        return {}
    from dotenv import dotenv_values
    # 비밀값 이름만 본다(LLM_MODELS·DB_PATH처럼 공개 설정값은 문서에 나와도 됨)
    secret_name = re.compile(r"KEY|SECRET|TOKEN|PASSWORD|PASS\b", re.I)
    return {k: v for k, v in dotenv_values(env_file).items() if v and len(v.strip()) >= 8 and secret_name.search(k)}


def hits(text: str) -> list[str]:
    return [name for name, rx in PATTERNS.items() if rx.search(text)]


def test_env_not_tracked_and_ignored():
    assert git("ls-files", ".env").strip() == "", ".env가 git에 추적되고 있음"
    assert git("log", "--all", "--format=%h", "--", ".env").strip() == "", ".env가 과거 커밋에 들어간 적 있음"
    assert git("check-ignore", ".env").strip() == ".env", ".env가 .gitignore에 없음"


def test_history_has_no_secret_patterns():
    found = []
    commit = None
    for line in git("log", "-p", "--all", "--format=COMMIT %h").splitlines():
        if line.startswith("COMMIT "):
            commit = line[7:]
            continue
        if line.startswith("+") and not line.startswith("+++"):
            for h in hits(line):
                found.append((commit, h))
    assert not found, f"히스토리에서 비밀값 패턴: {sorted(set(found))}"


def test_worktree_has_no_secret_patterns():
    found = []
    for f in worktree_files():
        try:
            text = f.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        for h in hits(text):
            found.append((str(f.relative_to(ROOT)), h))
    assert not found, f"작업 트리에서 비밀값 패턴: {found}"


def test_real_env_values_not_in_history_or_worktree():
    vals = env_values()
    if not vals:
        pytest.skip(".env 없음 또는 8자 이상 값 없음")
    history = git("log", "-p", "--all")
    leaked = [k for k, v in vals.items() if v in history]
    for f in worktree_files():
        try:
            text = f.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        leaked += [f"{k}@{f.relative_to(ROOT)}" for k, v in vals.items() if v in text]
    assert not leaked, f".env 실제 값이 커밋/파일에 있음(값은 표시 안 함): {leaked}"


def test_env_assignment_still_catches_real_values():
    """오탐 수정(줄바꿈 제한) 뒤에도 실제 값이 붙은 줄은 걸린다."""
    for line in ("FOO_API_KEY=abcdef123", "OPENROUTER_KEY = abcdef123", "export JWT_SECRET='abcdef123'",
                 "+SEED_PASSWORD=abcdef123", "LLM_CUSTOM_QWEN_API_KEY=abcdef123\nOTHER=1"):
        assert PATTERNS["env_assignment"].search(line), line


def test_env_assignment_ignores_empty_value_before_next_name():
    """빈 값(.env.example) 다음 줄에 이름만 있어도 줄바꿈을 넘어 값으로 읽지 않는다."""
    example = "LLM_CUSTOM_QWEN_API_KEY=\nLLM_CUSTOM_QWEN_MODEL=\nOPENROUTER_KEY=\nJWT_SECRET=\n"
    assert not PATTERNS["env_assignment"].search(example)


def test_private_endpoint_pattern_detects_and_ignores_word():
    pat = PATTERNS["private_endpoint"]
    assert pat.search("BASE_URL=https://abc123-8000.proxy.run" + "pod.net/v1")  # 조각으로 이어 붙여 이 파일 자체가 안 걸리게
    assert pat.search("https://x1.tryclou" + "dflare.com")
    assert not pat.search("본인 소유 RunPod 서버(주소는 .env)")
