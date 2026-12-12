"""테스트 공통: 임시 DB에 시드를 넣고, 비밀값은 테스트마다 새로 만든다(.env 값 안 씀, 출력 안 함).

agent 서비스 호출(agent_client.start_run)은 가짜로 바꿔 끼우고, 테스트가 에이전트 역할을 직접 한다
(PATCH agent-runs → 도구 경로 호출 → succeeded). 실제 LLM·네트워크 호출 없음.
"""
import os
import secrets
import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(BACKEND / "seed"))

# app import 전에 환경변수를 넣는다(config의 load_dotenv는 이미 있는 값을 덮어쓰지 않음).
PASSWORD = secrets.token_urlsafe(12)
os.environ["JWT_SECRET"] = secrets.token_urlsafe(32)
os.environ["SERVICE_TOKEN"] = secrets.token_urlsafe(32)
os.environ["SEED_PASSWORD"] = PASSWORD
os.environ["APP_NOW"] = ""
os.environ["AGENT_URL"] = "http://127.0.0.1:9"
os.environ["LLM_FAKE"] = "1"
os.environ["DUPLICATE_WINDOW_MIN"] = "0"  # 중복 감지는 test_intake에서만 켠다(시나리오 테스트가 같은 문의를 되풀이 등록)
for _k in ("ASSISTANT_DAILY_LIMIT", "ASSISTANT_STAFF_DAILY_LIMIT", "ASSISTANT_MAX_LLM_CALLS"):
    os.environ[_k] = ""  # 기본값(12·6·3)으로 테스트. .env 값에 흔들리지 않게


@pytest.fixture(scope="module")
def client(tmp_path_factory, monkeypatch_module):
    db_path = tmp_path_factory.mktemp("db") / "shop.db"
    os.environ["DB_PATH"] = str(db_path)
    import seed as seedmod
    from app import auth

    conn = seedmod.reset_db(db_path)
    with conn:
        seedmod.seed(conn, auth.hash_password(PASSWORD))
    conn.close()

    from fastapi.testclient import TestClient
    from app.main import app
    from app.services import agent_client

    calls, turn_calls = [], []
    monkeypatch_module.setattr(agent_client, "start_run", lambda run_id, inquiry_id, trigger="auto": calls.append(run_id))
    monkeypatch_module.setattr(agent_client, "start_assistant_turn", lambda turn_id: turn_calls.append(turn_id))
    with TestClient(app) as c:
        c.agent_calls = calls
        c.turn_calls = turn_calls
        yield c


@pytest.fixture(scope="module")
def monkeypatch_module():
    mp = pytest.MonkeyPatch()
    yield mp
    mp.undo()


def login(client, username="owner"):
    r = client.post("/api/auth/login", json={"username": username, "password": PASSWORD})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def svc():
    return {"X-Service-Token": os.environ["SERVICE_TOKEN"]}


class Agent:
    """테스트용 에이전트 역할: 가짜 LLM이 하는 도구 호출을 그대로 재현."""

    def __init__(self, client, inquiry_id, run_id):
        self.c, self.iid, self.run_id = client, inquiry_id, run_id

    def start(self):
        r = self.c.patch(f"/api/internal/agent-runs/{self.run_id}", json={"status": "running"}, headers=svc())
        assert r.status_code == 200, r.text
        return r.json()

    def context(self):
        r = self.c.get(f"/api/internal/inquiries/{self.iid}/context", headers=svc())
        assert r.status_code == 200, r.text
        return r.json()

    def raw(self, tool, args):
        return self.c.post(f"/api/agent-tools/{tool}", json=args,
                           headers={**svc(), "X-Inquiry-Id": str(self.iid), "X-Run-Id": str(self.run_id)})

    def tool(self, tool, args):
        r = self.raw(tool, args)
        assert r.status_code == 200, f"{tool}: {r.status_code} {r.text}"
        return r.json()

    def finish(self, llm_calls, final_message="끝"):
        r = self.c.patch(f"/api/internal/agent-runs/{self.run_id}",
                         json={"status": "succeeded", "llm_calls": llm_calls, "fake_mode": True, "models_used": ["fake"],
                               "final_message": final_message}, headers=svc())
        assert r.status_code == 200, r.text
        return r.json()


def set_clock(client, h, iso):
    r = client.put("/api/clock", json={"now": iso}, headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def register(client, h, customer_code, body, clock_iso, channel="talktalk", has_attachment=False, note=None):
    set_clock(client, h, clock_iso)
    cust = [c for c in client.get("/api/customers", headers=h).json()["items"] if c["customer_code"] == customer_code][0]
    r = client.post("/api/inquiries", headers=h, json={
        "customer_id": cust["id"], "channel": channel, "body": body, "has_attachment": has_attachment,
        "attachment_note": note})
    assert r.status_code == 201, r.text
    d = r.json()
    assert d["agent_error"] is None and d["run"]["status"] == "queued"
    return Agent(client, d["inquiry"]["id"], d["run"]["id"])


class Turn:
    """테스트용 A-04 에이전트 역할: 턴을 만들고, 가짜 LLM이 하는 도구 호출·최종 PATCH를 재현."""

    def __init__(self, client, h, message, page_context=None, conversation_id=None):
        self.c = client
        r = client.post("/api/assistant/turns", headers=h,
                        json={"message": message, "page_context": page_context, "conversation_id": conversation_id})
        assert r.status_code == 202, r.text
        self.created = r.json()
        self.id = self.created["turn_id"]
        self.h = h

    def start(self):
        r = self.c.patch(f"/api/internal/assistant-turns/{self.id}", json={"status": "running"}, headers=svc())
        assert r.status_code == 200, r.text
        r = self.c.get(f"/api/internal/assistant-turns/{self.id}/context", headers=svc())
        assert r.status_code == 200, r.text
        return r.json()

    def raw(self, tool, args):
        return self.c.post(f"/api/agent-tools/{tool}", json=args, headers={**svc(), "X-Assistant-Turn-Id": str(self.id)})

    def tool(self, tool, args):
        r = self.raw(tool, args)
        assert r.status_code == 200, f"{tool}: {r.status_code} {r.text}"
        return r.json()

    def finish(self, llm_calls, answer, actions=()):
        r = self.c.patch(f"/api/internal/assistant-turns/{self.id}", headers=svc(),
                         json={"status": "succeeded", "llm_calls": llm_calls, "fake_mode": True, "models_used": ["fake"],
                               "answer": answer, "actions": list(actions)})
        assert r.status_code == 200, r.text
        return self.events()

    def events(self, after=0):
        r = self.c.get(f"/api/assistant/turns/{self.id}/events?after={after}", headers=self.h)
        assert r.status_code == 200, r.text
        return r.json()
