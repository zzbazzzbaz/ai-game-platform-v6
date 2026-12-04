from __future__ import annotations

import asyncio
import io
import logging
import tarfile
import uuid
import zipfile
from datetime import UTC, datetime

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.constants import (
    DEPLOYMENT_ERROR_MAX_LENGTH,
    INTERRUPTED_DEPLOYMENT_ERROR,
    DeploymentStatus,
)
from app.exceptions import DeployBusyError
from app.infra.cloudbase import CloudBaseClient
from app.infra.oss import OssClient
from app.models.deployment import Deployment
from app.models.game import Game
from app.schemas.deployment import DeploymentOut
from app.services.game_db_service import GameDbService
from app.services.game_service import GameService
from app.services.sandbox_manager import SandboxManager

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
            rel = member.name.lstrip("./")
            if not rel:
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
        game_db_service: GameDbService,
        oss_client: OssClient,
        cloudbase_client: CloudBaseClient,
        session_factory: async_sessionmaker[AsyncSession],
        game_service: GameService,
    ) -> None:
        self._sandbox_manager = sandbox_manager
        self._game_db = game_db_service
        self._oss = oss_client
        self._cloudbase = cloudbase_client
        self._sessions = session_factory
        self._game_service = game_service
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
                    finished_at=datetime.now(UTC),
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

    async def list_user_deployments(
        self, game_id: uuid.UUID, user_id: uuid.UUID
    ) -> list[DeploymentOut]:
        await self._game_service.get_owned_game(game_id, user_id)
        rows = await self.list_deployments(game_id)
        return [DeploymentOut.model_validate(r) for r in rows]

    async def trigger_user_deploy(
        self, game_id: uuid.UUID, user_id: uuid.UUID
    ) -> DeploymentOut:
        await self._game_service.get_owned_game(game_id, user_id)
        dep = await self.trigger_deploy(game_id, wait=False)
        return DeploymentOut.model_validate(dep)

    async def trigger_deploy(self, game_id: uuid.UUID, *, wait: bool = False) -> Deployment:
        async with self._sessions() as db:
            running = await db.scalar(
                select(Deployment).where(
                    Deployment.game_id == game_id,
                    Deployment.status == DeploymentStatus.DEPLOYING,
                )
            )
            if running is not None:
                raise DeployBusyError(f"版本 v{running.seq} 正在部署中，请稍候查看进度")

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

        if wait:
            await self._run_deploy(deployment.id, game_id, deployment.seq)
            async with self._sessions() as db:
                refreshed = await db.get(Deployment, deployment.id)
                assert refreshed is not None
                return refreshed

        task = asyncio.create_task(self._run_deploy(deployment.id, game_id, deployment.seq))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return deployment

    async def _run_deploy(self, deployment_id: uuid.UUID, game_id: uuid.UUID, seq: int) -> None:
        try:
            tar_bytes = await self._sandbox_manager.export_deploy_tar_gz(game_id)
            zip_bytes = _tar_gz_to_zip(tar_bytes)

            archive_key = self._oss.deployment_archive_key(game_id, seq)
            await self._oss.put_bytes(archive_key, zip_bytes)

            async with self._sessions() as db:
                game = await db.get(Game, game_id)
                db_url = game.db_url if game else None

            # 若项目尚未申请数据库，不强制创建；若已创建则自动注入云托管容器环境变量
            public_url = await self._cloudbase.deploy_package(
                game_id, zip_bytes, db_url=db_url
            )

            async with self._sessions() as db:
                dep = await db.get(Deployment, deployment_id)
                game = await db.get(Game, game_id)
                if dep is not None:
                    dep.status = DeploymentStatus.DEPLOYED
                    dep.url = public_url
                    dep.archive_key = archive_key
                    dep.finished_at = datetime.now(UTC)
                if game is not None:
                    game.public_url = public_url
                await db.commit()
            logger.info("游戏发布成功 game=%s v%s url=%s", game_id, seq, public_url)
        except Exception as err:
            logger.exception("游戏发布失败 game=%s v%s", game_id, seq)
            async with self._sessions() as db:
                dep = await db.get(Deployment, deployment_id)
                if dep is not None:
                    dep.status = DeploymentStatus.FAILED
                    dep.error_message = str(err)[:DEPLOYMENT_ERROR_MAX_LENGTH]
                    dep.finished_at = datetime.now(UTC)
                    await db.commit()
