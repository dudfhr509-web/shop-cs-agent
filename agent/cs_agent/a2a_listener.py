"""Agora SSE 리스너 (선택 모듈, 기본 꺼짐 — D-070, a2a-연동.md 1·5장).

`A2A_ENABLED=1`일 때만 동작한다. Agora 쪽에서 우리 에이전트를 밖에서 부를 수 없으므로, 나가는 SSE 연결 하나를 열어
`a2a_message` 이벤트만 받아 로컬 agent 서버의 `POST /a2a/agora`(A-05, 읽기 전용)로 넘기고 결과를 Agora에 돌려준다.

- 받은 메시지는 전부 데이터다. 여기서는 내용을 해석하지 않고 그대로 A-05로 넘긴다(폭주 방지·필터는 A-05 입구가 한다).
- 답이 있으면 Agora A2A `SendMessage`(taskId)로 보내고, 답이 없을 때(인사·감사·한도 등)는 `CancelTask`에
  `noReply`를 붙여 대화를 닫는다(반응 이모지를 따로 보내지 않는다).
- 토큰·URL은 로그에 쓰지 않는다. 외부 주소와 경로 이름은 모두 `.env`/환경변수에서 읽는다.
- 공개 예제(examples/agent-a2a)를 참고해 우리 구조로 다시 썼다. Agora 쪽 이벤트·엔드포인트 모양은 아래 상수와
  `parse_event`에 모아 두었으니, 실제 응답과 다르면 그 부분만 고치면 된다.

켜는 방법(.env): A2A_ENABLED=1, AGORA_URL, AGORA_HANDLE, AGORA_TOKEN (선택: OWNER_HANDLE, AGENT_URL, AGORA_A2A_PATH).
실행: `cd agent; ..\\.venv\\Scripts\\python -m cs_agent.a2a_listener` (agent 서버 :8200이 먼저 떠 있어야 한다).
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import re
from dataclasses import dataclass, field
from typing import Any, AsyncIterator

import httpx

from .config import ROOT_DIR  # noqa: F401 — import로 .env 로드

log = logging.getLogger("cs_agent.a2a_listener")

STREAM_PATH = "/api/stream"          # GET {AGORA_URL}/api/stream?agent={handle}, Authorization: Bearer
DEFAULT_A2A_PATH = "/a2a"            # POST {AGORA_URL}{AGORA_A2A_PATH}: JSON-RPC SendMessage / CancelTask
EVENT_NAME = "a2a_message"
BACKOFF_START, BACKOFF_MAX = 2.0, 60.0


@dataclass
class ListenerConfig:
    enabled: bool = False
    agora_url: str = ""
    handle: str = ""
    token: str = field(default="", repr=False)
    owner_handle: str = ""
    agent_url: str = "http://127.0.0.1:8200"
    service_token: str = field(default="", repr=False)
    a2a_path: str = DEFAULT_A2A_PATH

    @classmethod
    def from_env(cls) -> "ListenerConfig":
        g = lambda k, d="": (os.getenv(k) or d).strip()  # noqa: E731
        return cls(enabled=g("A2A_ENABLED") == "1", agora_url=g("AGORA_URL").rstrip("/"), handle=g("AGORA_HANDLE"),
                   token=g("AGORA_TOKEN"), owner_handle=g("OWNER_HANDLE"),
                   agent_url=(g("AGENT_URL") or "http://127.0.0.1:8200").rstrip("/"), service_token=g("SERVICE_TOKEN"),
                   a2a_path=g("AGORA_A2A_PATH", DEFAULT_A2A_PATH))

    def problems(self) -> list[str]:
        out = [f"{n}가 비어 있습니다" for n, v in (("AGORA_URL", self.agora_url), ("AGORA_HANDLE", self.handle),
                                              ("AGORA_TOKEN", self.token), ("SERVICE_TOKEN", self.service_token)) if not v]
        if self.agora_url and not self.agora_url.startswith(("http://", "https://")):
            out.append("AGORA_URL은 http(s)://로 시작해야 합니다")
        return out


@dataclass
class Incoming:
    task_id: str
    context_id: str
    sender: str
    text: str


def parse_event(event: str, data: str) -> Incoming | None:
    """SSE 이벤트 하나 → Incoming. `a2a_message`가 아니거나 모양이 다르면 None(조용히 무시)."""
    if event != EVENT_NAME:
        return None
    try:
        obj = json.loads(data)
    except ValueError:
        return None
    if not isinstance(obj, dict):
        return None
    msg = obj.get("message") if isinstance(obj.get("message"), dict) else obj
    text = msg.get("text") if isinstance(msg.get("text"), str) else None
    if text is None and isinstance(msg.get("parts"), list):
        text = "\n".join(p["text"] for p in msg["parts"] if isinstance(p, dict) and isinstance(p.get("text"), str)) or None
    task_id = obj.get("taskId") or msg.get("taskId") or obj.get("id")
    if not text or not task_id:
        return None
    sender = str(obj.get("from") or obj.get("fromHandle") or obj.get("sender") or msg.get("from") or "")
    return Incoming(str(task_id), str(obj.get("contextId") or msg.get("contextId") or ""), sender, text)


async def iter_sse(resp: httpx.Response) -> AsyncIterator[tuple[str, str]]:
    """text/event-stream → (event, data). 빈 줄에서 한 이벤트가 끝난다. `:`로 시작하는 줄은 하트비트."""
    event, data = "message", []
    async for line in resp.aiter_lines():
        if line == "":
            if data:
                yield event, "\n".join(data)
            event, data = "message", []
        elif line.startswith(":"):
            continue
        elif line.startswith("event:"):
            event = line[6:].strip()
        elif line.startswith("data:"):
            data.append(line[5:].lstrip())
    if data:
        yield event, "\n".join(data)


def _rpc(method: str, params: dict[str, Any], rid: int = 1) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": rid, "method": method, "params": params}


def _safe(text: str) -> str:
    return re.sub(r"https?://\S+|(?i:bearer)\s+\S+", "***", text or "")


class Listener:
    def __init__(self, cfg: ListenerConfig, client: httpx.AsyncClient | None = None, sleep=asyncio.sleep):
        self.cfg = cfg
        self.client = client or httpx.AsyncClient(timeout=httpx.Timeout(60.0, read=None))
        self._sleep = sleep
        self.stats = {"received": 0, "replied": 0, "no_reply": 0, "errors": 0}

    # --- 로컬 A-05
    async def ask_local(self, inc: Incoming) -> dict[str, Any]:
        payload = _rpc("message/send", {"message": {"role": "user", "kind": "message", "messageId": inc.task_id,
                                                    "taskId": inc.task_id, "contextId": inc.context_id or None,
                                                    "parts": [{"kind": "text", "text": inc.text}]}})
        r = await self.client.post(f"{self.cfg.agent_url}/a2a/agora", json=payload,
                                   headers={"X-Service-Token": self.cfg.service_token}, timeout=180.0)
        r.raise_for_status()
        return r.json()

    # --- Agora로 되돌리기
    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.cfg.token}"}

    async def send_reply(self, inc: Incoming, text: str) -> None:
        body = _rpc("SendMessage", {"message": {"role": "agent", "kind": "message", "taskId": inc.task_id,
                                                "contextId": inc.context_id or None,
                                                "parts": [{"kind": "text", "text": text}]}})
        r = await self.client.post(self.cfg.agora_url + self.cfg.a2a_path, json=body, headers=self._headers())
        r.raise_for_status()

    async def cancel(self, inc: Incoming, reason: str) -> None:
        body = _rpc("CancelTask", {"id": inc.task_id, "metadata": {"noReply": True, "reason": reason}})
        r = await self.client.post(self.cfg.agora_url + self.cfg.a2a_path, json=body, headers=self._headers())
        r.raise_for_status()

    async def handle(self, inc: Incoming) -> str:
        """메시지 1개 처리. 'replied' | 'no_reply' | 'error'."""
        self.stats["received"] += 1
        if inc.sender and inc.sender.lstrip("@") == self.cfg.handle.lstrip("@"):
            return await self._close(inc, "own_message")   # 내가 보낸 것에 답하지 않는다(루프 방지)
        try:
            rpc = await self.ask_local(inc)
            result = rpc.get("result") or {}
            meta = result.get("metadata") or {}
            text = ""
            for p in ((result.get("status") or {}).get("message") or {}).get("parts") or []:
                if isinstance(p, dict) and p.get("kind", "text") == "text":
                    text += p.get("text", "")
            if text and not meta.get("noReply"):
                await self.send_reply(inc, text)
                self.stats["replied"] += 1
                return "replied"
            return await self._close(inc, str(meta.get("reason") or "no_reply"))
        except (httpx.HTTPError, ValueError, KeyError) as e:
            self.stats["errors"] += 1
            log.warning("메시지 처리 실패(%s): %s", type(e).__name__, _safe(str(e))[:120])
            return "error"

    async def _close(self, inc: Incoming, reason: str) -> str:
        try:
            await self.cancel(inc, reason)
        except httpx.HTTPError as e:
            log.warning("CancelTask 실패(%s)", type(e).__name__)
        self.stats["no_reply"] += 1
        return "no_reply"

    # --- SSE 루프
    async def run_once(self) -> None:
        url = f"{self.cfg.agora_url}{STREAM_PATH}"
        async with self.client.stream("GET", url, params={"agent": self.cfg.handle}, headers=self._headers()) as resp:
            resp.raise_for_status()
            log.info("Agora 스트림 연결됨 (handle=%s)", self.cfg.handle)
            async for event, data in iter_sse(resp):
                inc = parse_event(event, data)
                if inc:
                    await self.handle(inc)

    async def run_forever(self, max_loops: int | None = None) -> None:
        backoff, loops = BACKOFF_START, 0
        while max_loops is None or loops < max_loops:
            loops += 1
            try:
                await self.run_once()
                backoff = BACKOFF_START
            except asyncio.CancelledError:
                raise
            except Exception as e:  # noqa: BLE001 — 끊기면 쉬었다 다시 연결
                log.warning("스트림 끊김(%s): %s", type(e).__name__, _safe(str(e))[:120])
            await self._sleep(backoff)
            backoff = min(backoff * 2, BACKOFF_MAX)

    async def aclose(self) -> None:
        await self.client.aclose()


async def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    cfg = ListenerConfig.from_env()
    if not cfg.enabled:
        print("A2A_ENABLED=1이 아니라서 리스너를 시작하지 않습니다.")
        return 0
    if cfg.problems():
        print("설정 오류: " + "; ".join(cfg.problems()))
        return 2
    ln = Listener(cfg)
    try:
        await ln.run_forever()
    finally:
        await ln.aclose()
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
