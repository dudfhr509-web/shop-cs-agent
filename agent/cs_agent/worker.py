"""순차 실행 큐 1개 (아키텍처 10장: 분당 20회 제한 대비, 워커 1개).

A-01 run(`RunJob`)과 A-04 턴(`TurnJob`)이 같은 워커를 쓴다. 둘 다 기다리면 **A-01을 먼저** 꺼낸다
(에이전트-구성 7-8). 실제 LLM 호출 간 최소 간격은 llm.py가 지킨다(가짜 모드에는 간격이 필요 없다).
"""
from __future__ import annotations

import asyncio
import logging
from collections import deque
from dataclasses import dataclass
from typing import Awaitable, Callable, Union

log = logging.getLogger("cs_agent.worker")


@dataclass
class RunJob:
    run_id: int
    inquiry_id: int
    trigger: str = "auto"

    @property
    def key(self) -> tuple[str, int]:
        return ("run", self.run_id)


@dataclass
class TurnJob:
    turn_id: int

    @property
    def key(self) -> tuple[str, int]:
        return ("turn", self.turn_id)


Job = Union[RunJob, TurnJob]
Handler = Callable[[Job], Awaitable[object]]


class RunQueue:
    def __init__(self, handler: Handler):
        self._handler = handler
        self._runs: deque[RunJob] = deque()
        self._turns: deque[TurnJob] = deque()
        self._wake = asyncio.Event()
        self._pending: set[tuple[str, int]] = set()  # 큐에 있거나 실행 중인 (종류, id)
        self.current: Job | None = None
        self._task: asyncio.Task | None = None
        self.finished: list[object] = []  # 최근 결과(확인용, 최대 50개)
        self._idle = asyncio.Event()
        self._idle.set()

    def start(self) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self._loop(), name="cs_agent-worker")

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    def submit(self, job: Job) -> tuple[bool, int]:
        """(accepted, queue_position). 같은 id가 이미 큐/실행 중이면 accepted=False.

        queue_position은 이 작업이 몇 번째로 실행될지(실행 중인 작업 포함, 1부터).
        A-01 run은 기다리는 턴보다 앞에 선다.
        """
        if job.key in self._pending:
            return False, 0
        self._pending.add(job.key)
        running = 1 if self.current is not None else 0
        if isinstance(job, RunJob):
            self._runs.append(job)
            position = running + len(self._runs)
        else:
            self._turns.append(job)
            position = running + len(self._runs) + len(self._turns)
        self._idle.clear()
        self._wake.set()
        return True, position

    @property
    def queue_length(self) -> int:
        return len(self._runs) + len(self._turns)

    @property
    def current_run_id(self) -> int | None:
        return self.current.run_id if isinstance(self.current, RunJob) else None

    @property
    def current_turn_id(self) -> int | None:
        return self.current.turn_id if isinstance(self.current, TurnJob) else None

    async def join(self) -> None:
        """큐가 비고 실행 중인 작업이 없을 때까지 기다린다(테스트용)."""
        await self._idle.wait()

    def _next(self) -> Job | None:
        if self._runs:
            return self._runs.popleft()
        if self._turns:
            return self._turns.popleft()
        return None

    async def _loop(self) -> None:
        while True:
            job = self._next()
            if job is None:
                self._idle.set()
                self._wake.clear()
                await self._wake.wait()
                continue
            self.current = job
            try:
                result = await self._handler(job)
                self.finished.append(result)
                del self.finished[:-50]
            except Exception:
                log.exception("%s %s 처리 중 예외", *job.key)
            finally:
                self.current = None
                self._pending.discard(job.key)
