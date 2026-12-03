from __future__ import annotations

import asyncio
import logging
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, HTTPException, Request, status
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
from app.deps import (
    AgentRuntimeDep,
    CurrentUser,
    DbSession,
    DeployServiceDep,
    GameDbServiceDep,
    SandboxManagerDep,
)
from app.infra.database import async_session_factory
from app.infra.sandbox import SandboxInfraError
from app.models.conversation import Conversation
from app.models.game import Game

logger = logging.getLogger(__name__)

router = APIRouter(tags=["流式对话"])
_STREAM_END = object()
_background_tasks: set[asyncio.Task[None]] = set()


def _extract_latest_user_text(body: dict[str, Any]) -> str | None:
    msgs = body.get("messages")
    if not isinstance(msgs, list):
        return None
    for msg in reversed(msgs):
        if not isinstance(msg, dict) or msg.get("role") != "user":
            continue
        for part in msg.get("parts") or []:
            if isinstance(part, dict) and part.get("type") == "text" and part.get("text"):
                return str(part["text"]).strip()
    return None


async def _persist_messages(
    conversation_id: uuid.UUID,
    game_id: uuid.UUID,
    all_messages: list[ModelMessage],
) -> None:
    raw_msgs = ModelMessagesTypeAdapter.dump_python(all_messages, mode="json")
    ui_objs = VercelAIAdapter.dump_messages(all_messages, sdk_version=6)
    ui_msgs = [m.model_dump(mode="json", by_alias=True, exclude_none=True) for m in ui_objs]

    now = datetime.now(UTC)
    async with async_session_factory() as db:
        conv = await db.get(Conversation, conversation_id)
        if conv is not None:
            conv.messages = raw_msgs
            conv.ui_messages = ui_msgs
            conv.updated_at = now
        game = await db.get(Game, game_id)
        if game is not None:
            game.updated_at = now
        await db.commit()


@router.post("/chat")
async def chat(
    request: Request,
    user: CurrentUser,
    db: DbSession,
    sandbox_manager: SandboxManagerDep,
    game_db_service: GameDbServiceDep,
    deploy_service: DeployServiceDep,
    agent_runtime: AgentRuntimeDep,
) -> Response:
    try:
        body = await request.json()
    except ValueError as err:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="非法 JSON") from err

    try:
        conversation_id = uuid.UUID(str(body.get("id")))
    except (ValueError, TypeError) as err:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="缺少合法会话 ID"
        ) from err

    conv = await db.get(Conversation, conversation_id)
    if conv is None or conv.user_id != user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="会话不存在")

    latest_text = _extract_latest_user_text(body)
    if conv.title in {"初始会话", "新会话"} and not conv.messages and latest_text:
        conv.title = latest_text[:32]
        await db.commit()

    try:
        adapter = await VercelAIAdapter.from_request(
            request,
            agent=agent_runtime.agent,
            manage_system_prompt="server",
            manage_message_history="server",
            sdk_version=6,
        )
    except (ValidationError, UserError) as err:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(err)
        ) from err

    game_id = conv.game_id
    history = ModelMessagesTypeAdapter.validate_python(conv.messages or [])

    cancel_token = sandbox_manager.try_begin_run(game_id)
    if cancel_token is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="当前游戏正在执行上一轮对话，请稍候"
        )

    # 先立即把用户本轮输入写入会话表，确保哪怕立刻刷新页面也能看到用户消息
    if latest_text:
        optimistic = [*history, ModelRequest(parts=[UserPromptPart(content=latest_text)])]
        await _persist_messages(conversation_id, game_id, optimistic)

    try:
        sbx_info = await sandbox_manager.ensure(game_id)
    except SandboxInfraError as err:
        sandbox_manager.end_run(game_id)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(err)
        ) from err
    except BaseException:
        sandbox_manager.end_run(game_id)
        raise

    async def _persist_step(step_messages: list[ModelMessage]) -> None:
        await _persist_messages(conversation_id, game_id, step_messages)

    deps = AgentDeps(
        user_id=user.id,
        game_id=game_id,
        conversation_id=conversation_id,
        sandbox_manager=sandbox_manager,
        game_db_service=game_db_service,
        deploy_service=deploy_service,
        persist_step=_persist_step,
    )

    async def _on_complete(result: AgentRunResult[Any]) -> None:
        await _persist_messages(conversation_id, game_id, list(result.all_messages()))
        await _safe_bg_backup(sandbox_manager, game_id)

    async def _on_cancel(cancelled: RunCancelled) -> None:
        await _persist_messages(conversation_id, game_id, list(cancelled.all_messages()))

    # 后台独立任务执行 Agent 流：前端如果刷新断开 SSE，Agent 仍在后台安全跑完并完整落库
    queue: asyncio.Queue[Any] = asyncio.Queue()
    client_connected = True

    async def _producer() -> None:
        try:
            stream = adapter.run_stream(
                message_history=history,
                conversation_id=str(conversation_id),
                deps=deps,
                workspace=sbx_info.workspace_ref,
                cancellation_token=cancel_token,
                on_complete=_on_complete,
                on_cancel=_on_cancel,
            )
            async for event in stream:
                if client_connected:
                    await queue.put(event)
        except Exception:
            logger.exception("Agent 后台流执行异常 conv=%s", conversation_id)
        finally:
            sandbox_manager.end_run(game_id)
            await queue.put(_STREAM_END)

    producer_task = asyncio.create_task(_producer())
    _background_tasks.add(producer_task)
    producer_task.add_done_callback(_background_tasks.discard)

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


async def _safe_bg_backup(sandbox_manager: SandboxManagerDep, game_id: uuid.UUID) -> None:
    try:
        await sandbox_manager.backup_workspace(game_id)
    except Exception:
        logger.debug("后台快照备份跳过 game=%s", game_id, exc_info=True)


@router.post("/conversations/{conversation_id}/cancel")
async def cancel_chat(
    conversation_id: uuid.UUID,
    user: CurrentUser,
    db: DbSession,
    sandbox_manager: SandboxManagerDep,
) -> dict[str, bool]:
    conv = await db.get(Conversation, conversation_id)
    if conv is None or conv.user_id != user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="会话不存在")
    cancelled = sandbox_manager.cancel_run(conv.game_id)
    return {"cancelled": cancelled}
