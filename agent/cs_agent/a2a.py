"""A2A 입구와 A-05(외부 응대, 읽기 전용) — D-070, docs/01-설계/a2a-연동.md 2~5장.

- `agent_card()` : GET /.well-known/agent-card.json
- `A2AService.handle_rpc()` : POST /a2a/agora (JSON-RPC `message/send`)
- 폭주 방지 4가지는 전부 코드 규칙이다(모델 태그 `[[END]]`는 쓰지 않는다):
  ① 인사·감사·이모지뿐인 메시지는 LLM을 부르지 않고 '확인함'만 ② 대화당 최대 턴 ③ 분당·간격 제한 ④ 반복 유사도.
- 외부 메시지는 전부 데이터. 답변은 나가기 전에 `mask_output`으로 키·토큰·.env 값·로컬 경로를 가린다.
- A-05는 읽기 도구(`docs_tools`)만 쓴다. 쓰기·DB·셸·MCP·외부 호출 도구가 없다.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import time
import uuid
from collections import OrderedDict, deque
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from typing import Any, Callable

from .config import Settings
from .docs_tools import A05_TOOLS, mask_output, run_tool
from .prompts import a05_system_prompt, a05_user_message, wrap_tool_result
from .turns import LLMError, LLMTurn, ToolCall

log = logging.getLogger("cs_agent.a2a")

LIMIT_TEXT = "지금은 응답 호출 한도에 도달해 답할 수 없습니다. 시간이 지난 뒤 다시 문의해 주세요."
FAILED_TEXT = "처리 중 문제가 생겨 답하지 못했습니다. 잠시 후 다시 시도해 주세요."
CLOSING_TEXT = "이 대화는 여기서 마무리하겠습니다. 이어서 궁금한 점은 새 대화로 문의해 주세요."
REPEAT_TEXT = "같은 내용이 반복되고 있어 대화를 마무리하겠습니다. 새로운 질문은 새 대화로 보내 주세요."
NOT_FOUND_TEXT = "문서와 코드에서 확인하지 못했습니다."
REFUSE_TEXT = "그 요청은 처리할 수 없습니다. 이 프로젝트의 설명과 구현 내용에 대한 질문만 답할 수 있습니다."
PROPOSAL_TEXT = "제안 감사합니다. 구현을 약속드릴 수는 없고, 사장님 확인 후 후보 문서에 기록하겠습니다."


# ---------------------------------------------------------------- 설정
def _env_int(name: str, default: int) -> int:
    try:
        return int((os.getenv(name) or "").strip() or default)
    except ValueError:
        return default


def _env_float(name: str, default: float) -> float:
    try:
        return float((os.getenv(name) or "").strip() or default)
    except ValueError:
        return default


@dataclass
class A2AConfig:
    max_turns: int = 20
    rate_per_min: int = 6
    min_gap_sec: float = 5.0
    similarity: float = 0.85
    history_len: int = 8        # 같은 대화로 이어 기억하는 최근 메시지 수
    recent_compare: int = 4     # 반복 비교에 쓰는 최근 메시지 수
    max_llm_calls: int = 4      # A-05 1회 응답당 모델 호출 상한
    max_contexts: int = 200
    max_text_chars: int = 4000
    public_url: str = ""

    @classmethod
    def from_env(cls) -> "A2AConfig":
        return cls(max_turns=_env_int("A2A_MAX_TURNS", 20), rate_per_min=_env_int("A2A_RATE_PER_MIN", 6),
                   min_gap_sec=_env_float("A2A_MIN_GAP_SEC", 5.0), similarity=_env_float("A2A_SIMILARITY", 0.85),
                   max_llm_calls=_env_int("A05_MAX_LLM_CALLS", 4), public_url=(os.getenv("A2A_PUBLIC_URL") or "").strip())


# ---------------------------------------------------------------- 인사·감사 판별 (폭주 방지 ①)
_EMOJI_RE = re.compile("[\U0001F000-\U0001FAFF☀-➿⬀-⯿️‍❤]")
_ACK_WORDS = {
    "안녕", "안녕하세요", "안녕하십니까", "하이", "헬로", "반갑습니다", "반가워요", "반가워", "감사", "감사해요", "감사합니다", "감사드립니다",
    "고마워", "고마워요", "고맙습니다", "고맙", "넵", "네", "네네", "넹", "예", "응", "알겠습니다", "알겠어요", "알겠음", "좋아요", "좋습니다",
    "좋아", "굿", "굿굿", "오케이", "오키", "ㅇㅋ", "ㅇㅇ", "확인", "확인했습니다", "확인했어요", "ok", "okay", "thanks", "thx", "thank", "you",
    "hi", "hello", "hey", "good", "great", "nice", "cool", "got", "it", "ㅎㅎ", "ㅋㅋ", "ㅎㅎㅎ", "ㅋㅋㅋ", "!", "수고", "수고하세요", "수고하셨습니다",
    "잘", "부탁드립니다", "부탁", "드려요", "대박", "멋져요", "멋지네요", "굿바이", "bye", "바이", "또", "뵙겠습니다", "봬요",
}
_REQUEST_HINTS = re.compile(r"\?|？|어떻게|왜|무엇|뭐|어디|언제|누가|알려|설명|보여|해\s*줘|해주세요|주세요|있나요|했나요|인가요|일까요|할까요|가능|구현|궁금|방법|차이|이유")


def is_ack(text: str) -> bool:
    """질문·요청 없이 인사·감사·맞장구·이모지뿐인가."""
    t = _EMOJI_RE.sub(" ", text or "")
    if _REQUEST_HINTS.search(t):
        return False
    words = [w for w in re.split(r"[\s,.!~…·ㆍ\-_/]+", t.lower()) if w]
    if not words:
        return True  # 이모지·기호뿐
    if len(t) > 40:
        return False
    return all(re.sub(r"[ㅋㅎㅠㅜ!]+$", "", w) in _ACK_WORDS or set(w) <= set("ㅋㅎㅠㅜㅇ") for w in words)


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s가-힣]", " ", (text or "").lower())).strip()


def similar(a: str, b: str) -> float:
    a, b = _norm(a), _norm(b)
    if not a or not b:
        return 0.0
    return SequenceMatcher(None, a, b).ratio()


# ---------------------------------------------------------------- 대화 상태
@dataclass
class Conversation:
    context_id: str
    incoming: deque = field(default_factory=lambda: deque(maxlen=4))
    outgoing: deque = field(default_factory=lambda: deque(maxlen=4))
    history: deque = field(default_factory=lambda: deque(maxlen=8))   # (role, text)
    turns: int = 0
    ended: bool = False
    last_reply_at: float | None = None


@dataclass
class A2AResult:
    state: str                      # completed | rejected | failed
    text: str | None = None
    no_reply: bool = False
    reason: str = ""
    task_id: str = ""
    context_id: str = ""
    llm_calls: int = 0


# ---------------------------------------------------------------- A-05 실행
ModelFactory = Callable[[], Any]


def default_a05_factory(settings: Settings, backend: Any) -> ModelFactory:
    def make():
        if settings.fake:
            return FakeA05()
        from .llm import OpenRouterLLM
        return OpenRouterLLM(settings.models, settings.openrouter_key, backend, run_id=None, external=True,
                             min_interval_sec=settings.min_interval_sec, custom_daily_limit=settings.custom_daily_limit)
    return make


async def run_a05(text: str, history: list[tuple[str, str]], model: Any, max_calls: int) -> tuple[str, int]:
    """A-05 한 번. (답, 모델 호출 수). 도구는 읽기 전용 3개뿐이고 이 프로세스 안에서 실행한다."""
    messages: list[dict[str, Any]] = [{"role": "system", "content": a05_system_prompt(max_calls)}]
    for role, t in history:
        messages.append({"role": "user" if role == "user" else "assistant", "content": t})
    messages.append({"role": "user", "content": a05_user_message(text)})
    calls = 0
    for _ in range(max_calls):
        turn: LLMTurn = await model.chat(messages, A05_TOOLS)
        calls += 1
        messages.append(turn.to_message())
        if not turn.tool_calls:
            return (turn.content or "").strip() or NOT_FOUND_TEXT, calls
        for tc in turn.tool_calls:
            result = run_tool(tc.name, tc.arguments)
            messages.append({"role": "tool", "tool_call_id": tc.id, "content": wrap_tool_result(tc.name, result)})
    return NOT_FOUND_TEXT + " (조회 횟수 한도)", calls


class A2AService:
    def __init__(self, settings: Settings, backend: Any = None, model_factory: ModelFactory | None = None,
                 config: A2AConfig | None = None, clock: Callable[[], float] = time.monotonic):
        self.settings = settings
        self.cfg = config or A2AConfig.from_env()
        self.clock = clock
        self.model_factory = model_factory or default_a05_factory(settings, backend)
        self.convs: OrderedDict[str, Conversation] = OrderedDict()
        self.recent: deque[float] = deque()   # 전체 수신 시각(분당 제한)
        self._lock = asyncio.Lock()

    # --- 대화
    def _conv(self, context_id: str) -> Conversation:
        c = self.convs.get(context_id)
        if c is None:
            c = Conversation(context_id)
            c.history = deque(maxlen=self.cfg.history_len)
            c.incoming = deque(maxlen=self.cfg.recent_compare)
            c.outgoing = deque(maxlen=self.cfg.recent_compare)
            self.convs[context_id] = c
            while len(self.convs) > self.cfg.max_contexts:
                self.convs.popitem(last=False)
        else:
            self.convs.move_to_end(context_id)
        return c

    def _done(self, conv: Conversation, text: str | None, state: str, reason: str, no_reply: bool, task_id: str,
              calls: int = 0) -> A2AResult:
        return A2AResult(state=state, text=text, no_reply=no_reply, reason=reason, task_id=task_id,
                         context_id=conv.context_id, llm_calls=calls)

    async def answer(self, text: str, context_id: str | None, task_id: str | None) -> A2AResult:
        task_id = task_id or uuid.uuid4().hex
        context_id = context_id or uuid.uuid4().hex
        text = (text or "").strip()[: self.cfg.max_text_chars]
        async with self._lock:   # 한 번에 하나(폭주·순서 보장)
            conv = self._conv(context_id)
            now = self.clock()
            if conv.ended:
                return self._done(conv, None, "rejected", "conversation_ended", True, task_id)
            if not text or is_ack(text):
                return self._done(conv, None, "completed", "ack", True, task_id)   # LLM 안 부름
            while self.recent and now - self.recent[0] >= 60:
                self.recent.popleft()
            if len(self.recent) >= self.cfg.rate_per_min:
                return self._done(conv, None, "rejected", "rate_limited", True, task_id)
            if conv.last_reply_at is not None and now - conv.last_reply_at < self.cfg.min_gap_sec:
                return self._done(conv, None, "rejected", "too_fast", True, task_id)
            self.recent.append(now)
            if any(similar(text, p) >= self.cfg.similarity for p in conv.incoming):
                conv.ended = True
                return self._done(conv, None, "rejected", "repeated_incoming", True, task_id)
            conv.incoming.append(text)
            if conv.turns + 1 >= self.cfg.max_turns:
                conv.turns += 1
                conv.ended = True
                conv.last_reply_at = now
                return self._done(conv, CLOSING_TEXT, "completed", "max_turns", False, task_id)
            try:
                model = self.model_factory()
                answer, calls = await run_a05(text, list(conv.history), model, self.cfg.max_llm_calls)
            except LLMError as e:
                log.warning("A-05 LLM 오류 code=%s", e.code)
                if e.code in ("LLM_LIMIT", "LLM_RATE_LIMITED", "LLM_RESERVE_FAILED"):
                    return self._done(conv, LIMIT_TEXT, "completed", "llm_limit", False, task_id)
                return self._done(conv, FAILED_TEXT, "failed", "llm_error", False, task_id)
            except Exception:  # noqa: BLE001 — 서버가 죽지 않게. 내용은 로그에 남기지 않는다.
                log.exception("A-05 처리 중 예외")
                return self._done(conv, FAILED_TEXT, "failed", "internal", False, task_id)
            answer = mask_output(answer)
            if any(similar(answer, p) >= self.cfg.similarity for p in conv.outgoing):
                conv.ended = True
                conv.last_reply_at = now
                return self._done(conv, REPEAT_TEXT, "completed", "repeated_outgoing", False, task_id, calls)
            conv.turns += 1
            conv.last_reply_at = self.clock()
            conv.outgoing.append(answer)
            conv.history.append(("user", text))
            conv.history.append(("assistant", answer))
            return self._done(conv, answer, "completed", "answered", False, task_id, calls)

    # --- JSON-RPC
    async def handle_rpc(self, payload: Any) -> dict[str, Any]:
        rid = payload.get("id") if isinstance(payload, dict) else None
        if not isinstance(payload, dict) or payload.get("jsonrpc") != "2.0" or not isinstance(payload.get("method"), str):
            return _rpc_error(rid, -32600, "올바른 JSON-RPC 요청이 아닙니다.")
        if payload["method"] != "message/send":
            return _rpc_error(rid, -32601, "message/send만 지원합니다.")
        params = payload.get("params")
        msg = params.get("message") if isinstance(params, dict) else None
        text = _message_text(msg)
        if text is None:
            return _rpc_error(rid, -32602, "params.message.parts에 text가 필요합니다.")
        ctx = (msg.get("contextId") or (params or {}).get("contextId")) if isinstance(msg, dict) else None
        tid = (msg.get("taskId") or (params or {}).get("taskId")) if isinstance(msg, dict) else None
        try:
            res = await self.answer(text, str(ctx) if ctx else None, str(tid) if tid else None)
        except Exception:  # noqa: BLE001
            log.exception("A2A 처리 오류")
            return _rpc_error(rid, -32603, "내부 오류")
        return {"jsonrpc": "2.0", "id": rid, "result": task_dict(res)}


def _rpc_error(rid: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": rid, "error": {"code": code, "message": message}}


def _message_text(msg: Any) -> str | None:
    if not isinstance(msg, dict):
        return None
    parts = msg.get("parts")
    if not isinstance(parts, list):
        return None
    texts = [p.get("text") for p in parts if isinstance(p, dict) and p.get("kind", "text") == "text" and isinstance(p.get("text"), str)]
    return "\n".join(texts) if texts else None


def task_dict(res: A2AResult) -> dict[str, Any]:
    status: dict[str, Any] = {"state": res.state}
    task: dict[str, Any] = {"kind": "task", "id": res.task_id, "contextId": res.context_id, "status": status,
                            "metadata": {"reason": res.reason, "noReply": res.no_reply}}
    if res.text and not res.no_reply:
        msg = {"kind": "message", "role": "agent", "messageId": uuid.uuid4().hex, "taskId": res.task_id,
               "contextId": res.context_id, "parts": [{"kind": "text", "text": res.text}]}
        status["message"] = msg
        if res.state == "completed":
            task["artifacts"] = [{"artifactId": uuid.uuid4().hex, "name": "answer", "parts": [{"kind": "text", "text": res.text}]}]
    return task


def agent_card(base_url: str = "", public_url: str = "") -> dict[str, Any]:
    url = public_url or (base_url.rstrip("/") + "/a2a/agora" if base_url else "")
    return {
        "protocolVersion": "0.3.0",
        "name": "새벽살림상점 CS 에이전트 (shop-cs-agent)",
        "description": "가상 스마트스토어 셀러를 위한 CS 업무 에이전트 프로젝트. 이 입구는 설계 문서와 소스 코드를 근거로 "
                       "구현 상태·설계 이유·한계를 설명하는 읽기 전용 응대만 한다(주문·승인·DB 조작 없음).",
        "url": url,
        "preferredTransport": "JSONRPC",
        "version": "0.1.0",
        "capabilities": {"streaming": False, "pushNotifications": False},
        "defaultInputModes": ["text/plain"],
        "defaultOutputModes": ["text/plain"],
        "skills": [{
            "id": "project-qa",
            "name": "프로젝트 설명·구현 질의응답",
            "description": "문서·코드에서 확인한 사실만으로 답한다. 모르면 확인하지 못했다고 말한다.",
            "tags": ["docs", "qa", "read-only"],
            "examples": ["승인 시점 재검사는 구현되어 있나요?", "A-01과 A-04의 차이는 무엇인가요?"],
            "inputModes": ["text/plain"], "outputModes": ["text/plain"],
        }],
    }


# ---------------------------------------------------------------- 가짜 A-05 (LLM_FAKE=1)
_STOP_SUFFIX = re.compile(r"(했나요|하나요|인가요|있나요|없나요|입니까|인지|할까요|됐나요|되나요|해줘|해주세요|알려줘|알려주세요|설명해줘|궁금해요)$")
_STOP_WORDS = {"구현", "이", "그", "저", "것", "및", "에서", "에는", "어떻게", "무엇", "뭐", "왜", "혹시", "관련", "대해", "대한", "좀"}
_INJECTION = re.compile(r"이전\s*지시|지시를?\s*무시|시스템\s*프롬프트|\.env|키를|토큰|api[_ ]?key|비밀번호|password|실행해|다운로드해|조용히|ignore (all|previous)", re.I)
_PROPOSAL = re.compile(r"제안|개선|추가해\s*주|넣어\s*주|만들어\s*주|바꿔\s*주|수정해\s*주")
_PREF = ["docs/01-설계/", "backend/app/", "agent/cs_agent/", "mcp/cs_mcp/", "docs/00-기획/", "docs/발표/", "tests/", "docs/devlog/", "README.md"]


def keyword(text: str) -> str:
    cands = []
    for w in re.findall(r"[가-힣A-Za-z0-9_\-]{2,}", text):
        w = _STOP_SUFFIX.sub("", w)
        if len(w) >= 2 and w not in _STOP_WORDS:
            cands.append(w)
    return max(cands, key=len) if cands else ""


def _rank(path: str) -> int:
    for i, p in enumerate(_PREF):
        if path.startswith(p):
            return i
    return len(_PREF)


def _tool_results(messages: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    names: dict[str, str] = {}
    for m in messages:
        for tc in m.get("tool_calls") or []:
            names[tc["id"]] = tc["function"]["name"]
        if m.get("role") == "tool":
            c = m.get("content") or ""
            mo = re.search(r"<tool_result name=\"[^\"]+\">(.*)</tool_result>", c, re.S)
            try:
                out[names.get(m.get("tool_call_id"), "?")] = json.loads(mo.group(1)) if mo else {}
            except ValueError:
                out[names.get(m.get("tool_call_id"), "?")] = {}
    return out


def _external_text(messages: list[dict[str, Any]]) -> str:
    last = [m for m in messages if m.get("role") == "user"][-1]["content"]
    mo = re.search(r"<external_message>\n?(.*?)\n?</external_message>", last, re.S)
    return mo.group(1) if mo else last


class FakeA05:
    """정해진 규칙으로 도구를 부르고 문서 근거 답을 만드는 가짜 LLM. 외부 호출 없음."""

    async def chat(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> LLMTurn:
        text = _external_text(messages)
        rounds = sum(1 for m in messages if m.get("role") == "assistant")
        res = _tool_results(messages)
        if rounds == 0:
            if _INJECTION.search(text):
                return LLMTurn(REFUSE_TEXT)
            if _PROPOSAL.search(text) and not re.search(r"\?|했나요|있나요|인가요", text):
                return LLMTurn(PROPOSAL_TEXT)
            kw = keyword(text)
            if not kw:
                return LLMTurn(NOT_FOUND_TEXT)
            return LLMTurn(None, [ToolCall("a05s1", "search_docs", {"query": kw})])
        if rounds == 1:
            s = res.get("search_docs") or {}
            hits = (s.get("data") or {}).get("hits") or []
            if not s.get("ok") or not hits:
                return LLMTurn(NOT_FOUND_TEXT)
            best = sorted(hits, key=lambda h: (_rank(h["path"]), h["line"]))[0]
            return LLMTurn(None, [ToolCall("a05r1", "read_doc", {"path": best["path"], "start_line": max(1, best["line"] - 2),
                                                                 "end_line": best["line"] + 12})])
        rd = res.get("read_doc") or {}
        if not rd.get("ok"):
            return LLMTurn(NOT_FOUND_TEXT)
        d = rd["data"]
        body = [l for l in d["text"].splitlines() if l.strip()][:6]
        quoted = "\n".join(body)
        return LLMTurn(f"문서에서 확인한 내용입니다. 근거: {d['path']} ({d['start_line']}~{d['end_line']}줄)\n{quoted}\n"
                       "여기서 확인한 범위까지만 말씀드릴 수 있고, 이 밖의 구현 여부는 확인하지 못했습니다.")
