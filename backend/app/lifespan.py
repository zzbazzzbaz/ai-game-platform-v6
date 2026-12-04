from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.agent.runtime import GameAgentRuntime
from app.infra.cloudbase import CloudBaseClient
from app.infra.database import async_session_factory, close_db, engine
from app.infra.game_pg import GamePgClient
from app.infra.observability import init_observability, shutdown_observability
from app.infra.oss import OssClient
from app.infra.pg_lock import PgAdvisoryLocker
from app.infra.sandbox import SandboxClient
from app.services.agent_run_registry import AgentRunRegistry
from app.services.auth_service import AuthService
from app.services.chat_service import ChatService
from app.services.conversation_service import ConversationService
from app.services.deploy_service import DeployService
from app.services.game_db_service import GameDbService
from app.services.game_service import GameService
from app.services.sandbox_manager import SandboxManager
from app.services.sandbox_proxy_service import SandboxProxyService
from app.services.sandbox_scheduler import SandboxScheduler

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    init_observability()
    oss_client = OssClient()
    sandbox_client = SandboxClient()
    game_pg_client = GamePgClient()
    cloudbase_client = CloudBaseClient()

    pg_locker = PgAdvisoryLocker(engine)
    auth_service = AuthService(async_session_factory)
    sandbox_proxy_service = SandboxProxyService()
    run_registry = AgentRunRegistry(async_session_factory)
    sandbox_manager = SandboxManager(
        sandbox_client, oss_client, async_session_factory, pg_locker
    )
    sandbox_scheduler = SandboxScheduler(sandbox_manager, pg_locker)
    game_db_service = GameDbService(game_pg_client, async_session_factory, pg_locker)
    game_service = GameService(async_session_factory, sandbox_manager)
    deploy_service = DeployService(
        sandbox_manager,
        sandbox_client,
        oss_client,
        cloudbase_client,
        async_session_factory,
        pg_locker,
    )
    conversation_service = ConversationService(async_session_factory, run_registry)
    agent_runtime = GameAgentRuntime(
        sandbox_client, sandbox_manager, game_db_service, deploy_service
    )
    chat_service = ChatService(
        conversation_service, run_registry, sandbox_manager, agent_runtime
    )

    await deploy_service.fail_interrupted_deployments()

    app.state.auth_service = auth_service
    app.state.sandbox_proxy_service = sandbox_proxy_service
    app.state.sandbox_manager = sandbox_manager
    app.state.sandbox_scheduler = sandbox_scheduler
    app.state.game_db_service = game_db_service
    app.state.game_service = game_service
    app.state.deploy_service = deploy_service
    app.state.conversation_service = conversation_service
    app.state.chat_service = chat_service

    sandbox_scheduler.start()
    logger.info("AI 游戏平台 V6 后端启动完成，APScheduler + PG 咨询锁沙盒巡检已开启")

    try:
        yield
    finally:
        await sandbox_scheduler.shutdown()
        await run_registry.shutdown()
        shutdown_observability()
        await close_db()
