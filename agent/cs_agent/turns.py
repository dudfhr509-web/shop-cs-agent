"""LLM 응답 한 번(= 1라운드)을 가짜/실제 LLM이 같은 모양으로 돌려주기 위한 타입."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]

    def to_openai(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "type": "function",
            "function": {"name": self.name, "arguments": json.dumps(self.arguments, ensure_ascii=False)},
        }


@dataclass
class LLMTurn:
    content: str | None
    tool_calls: list[ToolCall] = field(default_factory=list)
    model: str = "fake"
    # A-04 최종 답변의 빠른 실행 버튼 [{type, args}] (api-spec 4-2). A-01은 쓰지 않는다.
    actions: list[dict[str, Any]] = field(default_factory=list)

    def to_message(self) -> dict[str, Any]:
        msg: dict[str, Any] = {"role": "assistant", "content": self.content}
        if self.tool_calls:
            msg["tool_calls"] = [tc.to_openai() for tc in self.tool_calls]
        return msg


class LLMError(RuntimeError):
    """LLM 호출 실패. code는 agent_runs.error_code로 보고된다."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


class ChatModel(Protocol):
    async def chat(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> LLMTurn: ...
