"""E2E 공통: 시드 → backend + agent 실제 기동(LLM_FAKE=1, MCP_MOCK=0) → 테스트 → 서버 종료.

격리(결정-기록 참고):
- DB는 임시 폴더의 새 파일(`DB_PATH`). 다른 세션이 쓰는 `backend/data/shop.db`를 건드리지 않는다.
- `JWT_SECRET`·`SERVICE_TOKEN`·`SEED_PASSWORD`는 실행마다 새로 만든다. `.env` 값을 읽거나 출력하지 않는다.
  (각 서비스의 load_dotenv(override=False)는 이미 넣은 환경변수를 덮어쓰지 않는다.)
- `OPENROUTER_KEY`를 빈 값으로 넣어 실제 LLM 호출이 원천적으로 불가능하게 한다. `LLM_FAKE=1`.
- 포트는 기본으로 빈 포트를 고른다(다른 세션의 :8000/:8200 서버와 겹치지 않게).
  `E2E_BACKEND_PORT`, `E2E_AGENT_PORT`로 고정할 수 있다. 이미 쓰이는 포트면 죽이지 않고 실패한다.

시나리오는 1차-범위 7장 전제대로 시드를 한 번만 만들고 SC-01 → 04 → 05 → 02 → 03 → (SC-06) 순서로 이어서 돈다.
파일 이름 순서(test_1_*, test_2_*, test_3_*)와 파일 안 함수 순서가 곧 실행 순서다.
"""
from __future__ import annotations

import json
import os
import secrets
import socket
import sqlite3
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[2]
PY = ROOT / ".venv" / "Scripts" / "python.exe"
if not PY.exists():  # 다른 OS나 venv 위치
    PY = Path(sys.executable)
DEMO = {d["scenario"]: d for d in json.loads((ROOT / "backend" / "seed" / "demo_inquiries.json").read_text(encoding="utf-8"))}


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _port_in_use(port: int) -> bool:
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", port)) == 0


def _kill_tree(p: subprocess.Popen) -> None:
    """이 테스트가 띄운 프로세스(와 그 자식 cs_mcp)만 PID로 종료."""
    if p.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], capture_output=True)
    else:
        p.terminate()
    try:
        p.wait(timeout=10)
    except subprocess.TimeoutExpired:
        p.kill()


def _wait_http(url: str, proc: subprocess.Popen, log: Path, timeout: float = 40.0) -> None:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if proc.poll() is not None:
            raise RuntimeError(f"서버가 바로 종료됨({url}). 로그: {log}\n" + log.read_text(encoding="utf-8", errors="replace")[-2000:])
        try:
            httpx.get(url, timeout=1.0)
            return
        except httpx.HTTPError:
            time.sleep(0.3)
    raise RuntimeError(f"서버 응답 없음({url}). 로그: {log}")


