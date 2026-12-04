from __future__ import annotations

import logging
from typing import Any

from pydantic_ai import RunContext
from pydantic_ai.capabilities import AbstractCapability
from pydantic_ai.messages import ToolCallPart
from pydantic_ai.tools import ToolDefinition

from app.agent.context import AgentDeps

logger = logging.getLogger(__name__)


class StepPersistenceCapability(AbstractCapability[AgentDeps]):
    """Agent 每次执行工具后增量落库当前会话进度。"""

    async def after_tool_execute(
        self,
        ctx: RunContext[AgentDeps],
        *,
        call: ToolCallPart,
        tool_def: ToolDefinition,
        args: dict[str, Any],
        result: Any,
    ) -> Any:
        if ctx.deps.persist_step is not None and ctx.messages:
            try:
                await ctx.deps.persist_step(list(ctx.messages))
            except Exception:
                logger.warning("增量保存会话步骤失败 conv=%s", ctx.deps.conversation_id, exc_info=True)
        return result
