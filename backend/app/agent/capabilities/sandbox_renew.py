from __future__ import annotations

import logging
from typing import Any

from pydantic_ai import RunContext
from pydantic_ai.capabilities import AbstractCapability
from pydantic_ai.messages import ToolCallPart
from pydantic_ai.tools import ToolDefinition

from app.agent.context import AgentDeps
from app.constants import AGENT_RENEW_THROTTLE_SECONDS

logger = logging.getLogger(__name__)


class SandboxRenewCapability(AbstractCapability[AgentDeps]):
    """Agent 每次执行工具后：自动续签沙盒 5 分钟存活期，并增量落库当前会话进度。"""

    async def after_tool_execute(
        self,
        ctx: RunContext[AgentDeps],
        *,
        call: ToolCallPart,
        tool_def: ToolDefinition,
        args: dict[str, Any],
        result: Any,
    ) -> Any:
        await ctx.deps.sandbox_manager.renew(
            ctx.deps.game_id, throttle_seconds=AGENT_RENEW_THROTTLE_SECONDS
        )
        if ctx.deps.persist_step is not None and ctx.messages:
            try:
                await ctx.deps.persist_step(list(ctx.messages))
            except Exception:
                logger.warning("增量保存会话步骤失败 conv=%s", ctx.deps.conversation_id, exc_info=True)
        return result