@dataclass
class Stack:
    backend_url: str
    agent_url: str
    db_path: Path
    log_dir: Path
    password: str
    service_token: str
    env: dict
    owner: httpx.Client = None
    staff: httpx.Client = None
    customers: dict = field(default_factory=dict)
    inquiry_ids: dict = field(default_factory=dict)  # "SC-01" → inquiry id (다음 테스트가 이어 씀)
    approval_ids: dict = field(default_factory=dict)

    # ---------- 공통 동작 ----------
    def login(self, username: str) -> httpx.Client:
        c = httpx.Client(base_url=self.backend_url, timeout=20.0)
        r = c.post("/api/auth/login", json={"username": username, "password": self.password})
        assert r.status_code == 200, r.text
        c.headers["Authorization"] = f"Bearer {r.json()['token']}"
        return c

    def set_clock(self, iso: str) -> dict:
        r = self.owner.put("/api/clock", json={"now": iso})
        assert r.status_code == 200, r.text
        return r.json()

    def register(self, sc: str, *, auto_process: bool = True) -> dict:
        d = DEMO[sc]
        r = self.owner.post("/api/inquiries", json={
            "customer_id": self.customers[d["customer_code"]], "channel": d["channel"], "body": d["body"],
            "has_attachment": d["has_attachment"], "attachment_note": d["attachment_note"],
            "parent_inquiry_id": None, "auto_process": auto_process})
        assert r.status_code == 201, r.text
        return r.json()

    def detail(self, iid: int) -> dict:
        r = self.owner.get(f"/api/inquiries/{iid}")
        assert r.status_code == 200, r.text
        return r.json()

    def wait_run(self, iid: int, timeout: float = 90.0) -> dict:
        """agent run이 끝날 때까지(succeeded/failed/skipped) 문의 상세를 폴링."""
        end = time.monotonic() + timeout
        d = None
        while time.monotonic() < end:
            d = self.detail(iid)
            runs = d.get("runs") or []
            if runs and runs[0]["status"] in ("succeeded", "failed", "skipped"):
                return d
            time.sleep(0.4)
        raise AssertionError(f"agent run 시간 초과(inquiry {iid}): {json.dumps((d or {}).get('runs'), ensure_ascii=False)}")

    def svc_headers(self, inquiry_id: int) -> dict:
        return {"X-Service-Token": self.service_token, "X-Inquiry-Id": str(inquiry_id)}

    def db(self) -> sqlite3.Connection:
        conn = sqlite3.connect(f"file:{self.db_path}?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row
        return conn


@pytest.fixture(scope="session")
def stack(tmp_path_factory) -> Stack:
    work = tmp_path_factory.mktemp("e2e")
    log_dir = work / "logs"
    log_dir.mkdir()
    db_path = work / "shop.db"
    bport = int(os.getenv("E2E_BACKEND_PORT") or _free_port())
    aport = int(os.getenv("E2E_AGENT_PORT") or _free_port())
    for p in (bport, aport):
        if _port_in_use(p):
            pytest.fail(f"포트 {p}가 이미 사용 중입니다(다른 세션 서버일 수 있어 종료하지 않음). 다른 포트를 지정하세요.")

    password = secrets.token_urlsafe(12)
    token = secrets.token_urlsafe(32)
    env = dict(os.environ)
    env.update({
        "DB_PATH": str(db_path),
        "JWT_SECRET": secrets.token_urlsafe(32),
        "SERVICE_TOKEN": token,
        "SEED_PASSWORD": password,
        "APP_NOW": "",
        "AGENT_URL": f"http://127.0.0.1:{aport}",
        "BACKEND_URL": f"http://127.0.0.1:{bport}",
        "LLM_FAKE": "1",
        "MCP_MOCK": "0",
        "OPENROUTER_KEY": "",          # 실제 LLM 호출 불가능하게
        "MONITOR_INTERVAL_SEC": "0",
        "PYTHONUTF8": "1",
        "PYTHONIOENCODING": "utf-8",
    })

    # 1) seed
    r = subprocess.run([str(PY), str(ROOT / "backend" / "seed" / "seed.py")], env=env, cwd=ROOT,
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    assert r.returncode == 0, f"seed 실패: {r.stdout}\n{r.stderr}"

    # 2) backend, agent 기동
    procs = []
    flags = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
    blog, alog = log_dir / "backend.log", log_dir / "agent.log"
    bf = af = None
    try:
        bf = open(blog, "w", encoding="utf-8")
        procs.append(subprocess.Popen([str(PY), "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(bport)],
                                      cwd=ROOT / "backend", env=env, stdout=bf, stderr=subprocess.STDOUT, creationflags=flags))
        af = open(alog, "w", encoding="utf-8")
        procs.append(subprocess.Popen([str(PY), "-m", "uvicorn", "cs_agent.server:app", "--host", "127.0.0.1", "--port", str(aport)],
                                      cwd=ROOT / "agent", env=env, stdout=af, stderr=subprocess.STDOUT, creationflags=flags))
        _wait_http(f"http://127.0.0.1:{bport}/openapi.json", procs[0], blog)
        _wait_http(f"http://127.0.0.1:{aport}/health", procs[1], alog)

        s = Stack(backend_url=f"http://127.0.0.1:{bport}", agent_url=f"http://127.0.0.1:{aport}", db_path=db_path,
                  log_dir=log_dir, password=password, service_token=token, env=env)
        s.owner = s.login("owner")
        s.staff = s.login("staff")
        s.customers = {x["customer_code"]: x["id"] for x in s.owner.get("/api/customers").json()["items"]}
        print(f"\n[e2e] backend {s.backend_url}  agent {s.agent_url}  db {db_path}  logs {log_dir}")
        yield s
        s.owner.close()
        s.staff.close()
    finally:
        for p in reversed(procs):
            _kill_tree(p)
        keep = os.getenv("E2E_KEEP_DB")  # 측정 스크립트(tests/metrics)가 끝난 DB를 가져가는 용도. 임시 DB의 복사본만 만든다.
        if keep and db_path.exists():
            import sqlite3
            src, dst = sqlite3.connect(str(db_path)), sqlite3.connect(keep)
            src.backup(dst)
            src.close()
            dst.close()
        left = [p for p in (bport, aport) if _port_in_use(p)]
        print(f"[e2e] 서버 종료 {'확인' if not left else f'실패: 포트 {left} 아직 열림'}")
        for f in (bf, af):
            if f:
                f.close()
