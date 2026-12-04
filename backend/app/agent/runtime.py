from __future__ import annotations

from pathlib import Path

import e2b
from pydantic_ai import Agent
from pydantic_ai.models import Model, infer_model
from pydantic_ai.providers.deepseek import DeepSeekProvider
from pydantic_ai_harness import Coder, E2BSandbox, Skills

from app.agent.capabilities.sandbox_renew import SandboxRenewCapability
from app.agent.context import AgentDeps
from app.agent.prompts import SYSTEM_INSTRUCTIONS
from app.agent.tools.deploy_cloudbase import deploy_cloudbase
from app.agent.tools.get_database_url import get_database_url
from app.config import settings
from app.constants import DOCKER_SKILLS_DIR, SUPPORTED_LLM_PROVIDER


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

    def __init__(self, e2b_client: e2b.E2B) -> None:
        self.model = build_model()
        skills_dir = _resolve_skills_dir()
        self.agent = Agent(
            self.model,
            deps_type=AgentDeps,
            instructions=SYSTEM_INSTRUCTIONS,
            tools=[get_database_url, deploy_cloudbase],
            capabilities=[
                E2BSandbox(
                    client=e2b_client,
                    template=settings.e2b_template,
                    sandbox_timeout=settings.sandbox_platform_timeout_seconds,
                    working_dir=settings.sandbox_workspace_dir,
                ),
                Coder(),
                Skills(directories=skills_dir, missing_directories="skip"),
                SandboxRenewCapability(),
            ],
        )
