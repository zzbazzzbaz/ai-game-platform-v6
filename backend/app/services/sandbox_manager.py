from __future__ import annotations

import asyncio
import base64
import logging
import shlex
import time
import uuid
from contextlib import suppress
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import e2b
from pydantic_ai import CancellationToken
from pydantic_ai.workspaces import WorkspaceRef
from sqlalchemy import or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import settings
from app.constants import (
    AGENT_RUN_HEARTBEAT_INTERVAL_SECONDS,
    AGENT_RUN_LEASE_TTL_SECONDS,
    ENV_KEY_DATABASE_URL,
    SANDBOX_ARCHIVE_EXCLUDES,
    SANDBOX_BUILD_CHECK_TIMEOUT_SECONDS,
    SANDBOX_BUILD_CMD,
    SANDBOX_CMD_DEFAULT_TIMEOUT_SECONDS,
    SANDBOX_CURL_RETRY_COUNT,
    SANDBOX_DEPLOY_BUILD_TIMEOUT_SECONDS,
    SANDBOX_DEPLOY_TAR_TMP,
    SANDBOX_EXPORT_TAR_TIMEOUT_SECONDS,
    SANDBOX_INJECT_ENV_TIMEOUT_SECONDS,
    SANDBOX_PREPARE_TIMEOUT_SECONDS,
    SANDBOX_PREPARE_WORKSPACE_SCRIPT,
    SANDBOX_RESTORE_TIMEOUT_SECONDS,
    SANDBOX_SNAPSHOT_TAR_TMP,
    SANDBOX_START_DEV_SCRIPT,
    SANDBOX_START_DEV_TIMEOUT_SECONDS,
    WORKSPACE_PROVIDER_E2B,
)
from app.exceptions import SandboxInfraError
from app.infra.oss import OssClient
from app.infra.pg_lock import PgAdvisoryLocker
from app.infra.sandbox import SandboxClient
from app.models.game import Game

logger = logging.getLogger(__name__)


def _now() -> datetime:
    return datetime.now(UTC)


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
class AgentRunHandle:
    game_id: uuid.UUID
    run_id: uuid.UUID
    cancel_token: CancellationToken


@dataclass
class _LocalRunEntry:
    run_id: uuid.UUID
    cancel_token: CancellationToken
    heartbeat_task: asyncio.Task[None]


