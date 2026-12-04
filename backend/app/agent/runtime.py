from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable
from pathlib import Path

from pydantic_ai import Agent
from pydantic_ai.messages import ModelMessage
from pydantic_ai.models import Model, infer_model
from pydantic_ai.providers.deepseek import DeepSeekProvider
from pydantic_ai_harness import Coder, E2BSandbox, Skills

from app.agent.capabilities.sandbox_renew import SandboxRenewCapability
from app.agent.capabilities.step_persistence import StepPersistenceCapability
from app.agent.context import AgentDeps
from app.agent.prompts import SYSTEM_INSTRUCTIONS
from app.agent.tools.deploy_cloudbase import deploy_cloudbase
from app.agent.tools.get_database_url import get_database_url
from app.config import settings
from app.constants import DOCKER_SKILLS_DIR, SUPPORTED_LLM_PROVIDER
from app.infra.sandbox import SandboxClient
from app.services.deploy_service import DeployService
from app.services.game_db_service import GameDbService
from app.services.sandbox_manager import SandboxManager


class ConfiguredDeepSeekProvider(DeepSeekProvider):
    @property
    def base_url(self) -> str:
        return settings.deepseek_base_url


def build_model() -> Model:
    def _provider_factory(name: str) -> ConfiguredDeepSeekProvider:
        if name != SUPPORTED_LLM_PROVIDER:
            raise ValueError(f"仅支持 {SUPPORTED_LLM_PROVIDER} provider，当前配置: {name}")
        return ConfiguredDeepSeekProvider(api_key=settings.deepseek_api_key)

    return infer_model(settings.model, provider_factory=_provider_factory)


def _resolve_skills_dir() -> Path:
    docker_path = Path(DOCKER_SKILLS_DIR)
    if docker_path.is_dir():
        return docker_path
    return Path(__file__).resolve().parents[3] / "sandbox" / "assets" / "skills"


class GameAgentRuntime:
    """组装全局复用的 Pydantic AI 游戏开发 Agent。"""

    def __init__(
        self,
        sandbox_client: SandboxClient,
        sandbox_manager: SandboxManager,
        game_db_service: GameDbService,
        deploy_service: DeployService,
    ) -> None:
        self._sandbox_manager = sandbox_manager
        self._game_db_service = game_db_service
        self._deploy_service = deploy_service
        self.model = build_model()
        skills_dir = _resolve_skills_dir()
        self.agent = Agent(
            self.model,
            deps_type=AgentDeps,
            instructions=SYSTEM_INSTRUCTIONS,
            tools=[get_database_url, deploy_cloudbase],
            capabilities=[
                E2BSandbox(
                    client=sandbox_client.e2b,
                    template=sandbox_client.template,
                    sandbox_timeout=sandbox_client.platform_timeout,
                    working_dir=sandbox_client.workspace_dir,
                ),
                Coder(),
                Skills(directories=skills_dir, missing_directories="skip"),
                SandboxRenewCapability(),
                StepPersistenceCapability(),
            ],
        )

    def build_deps(
        self,
        *,
        user_id: uuid.UUID,
        game_id: uuid.UUID,
        conversation_id: uuid.UUID,
        persist_step: Callable[[list[ModelMessage]], Awaitable[None]] | None = None,
    ) -> AgentDeps:
        return AgentDeps(
            user_id=user_id,
            game_id=game_id,
            conversation_id=conversation_id,
            sandbox_manager=self._sandbox_manager,
            game_db_service=self._game_db_service,
            deploy_service=self._deploy_service,
            persist_step=persist_step,
        )
