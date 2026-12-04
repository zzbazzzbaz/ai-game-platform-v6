from __future__ import annotations

import asyncio
import json
import logging
import uuid
from collections.abc import Awaitable, Callable
from functools import partial
from typing import Any

from pydantic import ValidationError
from pydantic_ai import AgentRunResult
from pydantic_ai.exceptions import RunCancelled, UserError
from pydantic_ai.messages import (
    ModelRequest,
    UserPromptPart,
)
from pydantic_ai.ui.vercel_ai import VercelAIAdapter
from pydantic_ai.usage import UsageLimits
from starlette.responses import Response

from app.agent.context import AgentDeps
from app.agent.runtime import GameAgentRuntime
from app.constants import AGENT_REQUEST_LIMIT, VERCEL_AI_SDK_VERSION
from app.exceptions import BadRequestError, ConflictError, UnprocessableError
from app.infra.observability import trace_agent_turn
from app.services.agent_run_registry import AgentRunRegistry
from app.services.conversation_service import ConversationService
from app.services.sandbox_manager import SandboxManager
from app.utils.async_stream import run_detached_stream

logger = logging.getLogger(__name__)


class ChatService:
    """编排流式 AI 对话、并发运行锁、断连后台落库与取消控制。"""

    def __init__(
        self,
        conversation_service: ConversationService,
        run_registry: AgentRunRegistry,
        sandbox_manager: SandboxManager,
        agent_runtime: GameAgentRuntime,
    ) -> None:
        self._conversation_service = conversation_service
        self._run_registry = run_registry
        self._sandbox_manager = sandbox_manager
        self._agent_runtime = agent_runtime
        self._background_tasks: set[asyncio.Task[None]] = set()

    @staticmethod
    def parse_json_body(raw_body: bytes) -> dict[str, Any]:
        try:
            body = json.loads(raw_body)
        except (ValueError, UnicodeDecodeError) as err:
            raise BadRequestError("非法 JSON") from err
        if not isinstance(body, dict):
            raise BadRequestError("非法 JSON")
        return body

    @staticmethod
    def extract_latest_user_text(body: dict[str, Any]) -> str | None:
        msgs = body.get("messages")
        if not isinstance(msgs, list):
            return None
        for msg in reversed(msgs):
            if not isinstance(msg, dict) or msg.get("role") != "user":
                continue
            for part in msg.get("parts") or []:
                if isinstance(part, dict) and part.get("type") == "text" and part.get("text"):
                    text = str(part["text"]).strip()
                    if text:
                        return text
        return None

    @staticmethod
    def parse_conversation_id(body: dict[str, Any]) -> uuid.UUID:
        try:
            return uuid.UUID(str(body.get("id")))
        except (ValueError, TypeError) as err:
            raise BadRequestError("缺少合法会话 ID") from err

    def _build_adapter(
        self, raw_body: bytes, accept: str | None
    ) -> VercelAIAdapter[AgentDeps, str]:
        try:
            run_input = VercelAIAdapter.build_run_input(raw_body)
            return VercelAIAdapter(
                agent=self._agent_runtime.agent,
                run_input=run_input,
                accept=accept,
                manage_system_prompt="server",
                manage_message_history="server",
                sdk_version=VERCEL_AI_SDK_VERSION,
            )
        except (ValidationError, UserError) as err:
            raise UnprocessableError(str(err)) from err

    async def _backup_workspace_bg(self, game_id: uuid.UUID) -> None:
        try:
            await self._sandbox_manager.backup_workspace(game_id)
        except Exception:
            logger.debug("后台快照备份跳过 game=%s", game_id, exc_info=True)

    def _schedule_workspace_backup(self, game_id: uuid.UUID) -> None:
        task = asyncio.create_task(self._backup_workspace_bg(game_id))
        self._background_tasks.add(task)
        task.add_done_callback(self._background_tasks.discard)

    async def stream_chat(
        self, raw_body: bytes, *, accept: str | None, user_id: uuid.UUID
    ) -> Response:
        body = self.parse_json_body(raw_body)
        conversation_id = self.parse_conversation_id(body)
        latest_text = self.extract_latest_user_text(body)
        conv = await self._conversation_service.prepare_for_chat(
            conversation_id, user_id, latest_text
        )
        adapter = self._build_adapter(raw_body, accept)

        game_id = conv.game_id
        history = self._conversation_service.load_history(conv)

        run_handle = await self._run_registry.try_begin_run(game_id)
        if run_handle is None:
            raise ConflictError("当前游戏正在执行上一轮对话，请稍候")

        try:
            # 先立即把用户本轮输入写入会话表，确保哪怕立刻刷新页面也能看到用户消息
            if latest_text:
                optimistic = [*history, ModelRequest(parts=[UserPromptPart(content=latest_text)])]
                await self._conversation_service.persist_messages(
                    conversation_id, game_id, optimistic
                )
            sbx_info = await self._sandbox_manager.ensure(game_id)
        except BaseException:
            await self._run_registry.end_run(game_id, run_handle.run_id)
            raise

        persist = partial(self._conversation_service.persist_messages, conversation_id, game_id)
        deps = self._agent_runtime.build_deps(
            user_id=user_id,
            game_id=game_id,
            conversation_id=conversation_id,
            persist_step=persist,
        )

        async def _run_agent_turn(emit: Callable[[Any], Awaitable[None]]) -> None:
            try:
                with trace_agent_turn(
                    user_id=str(user_id),
                    session_id=str(conversation_id),
                    game_id=str(game_id),
                    sandbox_id=sbx_info.sandbox_id,
                    user_input=latest_text,
                ) as trace_run:
                    async def _on_complete(result: AgentRunResult[Any]) -> None:
                        trace_run.set_output(result.output)
                        await persist(list(result.all_messages()))
                        self._schedule_workspace_backup(game_id)

                    async def _on_cancel(cancelled: RunCancelled) -> None:
                        await persist(list(cancelled.all_messages()))

                    stream = adapter.run_stream(
                        message_history=history,
                        conversation_id=str(conversation_id),
                        deps=deps,
                        workspace=sbx_info.workspace_ref,
                        usage_limits=UsageLimits(request_limit=AGENT_REQUEST_LIMIT),
                        cancellation_token=run_handle.cancel_token,
                        on_complete=_on_complete,
                        on_cancel=_on_cancel,
                    )
                    async for event in stream:
                        await emit(event)
            except Exception:
                logger.exception("Agent 后台流执行异常 conv=%s", conversation_id)
            finally:
                await self._run_registry.end_run(game_id, run_handle.run_id)

        return adapter.streaming_response(
            run_detached_stream(_run_agent_turn, task_set=self._background_tasks)
        )

    async def cancel_chat(self, conversation_id: uuid.UUID, user_id: uuid.UUID) -> bool:
        conv = await self._conversation_service.get_owned_conversation(conversation_id, user_id)
        return await self._run_registry.cancel_run(conv.game_id)
