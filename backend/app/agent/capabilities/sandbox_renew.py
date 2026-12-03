from __future__ import annotations

from typing import Any

from pydantic_ai import RunContext
from pydantic_ai.capabilities import AbstractCapability
from pydantic_ai.messages import ToolCallPart
from pydantic_ai.tools import ToolDefinition

from app.agent.context import AgentDeps


class SandboxRenewCapability(AbstractCapability[AgentDeps]):
    """Agent 每次执行工具/命令后自动续签沙盒 5 分钟存活期（30 秒内防抖节流）。"""

    async def after_tool_execute(
        self,
        ctx: RunContext[AgentDeps],
        *,
        call: ToolCallPart,
        tool_def: ToolDefinition,
        args: dict[str, Any],
        result: Any,
    ) -> Any:
        await ctx.deps.sandbox_manager.renew(ctx.deps.game_id, throttle_seconds=30.0)
        return result
