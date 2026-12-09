"""순차 실행 큐 1개 (아키텍처 10장: 분당 20회 제한 대비, 워커 1개).

실제 LLM 호출 간 최소 간격은 llm.py가 지킨다(가짜 모드에는 간격이 필요 없다).
"""
from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import Awaitable, Callable

log = logging.getLogger("cs_agent.worker")


@dataclass
class RunJob:
    run_id: int
    inquiry_id: int
    trigger: str = "auto"


Handler = Callable[[RunJob], Awaitable[object]]


class RunQueue:
    def __init__(self, handler: Handler):
        self._handler = handler
        self._queue: asyncio.Queue[RunJob] = asyncio.Queue()
        self._pending: set[int] = set()  # 큐에 있거나 실행 중인 run_id
        self.current_run_id: int | None = None
        self._task: asyncio.Task | None = None
        self.finished: list[object] = []  # 최근 결과(확인용, 최대 50개)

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

    def submit(self, job: RunJob) -> tuple[bool, int]:
        """(accepted, queue_position). 같은 run_id가 이미 있으면 accepted=False."""
        if job.run_id in self._pending:
            return False, 0
        self._pending.add(job.run_id)
        self._queue.put_nowait(job)
        position = self._queue.qsize() + (1 if self.current_run_id is not None else 0)
        return True, position

    @property
    def queue_length(self) -> int:
        return self._queue.qsize()

    async def join(self) -> None:
        await self._queue.join()

    async def _loop(self) -> None:
        while True:
            job = await self._queue.get()
            self.current_run_id = job.run_id
            try:
                result = await self._handler(job)
                self.finished.append(result)
                del self.finished[:-50]
            except Exception:
                log.exception("run %s 처리 중 예외", job.run_id)
            finally:
                self.current_run_id = None
                self._pending.discard(job.run_id)
                self._queue.task_done()
