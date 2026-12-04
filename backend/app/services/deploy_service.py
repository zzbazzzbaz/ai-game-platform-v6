from __future__ import annotations

import asyncio
import io
import logging
import tarfile
import uuid
import zipfile
from contextlib import suppress
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.constants import (
    DEPLOYMENT_ERROR_MAX_LENGTH,
    INTERRUPTED_DEPLOYMENT_ERROR,
)
from app.exceptions import DeployBusyError
from app.infra.cloudbase import CloudBaseClient
from app.infra.oss import OssClient
from app.infra.pg_lock import PgAdvisoryLocker
from app.infra.sandbox import SandboxClient
from app.infra.sandbox_cmds import (
    SANDBOX_DEPLOY_BUILD_TIMEOUT_SECONDS,
    SANDBOX_DEPLOY_TAR_TMP,
    SANDBOX_EXPORT_TAR_TIMEOUT_SECONDS,
    build_npm_build_cmd,
    build_pack_tar_cmd,
    build_rm_f_cmd,
)
from app.models.deployment import Deployment, DeploymentStatus
from app.models.game import Game
from app.services.sandbox_manager import SandboxManager
from app.utils.time import utc_now

logger = logging.getLogger(__name__)


def _tar_gz_to_zip(tar_gz_bytes: bytes) -> bytes:
    zip_buf = io.BytesIO()
    with (
        tarfile.open(fileobj=io.BytesIO(tar_gz_bytes), mode="r:gz") as tar,
        zipfile.ZipFile(zip_buf, "w", zipfile.ZIP_DEFLATED) as zf,
    ):
        for member in tar.getmembers():
            if not member.isfile():
                continue
            rel = member.name.removeprefix("./").lstrip("/")
            if not rel or rel == ".":
                continue
            extracted = tar.extractfile(member)
            if extracted is not None:
                zf.writestr(rel, extracted.read())
    return zip_buf.getvalue()


