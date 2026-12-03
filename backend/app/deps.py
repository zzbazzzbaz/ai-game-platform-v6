from __future__ import annotations

from typing import Annotated

from fastapi import Cookie, Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.runtime import GameAgentRuntime
from app.config import settings
from app.infra.database import get_db_session
from app.models.user import User
from app.services.auth_service import verify_session_token
from app.services.deploy_service import DeployService
from app.services.game_db_service import GameDbService
from app.services.sandbox_manager import SandboxManager

DbSession = Annotated[AsyncSession, Depends(get_db_session)]


async def get_current_user(
    db: DbSession,
    token: str | None = Cookie(default=None, alias=settings.session_cookie),
) -> User:
    if not token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="未登录或会话已过期")
    user_id = verify_session_token(token)
    if user_id is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="未登录或会话已过期")
    user = await db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="用户不存在")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def get_sandbox_manager(request: Request) -> SandboxManager:
    return request.app.state.sandbox_manager


def get_game_db_service(request: Request) -> GameDbService:
    return request.app.state.game_db_service


def get_deploy_service(request: Request) -> DeployService:
    return request.app.state.deploy_service


def get_agent_runtime(request: Request) -> GameAgentRuntime:
    return request.app.state.agent_runtime


SandboxManagerDep = Annotated[SandboxManager, Depends(get_sandbox_manager)]
GameDbServiceDep = Annotated[GameDbService, Depends(get_game_db_service)]
DeployServiceDep = Annotated[DeployService, Depends(get_deploy_service)]
AgentRuntimeDep = Annotated[GameAgentRuntime, Depends(get_agent_runtime)]
