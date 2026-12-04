from __future__ import annotations

import asyncio
import logging
import uuid
from collections.abc import AsyncIterator
from typing import Any

from fastapi import Request
from pydantic import ValidationError
from pydantic_ai import AgentRunResult
from pydantic_ai.exceptions import RunCancelled, UserError
from pydantic_ai.messages import (
    ModelMessage,
    ModelMessagesTypeAdapter,
    ModelRequest,
    UserPromptPart,
)
from pydantic_ai.ui.vercel_ai import VercelAIAdapter
from starlette.responses import Response

from app.agent.context import AgentDeps
from app.agent.runtime import GameAgentRuntime
from app.constants import VERCEL_AI_SDK_VERSION
from app.exceptions import BadRequestError, ConflictError, UnprocessableError
from app.infra.observability import trace_agent_turn
from app.services.conversation_service import ConversationService
from app.services.deploy_service import DeployService
from app.services.game_db_service import GameDbService
from app.services.sandbox_manager import SandboxManager

logger = logging.getLogger(__name__)
_STREAM_END = object()


class ChatService:
    """编排流式 AI 对话、并发运行锁、断连后台落库与取消控制。"""

    def __init__(
        self,
        conversation_service: ConversationService,
        sandbox_manager: SandboxManager,
        game_db_service: GameDbService,
        deploy_service: DeployService,
        agent_runtime: GameAgentRuntime,
    ) -> None:
        self._conversation_service = conversation_service
        self._sandbox_manager = sandbox_manager
        self._game_db = game_db_service
        self._deploy = deploy_service
        self._agent_runtime = agent_runtime
        self._background_tasks: set[asyncio.Task[None]] = set()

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

    async def _safe_bg_backup(self, game_id: uuid.UUID) -> None:
        try:
            await self._sandbox_manager.backup_workspace(game_id)
        except Exception:
            logger.debug("后台快照备份跳过 game=%s", game_id, exc_info=True)

    async def stream_chat(self, request: Request, user_id: uuid.UUID) -> Response:
        try:
            body = await request.json()
        except ValueError as err:
            raise BadRequestError("非法 JSON") from err
        if not isinstance(body, dict):
            raise BadRequestError("非法 JSON")

        conversation_id = self.parse_conversation_id(body)
        latest_text = self.extract_latest_user_text(body)
        conv = await self._conversation_service.prepare_for_chat(
            conversation_id, user_id, latest_text
        )

        try:
            adapter = await VercelAIAdapter.from_request(
                request,
                agent=self._agent_runtime.agent,
                manage_system_prompt="server",
                manage_message_history="server",
                sdk_version=VERCEL_AI_SDK_VERSION,
            )
        except (ValidationError, UserError) as err:
            raise UnprocessableError(str(err)) from err

        game_id = conv.game_id
        history = ModelMessagesTypeAdapter.validate_python(conv.messages or [])

        run_handle = await self._sandbox_manager.try_begin_run(game_id)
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
            await self._sandbox_manager.end_run(game_id, run_handle.run_id)
            raise

        async def _persist_step(step_messages: list[ModelMessage]) -> None:
            await self._conversation_service.persist_messages(
                conversation_id, game_id, step_messages
            )

        deps = AgentDeps(
            user_id=user_id,
            game_id=game_id,
            conversation_id=conversation_id,
            sandbox_manager=self._sandbox_manager,
            game_db_service=self._game_db,
            deploy_service=self._deploy,
            persist_step=_persist_step,
        )

        async def _on_complete(result: AgentRunResult[Any]) -> None:
            await self._conversation_service.persist_messages(
                conversation_id, game_id, list(result.all_messages())
            )
            await self._safe_bg_backup(game_id)

        async def _on_cancel(cancelled: RunCancelled) -> None:
            await self._conversation_service.persist_messages(
                conversation_id, game_id, list(cancelled.all_messages())
            )

        # 后台独立任务执行 Agent 流：前端如果刷新断开 SSE，Agent 仍在后台安全跑完并完整落库
        queue: asyncio.Queue[Any] = asyncio.Queue()
        client_connected = True

        async def _producer() -> None:
            try:
                with trace_agent_turn(
                    user_id=str(user_id),
                    session_id=str(conversation_id),
                    game_id=str(game_id),
                    sandbox_id=sbx_info.sandbox_id,
                    user_input=latest_text,
                ) as trace_run:
                    async def _on_complete_traced(result: AgentRunResult[Any]) -> None:
                        trace_run.set_output(result.output)
                        await _on_complete(result)

                    stream = adapter.run_stream(
                        message_history=history,
                        conversation_id=str(conversation_id),
                        deps=deps,
                        workspace=sbx_info.workspace_ref,
                        cancellation_token=run_handle.cancel_token,
                        on_complete=_on_complete_traced,
                        on_cancel=_on_cancel,
                    )
                    async for event in stream:
                        if client_connected:
                            await queue.put(event)
            except Exception:
                logger.exception("Agent 后台流执行异常 conv=%s", conversation_id)
            finally:
                await self._sandbox_manager.end_run(game_id, run_handle.run_id)
                await queue.put(_STREAM_END)

        producer_task = asyncio.create_task(_producer())
        self._background_tasks.add(producer_task)
        producer_task.add_done_callback(self._background_tasks.discard)

        async def _client_stream() -> AsyncIterator[Any]:
            nonlocal client_connected
            try:
                while True:
                    item = await queue.get()
                    if item is _STREAM_END:
                        break
                    yield item
            finally:
                client_connected = False

        return adapter.streaming_response(_client_stream())

    async def cancel_chat(self, conversation_id: uuid.UUID, user_id: uuid.UUID) -> bool:
        conv = await self._conversation_service.get_owned_conversation(conversation_id, user_id)
        return await self._sandbox_manager.cancel_run(conv.game_id)
