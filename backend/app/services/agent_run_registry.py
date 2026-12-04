from __future__ import annotations

import asyncio
import logging
import uuid
from contextlib import suppress
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from pydantic_ai import CancellationToken
from sqlalchemy import or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.constants import (
    AGENT_RUN_HEARTBEAT_INTERVAL_SECONDS,
    AGENT_RUN_LEASE_TTL_SECONDS,
)
from app.models.game import Game
from app.utils.time import utc_now

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class AgentRunHandle:
    game_id: uuid.UUID
    run_id: uuid.UUID
    cancel_token: CancellationToken


@dataclass
class _LocalRunEntry:
    run_id: uuid.UUID
    cancel_token: CancellationToken
    heartbeat_task: asyncio.Task[None]


class AgentRunRegistry:
    """管理每个游戏并发运行的 Agent 租约、心跳续期与跨进程取消状态。"""

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        *,
        lease_ttl_seconds: float = AGENT_RUN_LEASE_TTL_SECONDS,
        heartbeat_interval_seconds: float = AGENT_RUN_HEARTBEAT_INTERVAL_SECONDS,
    ) -> None:
        self._sessions = session_factory
        self._lease_ttl_seconds = lease_ttl_seconds
        self._heartbeat_interval_seconds = heartbeat_interval_seconds
        self._local_runs: dict[uuid.UUID, _LocalRunEntry] = {}

    @staticmethod
    def _active_run_clauses(game_id: uuid.UUID, now: datetime) -> tuple[Any, ...]:
        return (
            Game.id == game_id,
            Game.agent_run_expires_at.is_not(None),
            Game.agent_run_expires_at > now,
        )

    @staticmethod
    async def _stop_entry(entry: _LocalRunEntry, *, cancel_token: bool = False) -> None:
        if cancel_token:
            entry.cancel_token.cancel()
        entry.heartbeat_task.cancel()
        with suppress(asyncio.CancelledError):
            await entry.heartbeat_task

    async def is_run_active(self, game_id: uuid.UUID) -> bool:
        async with self._sessions() as db:
            active_id = await db.scalar(
                select(Game.id).where(*self._active_run_clauses(game_id, utc_now()))
            )
        return active_id is not None

    async def try_begin_run(self, game_id: uuid.UUID) -> AgentRunHandle | None:
        run_id = uuid.uuid4()
        now = utc_now()
        expires_at = now + timedelta(seconds=self._lease_ttl_seconds)
        async with self._sessions() as db:
            claimed_id = await db.scalar(
                update(Game)
                .where(
                    Game.id == game_id,
                    or_(
                        Game.agent_run_expires_at.is_(None),
                        Game.agent_run_expires_at <= now,
                    ),
                )
                .values(
                    agent_run_id=run_id,
                    agent_run_expires_at=expires_at,
                    agent_cancel_requested=False,
                )
                .returning(Game.id)
            )
            await db.commit()
        if claimed_id is None:
            return None

        stale_entry = self._local_runs.pop(game_id, None)
        if stale_entry is not None:
            await self._stop_entry(stale_entry, cancel_token=True)

        token = CancellationToken()
        heartbeat_task = asyncio.create_task(
            self._heartbeat_run_lease(game_id, run_id, token)
        )
        self._local_runs[game_id] = _LocalRunEntry(
            run_id=run_id,
            cancel_token=token,
            heartbeat_task=heartbeat_task,
        )
        return AgentRunHandle(game_id=game_id, run_id=run_id, cancel_token=token)

    async def _heartbeat_run_lease(
        self,
        game_id: uuid.UUID,
        run_id: uuid.UUID,
        cancel_token: CancellationToken,
    ) -> None:
        while True:
            await asyncio.sleep(self._heartbeat_interval_seconds)
            try:
                expires_at = utc_now() + timedelta(seconds=self._lease_ttl_seconds)
                async with self._sessions() as db:
                    cancel_requested = await db.scalar(
                        update(Game)
                        .where(Game.id == game_id, Game.agent_run_id == run_id)
                        .values(agent_run_expires_at=expires_at)
                        .returning(Game.agent_cancel_requested)
                    )
                    await db.commit()
                if cancel_requested is None:
                    return
                if cancel_requested:
                    cancel_token.cancel()
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.warning(
                    "刷新 Agent 运行租约异常 game=%s run=%s", game_id, run_id, exc_info=True
                )

    async def end_run(self, game_id: uuid.UUID, run_id: uuid.UUID) -> None:
        entry = self._local_runs.get(game_id)
        if entry is not None and entry.run_id == run_id:
            self._local_runs.pop(game_id, None)
            await self._stop_entry(entry)

        async with self._sessions() as db:
            await db.execute(
                update(Game)
                .where(Game.id == game_id, Game.agent_run_id == run_id)
                .values(
                    agent_run_id=None,
                    agent_run_expires_at=None,
                    agent_cancel_requested=False,
                )
            )
            await db.commit()

    async def cancel_run(self, game_id: uuid.UUID) -> bool:
        async with self._sessions() as db:
            active_run_id = await db.scalar(
                update(Game)
                .where(*self._active_run_clauses(game_id, utc_now()))
                .values(agent_cancel_requested=True)
                .returning(Game.agent_run_id)
            )
            await db.commit()
        if active_run_id is None:
            return False

        entry = self._local_runs.get(game_id)
        if entry is not None and entry.run_id == active_run_id:
            entry.cancel_token.cancel()
        return True

    async def shutdown(self) -> None:
        while self._local_runs:
            _, entry = self._local_runs.popitem()
            await self._stop_entry(entry, cancel_token=True)
