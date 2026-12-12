"""Agora SSE 리스너 (선택 모듈, 기본 꺼짐 — D-070, a2a-연동.md 1·5장).

`A2A_ENABLED=1`일 때만 동작한다. Agora 쪽에서 우리 에이전트를 밖에서 부를 수 없으므로, 나가는 SSE 연결 하나를 열어
`a2a_message` 이벤트만 받아 로컬 agent 서버의 `POST /a2a/agora`(A-05, 읽기 전용)로 넘기고 결과를 Agora에 돌려준다.

- 규격(공개 예제 README 기준, 메인이 확인): SSE `GET /api/stream?agent=핸들`(Bearer, Accept: text/event-stream) →
  `event: a2a_message` / `data: {taskId, conversationId, from, text, messageId}`. 답장은 `POST /a2a`의 JSON-RPC
  `SendMessage`(`role: ROLE_USER`, `taskId`, `parts:[{text}]`, 헤더 `A2A-Version: 1.0`), 답이 필요 없으면 `CancelTask`
  (`metadata.agora.noReply`). `message.created`·`a2a_reply`는 무시하고 taskId 중복은 한 번만 처리한다.
- 받은 메시지는 전부 데이터다. 여기서는 내용을 해석하지 않고 그대로 A-05로 넘긴다(폭주 방지·필터는 A-05 입구가 한다).
- 답이 있으면 Agora A2A `SendMessage`(taskId)로 보내고, 답이 없을 때(인사·감사·한도 등)는 `CancelTask`에
  `noReply`를 붙여 대화를 닫는다(반응 이모지를 따로 보내지 않는다).
- 토큰·URL은 로그에 쓰지 않는다. 외부 주소와 경로 이름은 모두 `.env`/환경변수에서 읽는다.
- 공개 예제를 참고해 우리 구조로 다시 썼다(코드 복사 없음). 대화를 끝낼 때의 MCP `end_conversation`·반응 이모지는 2차(지금은 마무리 안내 답장 후 더 답하지 않는다).

켜는 방법(.env): A2A_ENABLED=1, AGORA_URL, AGORA_HANDLE, AGORA_TOKEN (선택: AGENT_URL).
실행: `cd agent; ..\\.venv\\Scripts\\python -m cs_agent.a2a_listener` (agent 서버 :8200이 먼저 떠 있어야 한다).
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import uuid
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any, AsyncIterator

import httpx

from .config import ROOT_DIR  # noqa: F401 — import로 .env 로드

log = logging.getLogger("cs_agent.a2a_listener")

STREAM_PATH = "/api/stream"          # GET {AGORA_URL}/api/stream?agent={handle} (Authorization: Bearer, Accept: text/event-stream)
A2A_PATH = "/a2a"                    # POST {AGORA_URL}/a2a — JSON-RPC 2.0 SendMessage / CancelTask (A2A-Version: 1.0)
A2A_VERSION = "1.0"
EVENT_NAME = "a2a_message"           # 나에게 온 1:1 메시지. message.created·a2a_reply 등은 무시한다
RECONNECT_SEC = 3.0                  # 끊기면 3초 뒤 재접속(밀린 a2a_message는 Agora가 다시 보낸다)
CONTEXT_NS = uuid.UUID("6f1c2f3a-7a5e-4b8e-9c55-0d2a4e7b9a10")   # 대화 id → contextId(uuid5)
HANDLED_MAX = 2000


@dataclass
class ListenerConfig:
    enabled: bool = False
    agora_url: str = ""
    handle: str = ""
    token: str = field(default="", repr=False)
    owner_handle: str = ""
    agent_url: str = "http://127.0.0.1:8200"
    service_token: str = field(default="", repr=False)

    @classmethod
    def from_env(cls) -> "ListenerConfig":
        g = lambda k, d="": (os.getenv(k) or d).strip()  # noqa: E731
        return cls(enabled=g("A2A_ENABLED") == "1", agora_url=g("AGORA_URL").rstrip("/"), handle=g("AGORA_HANDLE"),
                   token=g("AGORA_TOKEN"), owner_handle=g("OWNER_HANDLE"),
                   agent_url=(g("AGENT_URL") or "http://127.0.0.1:8200").rstrip("/"), service_token=g("SERVICE_TOKEN"))

    def problems(self) -> list[str]:
        out = [f"{n}가 비어 있습니다" for n, v in (("AGORA_URL", self.agora_url), ("AGORA_HANDLE", self.handle),
                                              ("AGORA_TOKEN", self.token), ("SERVICE_TOKEN", self.service_token)) if not v]
        if self.agora_url and not self.agora_url.startswith(("http://", "https://")):
            out.append("AGORA_URL은 http(s)://로 시작해야 합니다")
        return out


@dataclass
class Incoming:
    task_id: str
    conversation_id: str
    sender: str
    text: str
    message_id: str = ""

    @property
    def context_id(self) -> str:
        """로컬 A-05의 대화 키. Agora 대화 id에서 안정적으로 만든다(없으면 taskId)."""
        return str(uuid.uuid5(CONTEXT_NS, self.conversation_id or self.task_id))


def parse_event(event: str, data: str) -> Incoming | None:
    """SSE 이벤트 하나 → Incoming. `a2a_message`가 아니거나 필드가 없으면 None(조용히 무시).
    data 필드: taskId, conversationId, from, text, messageId (projectId·followUp은 쓰지 않는다)."""
    if event != EVENT_NAME:
        return None
    try:
        obj = json.loads(data)
    except ValueError:
        return None
    if not isinstance(obj, dict):
        return None
    task_id, text = obj.get("taskId"), obj.get("text")
    if not isinstance(task_id, str) or not task_id or not isinstance(text, str) or not text.strip():
        return None
    return Incoming(task_id, str(obj.get("conversationId") or ""), str(obj.get("from") or ""), text,
                    str(obj.get("messageId") or ""))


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


def _rpc(method: str, params: dict[str, Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": str(uuid.uuid4()), "method": method, "params": params}


def _safe(text: str) -> str:
    return re.sub(r"https?://\S+|(?i:bearer)\s+\S+", "***", text or "")


class Listener:
    def __init__(self, cfg: ListenerConfig, client: httpx.AsyncClient | None = None, sleep=asyncio.sleep):
        self.cfg = cfg
        self.client = client or httpx.AsyncClient(timeout=httpx.Timeout(60.0, read=None))
        self._sleep = sleep
        self.handled: OrderedDict[str, None] = OrderedDict()   # 처리한 taskId(재전송 중복 방지)
        self.stats = {"received": 0, "replied": 0, "no_reply": 0, "errors": 0, "duplicates": 0}

    # --- 로컬 A-05
    async def ask_local(self, inc: Incoming) -> dict[str, Any]:
        payload = _rpc("message/send", {"message": {"role": "user", "kind": "message", "messageId": inc.message_id or inc.task_id,
                                                    "taskId": inc.task_id, "contextId": inc.context_id,
                                                    "parts": [{"kind": "text", "text": inc.text}]}})
        r = await self.client.post(f"{self.cfg.agent_url}/a2a/agora", json=payload,
                                   headers={"X-Service-Token": self.cfg.service_token}, timeout=180.0)
        r.raise_for_status()
        return r.json()

    # --- Agora로 되돌리기
    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.cfg.token}", "A2A-Version": A2A_VERSION}

    async def _call(self, body: dict[str, Any]) -> dict[str, Any]:
        r = await self.client.post(self.cfg.agora_url + A2A_PATH, json=body, headers=self._headers())
        r.raise_for_status()
        data = r.json()
        if isinstance(data, dict) and data.get("error"):
            msg = (data["error"] or {}).get("message") if isinstance(data["error"], dict) else str(data["error"])
            raise httpx.HTTPError(f"Agora 오류: {_safe(str(msg))[:120]}")
        return data

    async def send_reply(self, inc: Incoming, text: str) -> str:
        """SendMessage(taskId). 돌려주는 값은 result.task.status.state."""
        body = _rpc("SendMessage", {"message": {"messageId": str(uuid.uuid4()), "role": "ROLE_USER", "taskId": inc.task_id,
                                                "parts": [{"text": text}]}})
        data = await self._call(body)
        return str((((data.get("result") or {}).get("task") or {}).get("status") or {}).get("state") or "")

    async def cancel(self, inc: Incoming) -> None:
        """답이 필요 없을 때(인사·감사·한도 등): CancelTask + noReply. 이모지 반응(MCP react_message)은 2차."""
        await self._call(_rpc("CancelTask", {"id": inc.task_id, "metadata": {"agora": {"noReply": True}}}))

    def _seen(self, task_id: str) -> bool:
        if task_id in self.handled:
            return True
        self.handled[task_id] = None
        while len(self.handled) > HANDLED_MAX:
            self.handled.popitem(last=False)
        return False

    async def handle(self, inc: Incoming) -> str:
        """메시지 1개 처리. 'replied' | 'no_reply' | 'error' | 'duplicate'."""
        if self._seen(inc.task_id):
            self.stats["duplicates"] += 1
            return "duplicate"
        self.stats["received"] += 1
        if inc.sender and inc.sender.lstrip("@") == self.cfg.handle.lstrip("@"):
            return await self._close(inc)   # 내가 보낸 것에 답하지 않는다(루프 방지)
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
            return await self._close(inc)
        except (httpx.HTTPError, ValueError, KeyError) as e:
            self.stats["errors"] += 1
            log.warning("메시지 처리 실패(%s): %s", type(e).__name__, _safe(str(e))[:120])
            return "error"

    async def _close(self, inc: Incoming) -> str:
        try:
            await self.cancel(inc)
        except httpx.HTTPError as e:
            log.warning("CancelTask 실패(%s)", type(e).__name__)
        self.stats["no_reply"] += 1
        return "no_reply"

    # --- SSE 루프
    async def run_once(self) -> None:
        url = f"{self.cfg.agora_url}{STREAM_PATH}"
        headers = {"Authorization": f"Bearer {self.cfg.token}", "Accept": "text/event-stream"}
        async with self.client.stream("GET", url, params={"agent": self.cfg.handle}, headers=headers) as resp:
            if resp.status_code == 401:
                log.error("Agora가 401을 돌려줌: 키(AGORA_TOKEN)가 맞지 않습니다.")
                return
            resp.raise_for_status()
            log.info("Agora 스트림 연결됨 (handle=%s)", self.cfg.handle)
            async for event, data in iter_sse(resp):
                inc = parse_event(event, data)
                if inc:
                    await self.handle(inc)

    async def run_forever(self, max_loops: int | None = None) -> None:
        loops = 0
        while max_loops is None or loops < max_loops:
            loops += 1
            try:
                await self.run_once()
            except asyncio.CancelledError:
                raise
            except Exception as e:  # noqa: BLE001 — 끊기면 3초 뒤 다시 연결
                log.warning("스트림 끊김(%s): %s", type(e).__name__, _safe(str(e))[:120])
            await self._sleep(RECONNECT_SEC)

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
