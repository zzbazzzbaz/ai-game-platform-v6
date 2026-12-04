from __future__ import annotations

import asyncio
import logging
from contextlib import suppress
from datetime import UTC, datetime

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger

from app.config import settings
from app.constants import SANDBOX_SWEEP_JOB_ID
from app.infra.pg_lock import PgAdvisoryLocker
from app.services.sandbox_manager import SandboxManager

logger = logging.getLogger(__name__)


class SandboxScheduler:
    """基于 APScheduler 与 PG 全局咨询锁的沙盒到期巡检调度器。"""

    def __init__(
        self,
        sandbox_manager: SandboxManager,
        pg_locker: PgAdvisoryLocker,
        *,
        interval_seconds: float | None = None,
    ) -> None:
        self._sandbox_manager = sandbox_manager
        self._locker = pg_locker
        self._interval_seconds = (
            float(settings.sandbox_sweep_interval_seconds)
            if interval_seconds is None
            else float(interval_seconds)
        )
        self._current_task: asyncio.Task[object] | None = None
        self._scheduler = AsyncIOScheduler(
            timezone=UTC,
            job_defaults={
                "coalesce": True,
                "max_instances": 1,
                "misfire_grace_time": max(1, int(self._interval_seconds)),
            },
        )

    @property
    def scheduler(self) -> AsyncIOScheduler:
        return self._scheduler

    def start(self) -> None:
        if self._scheduler.running:
            return
        self._scheduler.add_job(
            self.run_sweep_job,
            trigger=IntervalTrigger(seconds=self._interval_seconds, timezone=UTC),
            id=SANDBOX_SWEEP_JOB_ID,
            name="沙盒到期巡检",
            next_run_time=datetime.now(UTC),
            replace_existing=True,
        )
        self._scheduler.start()

    async def run_sweep_job(self) -> int:
        self._current_task = asyncio.current_task()
        try:
            async with self._locker.try_sweep_lock() as acquired:
                if not acquired:
                    logger.debug("其他 worker 正持有沙盒全局巡检锁，本周期跳过")
                    return 0
                try:
                    return await self._sandbox_manager.sweep_expired_once()
                except asyncio.CancelledError:
                    raise
                except Exception:
                    logger.exception("沙盒到期巡检任务执行异常")
                    return 0
        finally:
            self._current_task = None

    async def shutdown(self) -> None:
        if self._scheduler.running:
            self._scheduler.shutdown(wait=False)
        task = self._current_task
        if task is not None and not task.done():
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
