from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING

from pydantic_ai.messages import ModelMessage

if TYPE_CHECKING:
    from app.services.deploy_service import DeployService
    from app.services.game_db_service import GameDbService
    from app.services.sandbox_manager import SandboxManager


@dataclass(frozen=True)
class AgentDeps:
    user_id: uuid.UUID
    game_id: uuid.UUID
    conversation_id: uuid.UUID
    sandbox_manager: SandboxManager
    game_db_service: GameDbService
    deploy_service: DeployService
    persist_step: Callable[[list[ModelMessage]], Awaitable[None]] | None = None
