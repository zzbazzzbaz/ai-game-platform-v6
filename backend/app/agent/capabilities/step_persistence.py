from __future__ import annotations

import logging

from pydantic_ai import RunContext
from pydantic_ai.capabilities import AbstractCapability
from pydantic_ai.models import ModelRequestContext

from app.agent.context import AgentDeps

logger = logging.getLogger(__name__)


class StepPersistenceCapability(AbstractCapability[AgentDeps]):
    """每次工具回传给模型前增量落库完整会话进度（确保消息中的工具调用均已闭环）。"""

    async def before_model_request(
        self,
        ctx: RunContext[AgentDeps],
        request_context: ModelRequestContext,
    ) -> ModelRequestContext:
        if ctx.run_step > 0 and ctx.deps.persist_step is not None and request_context.messages:
            try:
                await ctx.deps.persist_step(list(request_context.messages))
            except Exception:
                logger.warning("增量保存会话步骤失败 conv=%s", ctx.deps.conversation_id, exc_info=True)
        return request_context