class SandboxManager:
    """管理游戏沙盒 5 分钟存活、双路续签、到期先备份 OSS 再销毁、下次从 OSS 恢复。"""

    def __init__(
        self,
        sandbox_client: SandboxClient,
        oss_client: OssClient,
        session_factory: async_sessionmaker[AsyncSession],
        pg_locker: PgAdvisoryLocker,
        *,
        run_lease_ttl_seconds: float = AGENT_RUN_LEASE_TTL_SECONDS,
        run_heartbeat_interval_seconds: float = AGENT_RUN_HEARTBEAT_INTERVAL_SECONDS,
    ) -> None:
        self.sandbox_client = sandbox_client
        self.oss = oss_client
        self._sessions = session_factory
        self._locker = pg_locker
        self._run_lease_ttl_seconds = run_lease_ttl_seconds
        self._run_heartbeat_interval_seconds = run_heartbeat_interval_seconds
        self._local_runs: dict[uuid.UUID, _LocalRunEntry] = {}
        self._last_platform_renew: dict[str, float] = {}

    # ---------- Agent 运行并发、租约续期与跨进程取消管理 ----------

    async def is_run_active(self, game_id: uuid.UUID) -> bool:
        async with self._sessions() as db:
            active_id = await db.scalar(
                select(Game.id).where(
                    Game.id == game_id,
                    Game.agent_run_expires_at.is_not(None),
                    Game.agent_run_expires_at > _now(),
                )
            )
        return active_id is not None

    async def try_begin_run(self, game_id: uuid.UUID) -> AgentRunHandle | None:
        run_id = uuid.uuid4()
        now = _now()
        expires_at = now + timedelta(seconds=self._run_lease_ttl_seconds)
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
            stale_entry.cancel_token.cancel()
            stale_entry.heartbeat_task.cancel()
            with suppress(asyncio.CancelledError):
                await stale_entry.heartbeat_task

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
            await asyncio.sleep(self._run_heartbeat_interval_seconds)
            try:
                expires_at = _now() + timedelta(seconds=self._run_lease_ttl_seconds)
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

    async def end_run(self, game_id: uuid.UUID, run_id: uuid.UUID | None = None) -> None:
        entry = self._local_runs.get(game_id)
        effective_run_id = run_id
        if entry is not None and (run_id is None or entry.run_id == run_id):
            self._local_runs.pop(game_id, None)
            if effective_run_id is None:
                effective_run_id = entry.run_id
            entry.heartbeat_task.cancel()
            with suppress(asyncio.CancelledError):
                await entry.heartbeat_task

        stmt = update(Game).where(Game.id == game_id)
        if effective_run_id is not None:
            stmt = stmt.where(Game.agent_run_id == effective_run_id)
        stmt = stmt.values(
            agent_run_id=None,
            agent_run_expires_at=None,
            agent_cancel_requested=False,
        )
        async with self._sessions() as db:
            await db.execute(stmt)
            await db.commit()

    async def cancel_run(self, game_id: uuid.UUID) -> bool:
        async with self._sessions() as db:
            active_run_id = await db.scalar(
                update(Game)
                .where(
                    Game.id == game_id,
                    Game.agent_run_expires_at.is_not(None),
                    Game.agent_run_expires_at > _now(),
                )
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

    # ---------- 沙盒唤醒 / 恢复 / 启动预览服务 ----------

    async def ensure(self, game_id: uuid.UUID) -> SandboxSessionInfo:
        async with self._locker.game_lock(game_id):
            async with self._sessions() as db:
                game = await db.get(Game, game_id)
                if game is None:
                    raise SandboxInfraError("游戏不存在")

                sandbox: e2b.AsyncSandbox | None = None
                if game.sandbox_id:
                    try:
                        sandbox = await self.sandbox_client.connect(game.sandbox_id)
                    except Exception:
                        logger.info("旧沙盒 %s 已失效，准备新建并从 OSS 恢复", game.sandbox_id)
                        sandbox = None

                if sandbox is None:
                    sandbox = await self._boot_and_restore(game)

                # 确保开发预览服务运行中
                await self.sandbox_client.run_cmd(
                    sandbox, SANDBOX_START_DEV_SCRIPT, timeout=SANDBOX_START_DEV_TIMEOUT_SECONDS
                )

                expires_at = _now() + timedelta(seconds=settings.sandbox_ttl_seconds)
                game.sandbox_id = sandbox.sandbox_id
                game.sandbox_expires_at = expires_at
                await db.commit()

                self._last_platform_renew[sandbox.sandbox_id] = time.monotonic()
                return SandboxSessionInfo(
                    game_id=game.id,
                    sandbox_id=sandbox.sandbox_id,
                    preview_url=self.sandbox_client.preview_url(sandbox),
                    expires_at=expires_at,
                )

    async def _boot_and_restore(self, game: Game) -> e2b.AsyncSandbox:
        sandbox = await self.sandbox_client.create(game.id)
        try:
            work_dir = shlex.quote(settings.sandbox_workspace_dir)
            if game.snapshot_key and await self.oss.exists(game.snapshot_key):
                get_url = await self.oss.presign_get(game.snapshot_key)
                restore_cmd = (
                    f"curl -fsSL --retry {SANDBOX_CURL_RETRY_COUNT} {shlex.quote(get_url)} "
                    f"-o {SANDBOX_SNAPSHOT_TAR_TMP} && "
                    f"rm -rf {work_dir} && mkdir -p {work_dir} && "
                    f"tar -xzf {SANDBOX_SNAPSHOT_TAR_TMP} -C {work_dir} && "
                    f"rm -f {SANDBOX_SNAPSHOT_TAR_TMP} && "
                    f"{SANDBOX_PREPARE_WORKSPACE_SCRIPT}"
                )
                await self.sandbox_client.run_cmd(
                    sandbox, restore_cmd, timeout=SANDBOX_RESTORE_TIMEOUT_SECONDS
                )
                logger.info("已从北京 OSS 快照恢复工作区 game=%s key=%s", game.id, game.snapshot_key)
            else:
                await self.sandbox_client.run_cmd(
                    sandbox, SANDBOX_PREPARE_WORKSPACE_SCRIPT, timeout=SANDBOX_PREPARE_TIMEOUT_SECONDS
                )
                logger.info("已使用默认游戏模板初始化工作区 game=%s", game.id)

            if game.db_url:
                await self.inject_env(sandbox, {ENV_KEY_DATABASE_URL: game.db_url})

            return sandbox
        except Exception:
            await self.sandbox_client.kill(sandbox.sandbox_id)
            raise

    async def inject_env(self, sandbox: e2b.AsyncSandbox, values: dict[str, str]) -> None:
        lines = "\n".join(f"{k}={v}" for k, v in values.items()) + "\n"
        encoded = base64.b64encode(lines.encode("utf-8")).decode("ascii")
        env_path = shlex.quote(f"{settings.sandbox_workspace_dir}/.env")
        await self.sandbox_client.run_cmd(
            sandbox,
            f"echo {shlex.quote(encoded)} | base64 -d > {env_path}",
            timeout=SANDBOX_INJECT_ENV_TIMEOUT_SECONDS,
        )

    # ---------- 存活续签（前端心跳 + Agent 工具执行钩子共用） ----------

    async def renew(
        self, game_id: uuid.UUID, *, throttle_seconds: float = 0.0
    ) -> tuple[str | None, datetime | None]:
        async with self._sessions() as db:
            game = await db.get(Game, game_id)
            if game is None or not game.sandbox_id:
                return None, None
            sandbox_id = game.sandbox_id

            now_mono = time.monotonic()
            last_renew = self._last_platform_renew.get(sandbox_id, 0.0)
            if throttle_seconds <= 0 or (now_mono - last_renew) >= throttle_seconds:
                try:
                    await self.sandbox_client.connect(sandbox_id)
                    self._last_platform_renew[sandbox_id] = now_mono
                except Exception:
                    logger.warning("续签时发现沙盒 %s 已不可达", sandbox_id)
                    game.sandbox_id = None
                    game.sandbox_expires_at = None
                    await db.commit()
                    return None, None

            expires_at = _now() + timedelta(seconds=settings.sandbox_ttl_seconds)
            game.sandbox_expires_at = expires_at
            await db.commit()
            return sandbox_id, expires_at

    # ---------- 备份工作区到 OSS & 到期回收 ----------

    async def backup_workspace(self, game_id: uuid.UUID) -> str | None:
        """将当前运行中的沙盒工作区打包备份到北京 OSS（对话完成与到期销毁前均调用）。"""
        async with self._locker.game_lock(game_id):
            async with self._sessions() as db:
                game = await db.get(Game, game_id)
                if game is None or not game.sandbox_id:
                    return game.snapshot_key if game else None
                sandbox = await self.sandbox_client.connect(game.sandbox_id)
                key = await self._upload_workspace_tar(game.id, sandbox)
                game.snapshot_key = key
                await db.commit()
                return key

    async def _upload_workspace_tar(
        self, game_id: uuid.UUID, sandbox: e2b.AsyncSandbox
    ) -> str:
        excludes = " ".join(
            f"--exclude={shlex.quote('./' + name)}" for name in SANDBOX_ARCHIVE_EXCLUDES
        )
        work_dir = shlex.quote(settings.sandbox_workspace_dir)
        key = self.oss.workspace_snapshot_key(game_id)
        put_url = await self.oss.presign_put(key)

        cmd = (
            f"tar -czf {SANDBOX_SNAPSHOT_TAR_TMP} -C {work_dir} {excludes} . && "
            f"curl -fsS --retry {SANDBOX_CURL_RETRY_COUNT} -X PUT -T {SANDBOX_SNAPSHOT_TAR_TMP} "
            f"{shlex.quote(put_url)} && "
            f"rm -f {SANDBOX_SNAPSHOT_TAR_TMP}"
        )
        await self.sandbox_client.run_cmd(
            sandbox, cmd, timeout=SANDBOX_CMD_DEFAULT_TIMEOUT_SECONDS
        )
        if not await self.oss.exists(key):
            raise SandboxInfraError("上传工作区快照到 OSS 后校验不存在")
        return key

    async def expire_and_kill(self, game_id: uuid.UUID) -> bool:
        """5 分钟存活期满：先备份工作区到北京 OSS，再直接 kill 沙盒。"""
        async with self._locker.try_game_lock(game_id) as acquired:
            if not acquired:
                return False

            now = _now()
            should_renew = False
            async with self._sessions() as db:
                game = await db.get(Game, game_id)
                if game is None or not game.sandbox_id:
                    return False
                if game.agent_run_expires_at is not None and game.agent_run_expires_at > now:
                    should_renew = True
                elif game.sandbox_expires_at and game.sandbox_expires_at > now:
                    return False
                else:
                    sandbox_id = game.sandbox_id
                    try:
                        sandbox = await self.sandbox_client.connect(sandbox_id)
                        key = await self._upload_workspace_tar(game.id, sandbox)
                        game.snapshot_key = key
                        logger.info("沙盒到期前已备份工作区至 OSS game=%s key=%s", game.id, key)
                    except Exception as err:
                        logger.warning("沙盒 %s 到期备份失败（可能已被底层回收）: %s", sandbox_id, err)

                    await self.sandbox_client.kill(sandbox_id)
                    self._last_platform_renew.pop(sandbox_id, None)
                    game.sandbox_id = None
                    game.sandbox_expires_at = None
                    await db.commit()
                    logger.info("已销毁到期沙盒 game=%s sandbox=%s", game.id, sandbox_id)
                    return True

            if should_renew:
                # Agent 正在执行任务中，自动顺延
                await self.renew(game_id)
            return False

    async def sweep_expired_once(self) -> int:
        async with self._sessions() as db:
            expired_ids = list(
                (
                    await db.scalars(
                        select(Game.id).where(
                            Game.sandbox_id.is_not(None),
                            Game.sandbox_expires_at <= _now(),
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

    # ---------- 构建校验、打包导出发布用源码 & 删除清理 ----------

    async def verify_build(self, game_id: uuid.UUID) -> None:
        """唤醒沙盒并执行一次前端构建校验，确认代码无语法或打包错误。"""
        info = await self.ensure(game_id)
        sandbox = await self.sandbox_client.connect(info.sandbox_id)
        work_dir = shlex.quote(settings.sandbox_workspace_dir)
        await self.sandbox_client.run_cmd(
            sandbox,
            f"cd {work_dir} && {SANDBOX_BUILD_CMD}",
            timeout=SANDBOX_BUILD_CHECK_TIMEOUT_SECONDS,
        )

    async def export_deploy_tar_gz(self, game_id: uuid.UUID) -> bytes:
        """在沙盒中校验 npm run build 并导出用于部署 CloudBase 的源码 tar.gz 字节流。"""
        info = await self.ensure(game_id)
        sandbox = await self.sandbox_client.connect(info.sandbox_id)
        work_dir = shlex.quote(settings.sandbox_workspace_dir)
        excludes = " ".join(
            f"--exclude={shlex.quote('./' + name)}" for name in SANDBOX_ARCHIVE_EXCLUDES
        )

        # 单独运行 build 以便准确捕获构建错误，再导出 base64
        await self.sandbox_client.run_cmd(
            sandbox,
            f"cd {work_dir} && {SANDBOX_BUILD_CMD}",
            timeout=SANDBOX_DEPLOY_BUILD_TIMEOUT_SECONDS,
        )
        b64_out = await self.sandbox_client.run_cmd(
            sandbox,
            (
                f"tar -czf {SANDBOX_DEPLOY_TAR_TMP} -C {work_dir} {excludes} . && "
                f"base64 -w 0 {SANDBOX_DEPLOY_TAR_TMP} && "
                f"rm -f {SANDBOX_DEPLOY_TAR_TMP}"
            ),
            timeout=SANDBOX_EXPORT_TAR_TIMEOUT_SECONDS,
        )
        return base64.b64decode(b64_out.strip())

    async def cleanup_game(self, game_id: uuid.UUID, sandbox_id: str | None) -> None:
        async with self._locker.game_lock(game_id):
            if sandbox_id:
                await self.sandbox_client.kill(sandbox_id)
                self._last_platform_renew.pop(sandbox_id, None)
            await self.oss.delete_prefix(self.oss.game_prefix(game_id))
            async with self._sessions() as db:
                await db.execute(
                    update(Game)
                    .where(Game.id == game_id)
                    .values(sandbox_id=None, sandbox_expires_at=None)
                )
                await db.commit()
