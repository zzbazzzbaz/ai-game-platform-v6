from __future__ import annotations

import asyncio
import io
import logging
import re
import tarfile
import time
import uuid
import zipfile
from contextlib import suppress
from typing import Any

import httpx
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import settings
from app.constants import (
    DEPLOYMENT_ERROR_MAX_LENGTH,
    INTERRUPTED_DEPLOYMENT_ERROR,
)
from app.exceptions import (
    BadRequestError,
    DeployBusyError,
    NotFoundError,
    RuntimeDeployError,
)
from app.infra.fc import FcClient
from app.infra.oss import OssClient
from app.infra.pg_lock import PgAdvisoryLocker
from app.infra.sandbox import SandboxClient
from app.infra.sandbox_cmds import (
    SANDBOX_DEPLOY_BUILD_TIMEOUT_SECONDS,
    SANDBOX_DEPLOY_MIGRATE_TIMEOUT_SECONDS,
    SANDBOX_DEPLOY_TAR_TMP,
    SANDBOX_EXPORT_TAR_TIMEOUT_SECONDS,
    build_db_migrate_cmd,
    build_npm_build_cmd,
    build_pack_deploy_tar_cmd,
    build_rm_f_cmd,
)
from app.models.deployment import Deployment, DeploymentStatus
from app.models.game import Game
from app.services.sandbox_manager import SandboxManager
from app.utils.ids import game_sid
from app.utils.time import utc_now

logger = logging.getLogger(__name__)

DEPLOY_HEALTHCHECK_PATH = "/api/health"
DEPLOY_HEALTHCHECK_INTERVAL_SECONDS = 1.0
DEPLOY_HEALTHCHECK_REQUEST_TIMEOUT_SECONDS = 10.0
PLAY_SID_PATTERN = re.compile(r"^[0-9a-f]{32}$")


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
    def __init__(
        self,
        sandbox_manager: SandboxManager,
        sandbox_client: SandboxClient,
        oss_client: OssClient,
        fc_client: FcClient,
        session_factory: async_sessionmaker[AsyncSession],
        pg_locker: PgAdvisoryLocker,
    ) -> None:
        self._sandbox_manager = sandbox_manager
        self._sandbox_client = sandbox_client
        self._oss = oss_client
        self._fc = fc_client
        self._sessions = session_factory
        self._locker = pg_locker
        self._tasks: set[asyncio.Task[None]] = set()

    @staticmethod
    def build_public_url(game_id: uuid.UUID) -> str:
        return f"https://{game_sid(game_id)}.{settings.play_domain}"

    async def fail_interrupted_deployments(self) -> None:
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
            current_host = await db.scalar(select(Game.runtime_host).where(Game.id == game_id))
            rows = list(
                (
                    await db.scalars(
                        select(Deployment)
                        .where(Deployment.game_id == game_id)
                        .order_by(Deployment.seq.desc())
                    )
                ).all()
            )
        for dep in rows:
            dep.is_active = bool(  # type: ignore[attr-defined]
                dep.status == DeploymentStatus.DEPLOYED
                and current_host
                and dep.runtime_host == current_host
            )
        return rows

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
            build_db_migrate_cmd(work_dir),
            timeout=SANDBOX_DEPLOY_MIGRATE_TIMEOUT_SECONDS,
        )
        await self._sandbox_client.run_cmd(
            sandbox,
            build_pack_deploy_tar_cmd(SANDBOX_DEPLOY_TAR_TMP, work_dir),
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

    async def _check_version_health(self, version_url: str) -> None:
        health_url = f"{version_url.rstrip('/')}{DEPLOY_HEALTHCHECK_PATH}"
        headers: dict[str, str] = {}
        if settings.play_proxy_token:
            headers["X-Play-Token"] = settings.play_proxy_token

        deadline = time.monotonic() + settings.fc_healthcheck_timeout_seconds
        last_error = "无响应"
        async with httpx.AsyncClient(
            timeout=DEPLOY_HEALTHCHECK_REQUEST_TIMEOUT_SECONDS,
            follow_redirects=True,
        ) as client:
            while True:
                try:
                    resp = await client.get(health_url, headers=headers)
                    if resp.status_code == 200:
                        return
                    last_error = f"HTTP {resp.status_code}"
                except Exception as err:
                    last_error = str(err)
                if time.monotonic() >= deadline:
                    break
                await asyncio.sleep(DEPLOY_HEALTHCHECK_INTERVAL_SECONDS)

        raise RuntimeDeployError(f"FC 版本健康检查未通过 ({health_url}): {last_error}")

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
        fc_version: str | None = None,
        runtime_host: str | None = None,
        error_message: str | None = None,
    ) -> None:
        now = utc_now()
        values: dict[str, Any] = {"status": status, "finished_at": now}
        if url is not None:
            values["url"] = url
        if archive_key is not None:
            values["archive_key"] = archive_key
        if fc_version is not None:
            values["fc_version"] = fc_version
        if runtime_host is not None:
            values["runtime_host"] = runtime_host
        if error_message is not None:
            values["error_message"] = error_message

        async with self._sessions() as db:
            await db.execute(
                update(Deployment).where(Deployment.id == deployment_id).values(**values)
            )
            if game_id is not None and url is not None and runtime_host is not None:
                await db.execute(
                    update(Game)
                    .where(Game.id == game_id)
                    .values(public_url=url, runtime_host=runtime_host)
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

            published = await self._fc.publish_version(game_id, archive_key)
            await self._check_version_health(published.url)
            public_url = self.build_public_url(game_id)

            await self._finish_deployment(
                deployment_id,
                status=DeploymentStatus.DEPLOYED,
                game_id=game_id,
                url=public_url,
                archive_key=archive_key,
                fc_version=published.version_id,
                runtime_host=published.runtime_host,
            )
            logger.info(
                "游戏发布成功 game=%s v%s fc_version=%s host=%s url=%s",
                game_id,
                seq,
                published.version_id,
                published.runtime_host,
                public_url,
            )
        except Exception as err:
            logger.exception("游戏发布失败 game=%s v%s", game_id, seq)
            await self._finish_deployment(
                deployment_id,
                status=DeploymentStatus.FAILED,
                error_message=str(err)[:DEPLOYMENT_ERROR_MAX_LENGTH],
            )

    async def activate_deployment(
        self, game_id: uuid.UUID, deployment_id: uuid.UUID
    ) -> Deployment:
        async with self._locker.game_deploy_lock(game_id):
            async with self._sessions() as db:
                await self._ensure_not_deploying(db, game_id)
                dep = await db.scalar(
                    select(Deployment).where(
                        Deployment.id == deployment_id,
                        Deployment.game_id == game_id,
                    )
                )
                if dep is None:
                    raise NotFoundError("发布记录不存在")
                if dep.status != DeploymentStatus.DEPLOYED or not dep.runtime_host:
                    raise BadRequestError("仅支持切换到已上线且具有效运行时地址的历史版本")

                public_url = dep.url or self.build_public_url(game_id)
                await db.execute(
                    update(Game)
                    .where(Game.id == game_id)
                    .values(runtime_host=dep.runtime_host, public_url=public_url)
                )
                await db.commit()
                await db.refresh(dep)
        dep.is_active = True  # type: ignore[attr-defined]
        return dep

    async def resolve_runtime_host(self, sid: str) -> str | None:
        if not PLAY_SID_PATTERN.fullmatch(sid):
            return None
        game_id = uuid.UUID(hex=sid)
        async with self._sessions() as db:
            host = await db.scalar(select(Game.runtime_host).where(Game.id == game_id))
        return host.strip() if host else None
