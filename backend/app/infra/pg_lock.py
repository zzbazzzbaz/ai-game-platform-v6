from __future__ import annotations

import hashlib
import logging
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

logger = logging.getLogger(__name__)

SANDBOX_SWEEP_ADVISORY_LOCK_KEY = 6000462849283786053
SANDBOX_GAME_LOCK_DIGEST_KEY = b"aigame-v6-sbx-game"
GAME_DB_LOCK_DIGEST_KEY = b"aigame-v6-game-db"
GAME_DEPLOY_LOCK_DIGEST_KEY = b"aigame-v6-game-deploy"


def _scoped_advisory_lock_key(
    game_id: uuid.UUID, digest_key: bytes, *, collision_xor: int
) -> int:
    digest = hashlib.blake2b(game_id.bytes, key=digest_key, digest_size=8).digest()
    key = int.from_bytes(digest, "big", signed=True)
    if key == SANDBOX_SWEEP_ADVISORY_LOCK_KEY:
        key ^= collision_xor
    return key


def game_advisory_lock_key(game_id: uuid.UUID) -> int:
    """将游戏 UUID 映射为与全局巡检锁互斥的 PostgreSQL 64 位有符号咨询锁 key。"""
    return _scoped_advisory_lock_key(
        game_id, SANDBOX_GAME_LOCK_DIGEST_KEY, collision_xor=1
    )


def game_db_advisory_lock_key(game_id: uuid.UUID) -> int:
    """将游戏 UUID 映射为数据库开通专用的 PostgreSQL 64 位有符号咨询锁 key。"""
    return _scoped_advisory_lock_key(
        game_id, GAME_DB_LOCK_DIGEST_KEY, collision_xor=2
    )


def game_deploy_advisory_lock_key(game_id: uuid.UUID) -> int:
    """将游戏 UUID 映射为部署触发专用的 PostgreSQL 64 位有符号咨询锁 key。"""
    return _scoped_advisory_lock_key(
        game_id, GAME_DEPLOY_LOCK_DIGEST_KEY, collision_xor=3
    )


class PgAdvisoryLocker:
    """基于 PostgreSQL 会话级咨询锁与 AUTOCOMMIT 独占连接的分布式锁管理器。"""

    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def _acquire_autocommit_conn(self) -> AsyncConnection:
        conn = await self._engine.connect()
        try:
            return await conn.execution_options(isolation_level="AUTOCOMMIT")
        except BaseException:
            await self._safe_invalidate_and_close(conn)
            raise

    @staticmethod
    async def _safe_invalidate_and_close(conn: AsyncConnection) -> None:
        try:
            await conn.invalidate()
        except BaseException:
            with suppress(BaseException):
                if conn.sync_connection is not None:
                    conn.sync_connection.invalidate()
        with suppress(BaseException):
            await conn.close()

    @staticmethod
    async def _safe_close(conn: AsyncConnection) -> None:
        try:
            await conn.close()
        except BaseException:
            await PgAdvisoryLocker._safe_invalidate_and_close(conn)

    async def _release(self, conn: AsyncConnection, key: int) -> None:
        try:
            unlocked = bool(
                await conn.scalar(text("SELECT pg_advisory_unlock(:key)"), {"key": key})
            )
        except BaseException:
            await self._safe_invalidate_and_close(conn)
            return

        if unlocked:
            await self._safe_close(conn)
            return

        logger.warning("PG 咨询锁释放返回 False，强制废弃连接以释放会话锁 key=%s", key)
        await self._safe_invalidate_and_close(conn)

    @asynccontextmanager
    async def lock(self, key: int) -> AsyncIterator[None]:
        """阻塞等待并持有指定 key 的 PG 会话级咨询锁，退出时自动释放。"""
        conn = await self._acquire_autocommit_conn()
        try:
            await conn.execute(text("SELECT pg_advisory_lock(:key)"), {"key": key})
        except BaseException:
            await self._safe_invalidate_and_close(conn)
            raise
        try:
            yield
        finally:
            await self._release(conn, key)

    @asynccontextmanager
    async def try_lock(self, key: int) -> AsyncIterator[bool]:
        """非阻塞尝试获取指定 key 的 PG 会话级咨询锁；仅获取成功时保持连接并最终释放。"""
        conn = await self._acquire_autocommit_conn()
        try:
            acquired = bool(
                await conn.scalar(text("SELECT pg_try_advisory_lock(:key)"), {"key": key})
            )
        except BaseException:
            await self._safe_invalidate_and_close(conn)
            raise

        if not acquired:
            await self._safe_close(conn)
            yield False
            return

        try:
            yield True
        finally:
            await self._release(conn, key)

    @asynccontextmanager
    async def game_lock(self, game_id: uuid.UUID) -> AsyncIterator[None]:
        async with self.lock(game_advisory_lock_key(game_id)):
            yield

    @asynccontextmanager
    async def try_game_lock(self, game_id: uuid.UUID) -> AsyncIterator[bool]:
        async with self.try_lock(game_advisory_lock_key(game_id)) as acquired:
            yield acquired

    @asynccontextmanager
    async def try_sweep_lock(self) -> AsyncIterator[bool]:
        async with self.try_lock(SANDBOX_SWEEP_ADVISORY_LOCK_KEY) as acquired:
            yield acquired

    @asynccontextmanager
    async def game_db_lock(self, game_id: uuid.UUID) -> AsyncIterator[None]:
        async with self.lock(game_db_advisory_lock_key(game_id)):
            yield

    @asynccontextmanager
    async def game_deploy_lock(self, game_id: uuid.UUID) -> AsyncIterator[None]:
        async with self.lock(game_deploy_advisory_lock_key(game_id)):
            yield
