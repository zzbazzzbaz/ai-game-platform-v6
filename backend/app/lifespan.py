from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime

from fastapi import FastAPI
from sqlalchemy import update

from app.agent.runtime import GameAgentRuntime
from app.infra.cloudbase import CloudBaseClient
from app.infra.database import async_session_factory, close_db, init_db
from app.infra.game_pg import GamePgClient
from app.infra.oss import OssClient
from app.infra.sandbox import SandboxClient
from app.models.deployment import Deployment
from app.services.deploy_service import DeployService
from app.services.game_db_service import GameDbService
from app.services.sandbox_manager import SandboxManager

logger = logging.getLogger(__name__)


async def _fail_interrupted_deployments() -> None:
    async with async_session_factory() as db:
        await db.execute(
            update(Deployment)
            .where(Deployment.status == "deploying")
            .values(
                status="failed",
                error_message="服务重启导致进行中的部署中断，请重新发起部署",
                finished_at=datetime.now(UTC),
            )
        )
        await db.commit()


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    await init_db()
    await _fail_interrupted_deployments()

    oss_client = OssClient()
    sandbox_client = SandboxClient()
    game_pg_client = GamePgClient()
    cloudbase_client = CloudBaseClient()

    sandbox_manager = SandboxManager(sandbox_client, oss_client, async_session_factory)
    game_db_service = GameDbService(game_pg_client, sandbox_manager, async_session_factory)
    deploy_service = DeployService(
        sandbox_manager, game_db_service, oss_client, cloudbase_client, async_session_factory
    )
    agent_runtime = GameAgentRuntime(sandbox_client.e2b)

    app.state.sandbox_manager = sandbox_manager
    app.state.game_db_service = game_db_service
    app.state.deploy_service = deploy_service
    app.state.agent_runtime = agent_runtime

    stop_event = asyncio.Event()
    sweep_task = asyncio.create_task(sandbox_manager.sweep_loop(stop_event))
    logger.info("AI 游戏平台 V6 后端启动完成，5 分钟沙盒到期巡检已开启")

    try:
        yield
    finally:
        stop_event.set()
        sweep_task.cancel()
        try:
            await sweep_task
        except asyncio.CancelledError:
            pass
        await close_db()