class DeployService:
    """编排游戏编译校验、OSS 发布包归档、CloudBase 容器部署与历史状态记录。"""

    def __init__(
        self,
        sandbox_manager: SandboxManager,
        sandbox_client: SandboxClient,
        oss_client: OssClient,
        cloudbase_client: CloudBaseClient,
        session_factory: async_sessionmaker[AsyncSession],
        pg_locker: PgAdvisoryLocker,
    ) -> None:
        self._sandbox_manager = sandbox_manager
        self._sandbox_client = sandbox_client
        self._oss = oss_client
        self._cloudbase = cloudbase_client
        self._sessions = session_factory
        self._locker = pg_locker
        self._tasks: set[asyncio.Task[None]] = set()

    async def fail_interrupted_deployments(self) -> None:
        """启动恢复：将服务重启前中断的部署记录标记为失败。"""
        async with self._sessions() as db:
            await db.execute(
                update(Deployment)
                .where(Deployment.status == DeploymentStatus.DEPLOYING)
                .values(
                    status=DeploymentStatus.FAILED,
                    error_message=INTERRUPTED_DEPLOYMENT_ERROR,
                    finished_at=utc_now(),
                )
            )
            await db.commit()

    async def list_deployments(self, game_id: uuid.UUID) -> list[Deployment]:
        async with self._sessions() as db:
            rows = (
                await db.scalars(
                    select(Deployment)
                    .where(Deployment.game_id == game_id)
                    .order_by(Deployment.seq.desc())
                )
            ).all()
            return list(rows)

    @staticmethod
    async def _ensure_not_deploying(db: AsyncSession, game_id: uuid.UUID) -> None:
        running = await db.scalar(
            select(Deployment).where(
                Deployment.game_id == game_id,
                Deployment.status == DeploymentStatus.DEPLOYING,
            )
        )
        if running is not None:
            raise DeployBusyError(f"版本 v{running.seq} 正在部署中，请稍候查看进度")

    async def _build_and_export_zip(self, game_id: uuid.UUID) -> bytes:
        sandbox, _ = await self._sandbox_manager.acquire_sandbox(game_id)
        work_dir = self._sandbox_client.workspace_dir
        await self._sandbox_client.run_cmd(
            sandbox,
            build_npm_build_cmd(work_dir),
            timeout=SANDBOX_DEPLOY_BUILD_TIMEOUT_SECONDS,
        )
        await self._sandbox_client.run_cmd(
            sandbox,
            build_pack_tar_cmd(SANDBOX_DEPLOY_TAR_TMP, work_dir),
            timeout=SANDBOX_EXPORT_TAR_TIMEOUT_SECONDS,
        )
        try:
            tar_bytes = await self._sandbox_client.read_file_bytes(
                sandbox,
                SANDBOX_DEPLOY_TAR_TMP,
                timeout=SANDBOX_EXPORT_TAR_TIMEOUT_SECONDS,
            )
        finally:
            with suppress(Exception):
                await self._sandbox_client.run_cmd(
                    sandbox, build_rm_f_cmd(SANDBOX_DEPLOY_TAR_TMP), timeout=15.0
                )
        return _tar_gz_to_zip(tar_bytes)

    async def trigger_deploy(
        self, game_id: uuid.UUID, *, precheck_build: bool = False
    ) -> Deployment:
        prebuilt_zip: bytes | None = None
        if precheck_build:
            async with self._sessions() as db:
                await self._ensure_not_deploying(db, game_id)
            prebuilt_zip = await self._build_and_export_zip(game_id)

        async with self._locker.game_deploy_lock(game_id):
            async with self._sessions() as db:
                await self._ensure_not_deploying(db, game_id)
                max_seq = await db.scalar(
                    select(func.coalesce(func.max(Deployment.seq), 0)).where(
                        Deployment.game_id == game_id
                    )
                )
                deployment = Deployment(
                    game_id=game_id,
                    seq=int(max_seq or 0) + 1,
                    status=DeploymentStatus.DEPLOYING,
                )
                db.add(deployment)
                await db.commit()
                await db.refresh(deployment)

        task = asyncio.create_task(
            self._run_deploy(deployment.id, game_id, deployment.seq, prebuilt_zip=prebuilt_zip)
        )
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return deployment

    async def _finish_deployment(
        self,
        deployment_id: uuid.UUID,
        *,
        status: DeploymentStatus,
        game_id: uuid.UUID | None = None,
        url: str | None = None,
        archive_key: str | None = None,
        error_message: str | None = None,
    ) -> None:
        now = utc_now()
        values: dict[str, Any] = {"status": status, "finished_at": now}
        if url is not None:
            values["url"] = url
        if archive_key is not None:
            values["archive_key"] = archive_key
        if error_message is not None:
            values["error_message"] = error_message

        async with self._sessions() as db:
            await db.execute(
                update(Deployment).where(Deployment.id == deployment_id).values(**values)
            )
            if game_id is not None and url is not None:
                await db.execute(
                    update(Game).where(Game.id == game_id).values(public_url=url)
                )
            await db.commit()

    async def _run_deploy(
        self,
        deployment_id: uuid.UUID,
        game_id: uuid.UUID,
        seq: int,
        *,
        prebuilt_zip: bytes | None = None,
    ) -> None:
        try:
            zip_bytes = (
                prebuilt_zip
                if prebuilt_zip is not None
                else await self._build_and_export_zip(game_id)
            )
            archive_key = self._oss.deployment_archive_key(game_id, seq)
            await self._oss.put_bytes(archive_key, zip_bytes)

            public_url = await self._cloudbase.deploy_package(game_id, zip_bytes)

            await self._finish_deployment(
                deployment_id,
                status=DeploymentStatus.DEPLOYED,
                game_id=game_id,
                url=public_url,
                archive_key=archive_key,
            )
            logger.info("游戏发布成功 game=%s v%s url=%s", game_id, seq, public_url)
        except Exception as err:
            logger.exception("游戏发布失败 game=%s v%s", game_id, seq)
            await self._finish_deployment(
                deployment_id,
                status=DeploymentStatus.FAILED,
                error_message=str(err)[:DEPLOYMENT_ERROR_MAX_LENGTH],
            )
