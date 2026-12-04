from __future__ import annotations

from typing import Annotated

from fastapi import Cookie, Depends, Request

from app.agent.runtime import GameAgentRuntime
from app.config import settings
from app.models.user import User
from app.services.auth_service import AuthService
from app.services.chat_service import ChatService
from app.services.conversation_service import ConversationService
from app.services.deploy_service import DeployService
from app.services.game_db_service import GameDbService
from app.services.game_service import GameService
from app.services.sandbox_manager import SandboxManager
from app.services.sandbox_proxy_service import SandboxProxyService


def get_auth_service(request: Request) -> AuthService:
    return request.app.state.auth_service


def get_game_service(request: Request) -> GameService:
    return request.app.state.game_service


def get_conversation_service(request: Request) -> ConversationService:
    return request.app.state.conversation_service


def get_chat_service(request: Request) -> ChatService:
    return request.app.state.chat_service


def get_sandbox_manager(request: Request) -> SandboxManager:
    return request.app.state.sandbox_manager


def get_sandbox_proxy_service(request: Request) -> SandboxProxyService:
    return request.app.state.sandbox_proxy_service


def get_game_db_service(request: Request) -> GameDbService:
    return request.app.state.game_db_service


def get_deploy_service(request: Request) -> DeployService:
    return request.app.state.deploy_service


def get_agent_runtime(request: Request) -> GameAgentRuntime:
    return request.app.state.agent_runtime


AuthServiceDep = Annotated[AuthService, Depends(get_auth_service)]
GameServiceDep = Annotated[GameService, Depends(get_game_service)]
ConversationServiceDep = Annotated[ConversationService, Depends(get_conversation_service)]
ChatServiceDep = Annotated[ChatService, Depends(get_chat_service)]
SandboxManagerDep = Annotated[SandboxManager, Depends(get_sandbox_manager)]
SandboxProxyServiceDep = Annotated[SandboxProxyService, Depends(get_sandbox_proxy_service)]
GameDbServiceDep = Annotated[GameDbService, Depends(get_game_db_service)]
DeployServiceDep = Annotated[DeployService, Depends(get_deploy_service)]
AgentRuntimeDep = Annotated[GameAgentRuntime, Depends(get_agent_runtime)]


async def get_current_user(
    auth_service: AuthServiceDep,
    token: str | None = Cookie(default=None, alias=settings.session_cookie),
) -> User:
    return await auth_service.get_authenticated_user(token)


CurrentUser = Annotated[User, Depends(get_current_user)]
