from __future__ import annotations

import logging
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

import e2b
from pydantic_ai.workspaces import WorkspaceRef
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import settings
from app.constants import WORKSPACE_PROVIDER_E2B
from app.exceptions import SandboxInfraError
from app.infra.oss import OssClient
from app.infra.pg_lock import PgAdvisoryLocker
from app.infra.sandbox import SandboxClient
from app.infra.sandbox_cmds import (
    SANDBOX_PREPARE_TIMEOUT_SECONDS,
    SANDBOX_PREPARE_WORKSPACE_SCRIPT,
    SANDBOX_RESTORE_TIMEOUT_SECONDS,
    SANDBOX_SNAPSHOT_UPLOAD_TIMEOUT_SECONDS,
    SANDBOX_START_DEV_SCRIPT,
    SANDBOX_START_DEV_TIMEOUT_SECONDS,
    build_backup_put_cmd,
    build_restore_cmd,
)
from app.models.game import Game
from app.utils.time import utc_now

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class SandboxSessionInfo:
    game_id: uuid.UUID
    sandbox_id: str
    preview_url: str
    expires_at: datetime

    @property
    def workspace_ref(self) -> WorkspaceRef:
        return WorkspaceRef(provider=WORKSPACE_PROVIDER_E2B, id=self.sandbox_id)


@dataclass(frozen=True)
class SandboxRenewal:
    sandbox_id: str | None
    expires_at: datetime | None

    @property
    def active(self) -> bool:
        return self.sandbox_id is not None


class SandboxManager:
    """管理游戏沙盒 5 分钟存活、双路续签、到期先备份 OSS 再销毁、下次从 OSS 恢复。"""

    def __init__(
        self,
        sandbox_client: SandboxClient,
        oss_client: OssClient,
        session_factory: async_sessionmaker[AsyncSession],
        pg_locker: PgAdvisoryLocker,
    ) -> None:
        self.sandbox_client = sandbox_client
        self.oss = oss_client
        self._sessions = session_factory
        self._locker = pg_locker
        self._last_platform_renew: dict[str, float] = {}

    # ---------- 沙盒唤醒 / 恢复 / 启动预览服务 ----------

    async def acquire_sandbox(
        self, game_id: uuid.UUID
    ) -> tuple[e2b.AsyncSandbox, SandboxSessionInfo]:
        async with self._locker.game_lock(game_id):
            async with self._sessions() as db:
                row = (
                    await db.execute(
                        select(Game.sandbox_id, Game.snapshot_key).where(Game.id == game_id)
                    )
                ).one_or_none()
            if row is None:
                raise SandboxInfraError("游戏不存在")

            existing_sandbox_id, snapshot_key = row.sandbox_id, row.snapshot_key
            sandbox: e2b.AsyncSandbox | None = None
            if existing_sandbox_id:
                try:
                    sandbox = await self.sandbox_client.connect(existing_sandbox_id)
                except Exception:
                    logger.info("旧沙盒 %s 已失效，准备新建并从 OSS 恢复", existing_sandbox_id)
                    sandbox = None

            if sandbox is None:
                sandbox = await self._boot_and_restore(game_id, snapshot_key)

            await self.sandbox_client.run_cmd(
                sandbox, SANDBOX_START_DEV_SCRIPT, timeout=SANDBOX_START_DEV_TIMEOUT_SECONDS
            )

            expires_at = utc_now() + timedelta(seconds=settings.sandbox_ttl_seconds)
            async with self._sessions() as db:
                await db.execute(
                    update(Game)
                    .where(Game.id == game_id)
                    .values(sandbox_id=sandbox.sandbox_id, sandbox_expires_at=expires_at)
                )
                await db.commit()

            self._last_platform_renew[sandbox.sandbox_id] = time.monotonic()
            info = SandboxSessionInfo(
                game_id=game_id,
                sandbox_id=sandbox.sandbox_id,
                preview_url=self.sandbox_client.preview_url(sandbox),
                expires_at=expires_at,
            )
            return sandbox, info

    async def ensure(self, game_id: uuid.UUID) -> SandboxSessionInfo:
        _, info = await self.acquire_sandbox(game_id)
        return info

    async def _boot_and_restore(
        self, game_id: uuid.UUID, snapshot_key: str | None
    ) -> e2b.AsyncSandbox:
        sandbox = await self.sandbox_client.create(game_id)
        try:
            work_dir = self.sandbox_client.workspace_dir
            if snapshot_key and await self.oss.exists(snapshot_key):
                get_url = await self.oss.presign_get(snapshot_key)
                await self.sandbox_client.run_cmd(
                    sandbox,
                    build_restore_cmd(get_url, work_dir),
                    timeout=SANDBOX_RESTORE_TIMEOUT_SECONDS,
                )
                logger.info("已从北京 OSS 快照恢复工作区 game=%s key=%s", game_id, snapshot_key)
            else:
                await self.sandbox_client.run_cmd(
                    sandbox,
                    SANDBOX_PREPARE_WORKSPACE_SCRIPT,
                    timeout=SANDBOX_PREPARE_TIMEOUT_SECONDS,
                )
                logger.info("已使用默认游戏模板初始化工作区 game=%s", game_id)
            return sandbox
        except Exception:
            await self.sandbox_client.kill(sandbox.sandbox_id)
            raise

    # ---------- 存活续签（前端心跳 + Agent 工具执行钩子共用） ----------

    async def renew(
        self, game_id: uuid.UUID, *, throttle_seconds: float = 0.0
    ) -> SandboxRenewal:
        async with self._sessions() as db:
            sandbox_id = await db.scalar(select(Game.sandbox_id).where(Game.id == game_id))
        if not sandbox_id:
            return SandboxRenewal(None, None)

        now_mono = time.monotonic()
        last_renew = self._last_platform_renew.get(sandbox_id, 0.0)
        if throttle_seconds <= 0 or (now_mono - last_renew) >= throttle_seconds:
            try:
                await self.sandbox_client.connect(sandbox_id)
                self._last_platform_renew[sandbox_id] = now_mono
            except Exception:
                logger.warning("续签时发现沙盒 %s 已不可达", sandbox_id)
                await self._clear_sandbox_state(game_id, sandbox_id=sandbox_id)
                return SandboxRenewal(None, None)

        expires_at = utc_now() + timedelta(seconds=settings.sandbox_ttl_seconds)
        async with self._sessions() as db:
            res = await db.execute(
                update(Game)
                .where(Game.id == game_id, Game.sandbox_id == sandbox_id)
                .values(sandbox_expires_at=expires_at)
            )
            await db.commit()
        if res.rowcount == 0:
            return SandboxRenewal(None, None)
        return SandboxRenewal(sandbox_id, expires_at)

    # ---------- 备份工作区到 OSS & 到期回收 ----------

    async def _upload_workspace_tar(
        self, game_id: uuid.UUID, sandbox: e2b.AsyncSandbox
    ) -> str:
        key = self.oss.workspace_snapshot_key(game_id)
        put_url = await self.oss.presign_put(key)
        await self.sandbox_client.run_cmd(
            sandbox,
            build_backup_put_cmd(put_url, self.sandbox_client.workspace_dir),
            timeout=SANDBOX_SNAPSHOT_UPLOAD_TIMEOUT_SECONDS,
        )
        if not await self.oss.exists(key):
            raise SandboxInfraError("上传工作区快照到 OSS 后校验不存在")
        return key

    async def _try_backup_before_kill(self, game_id: uuid.UUID, sandbox_id: str) -> str | None:
        try:
            sandbox = await self.sandbox_client.connect(sandbox_id)
            key = await self._upload_workspace_tar(game_id, sandbox)
            logger.info("沙盒到期前已备份工作区至 OSS game=%s key=%s", game_id, key)
            return key
        except Exception as err:
            logger.warning("沙盒 %s 到期备份失败（可能已被底层回收）: %s", sandbox_id, err)
            return None

    async def _clear_sandbox_state(
        self,
        game_id: uuid.UUID,
        *,
        sandbox_id: str | None = None,
        snapshot_key: str | None = None,
    ) -> None:
        if sandbox_id:
            self._last_platform_renew.pop(sandbox_id, None)
        values: dict[str, Any] = {"sandbox_id": None, "sandbox_expires_at": None}
        if snapshot_key is not None:
            values["snapshot_key"] = snapshot_key
        async with self._sessions() as db:
            await db.execute(update(Game).where(Game.id == game_id).values(**values))
            await db.commit()

    async def backup_workspace(self, game_id: uuid.UUID) -> None:
        """将当前运行中的沙盒工作区打包备份到北京 OSS（对话完成与到期销毁前均调用）。"""
        async with self._locker.game_lock(game_id):
            async with self._sessions() as db:
                sandbox_id = await db.scalar(select(Game.sandbox_id).where(Game.id == game_id))
            if not sandbox_id:
                return
            sandbox = await self.sandbox_client.connect(sandbox_id)
            key = await self._upload_workspace_tar(game_id, sandbox)
            async with self._sessions() as db:
                await db.execute(update(Game).where(Game.id == game_id).values(snapshot_key=key))
                await db.commit()

    async def expire_and_kill(self, game_id: uuid.UUID) -> bool:
        """5 分钟存活期满：先备份工作区到北京 OSS，再直接 kill 沙盒。"""
        async with self._locker.try_game_lock(game_id) as acquired:
            if not acquired:
                return False

            now = utc_now()
            async with self._sessions() as db:
                game = await db.get(Game, game_id)
            if game is None or not game.sandbox_id:
                return False

            agent_running = game.agent_run_expires_at is not None and game.agent_run_expires_at > now
            if agent_running:
                await self.renew(game_id)
                return False

            not_expired = bool(game.sandbox_expires_at and game.sandbox_expires_at > now)
            if not_expired:
                return False

            sandbox_id = game.sandbox_id
            snapshot_key = await self._try_backup_before_kill(game_id, sandbox_id)
            await self.sandbox_client.kill(sandbox_id)
            await self._clear_sandbox_state(game_id, sandbox_id=sandbox_id, snapshot_key=snapshot_key)
            logger.info("已销毁到期沙盒 game=%s sandbox=%s", game_id, sandbox_id)
            return True

    async def sweep_expired_once(self) -> int:
        async with self._sessions() as db:
            expired_ids = list(
                (
                    await db.scalars(
                        select(Game.id).where(
                            Game.sandbox_id.is_not(None),
                            Game.sandbox_expires_at <= utc_now(),
                        )
                    )
                ).all()
            )
        killed = 0
        for gid in expired_ids:
            try:
                if await self.expire_and_kill(gid):
                    killed += 1
            except Exception:
                logger.exception("回收过期沙盒异常 game=%s", gid)
        return killed

    async def cleanup_game(self, game_id: uuid.UUID) -> None:
        async with self._locker.game_lock(game_id):
            async with self._sessions() as db:
                sandbox_id = await db.scalar(select(Game.sandbox_id).where(Game.id == game_id))
            if sandbox_id:
                await self.sandbox_client.kill(sandbox_id)
            await self.oss.delete_prefix(self.oss.game_prefix(game_id))
            await self._clear_sandbox_state(game_id, sandbox_id=sandbox_id)
