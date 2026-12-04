from __future__ import annotations

import uuid
from dataclasses import replace

from pydantic_ai.messages import (
    ModelMessage,
    ModelMessagesTypeAdapter,
    ModelRequest,
    ModelResponse,
    ToolCallPart,
    ToolReturnPart,
)
from pydantic_ai.ui.vercel_ai import VercelAIAdapter
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import load_only

from app.constants import (
    AUTO_CONVERSATION_TITLE_MAX_LENGTH,
    MIN_CONVERSATIONS_PER_GAME,
    UNTITLED_CONVERSATION_TITLES,
    VERCEL_AI_SDK_VERSION,
)
from app.exceptions import BadRequestError, NotFoundError
from app.models.conversation import Conversation
from app.models.game import Game
from app.services.agent_run_registry import AgentRunRegistry
from app.utils.time import utc_now


class ConversationService:
    """游戏会话管理、归属鉴权、标题自动生成与消息持久化服务。"""

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        run_registry: AgentRunRegistry,
    ) -> None:
        self._sessions = session_factory
        self._run_registry = run_registry

    @staticmethod
    async def _fetch_owned(
        db: AsyncSession, conversation_id: uuid.UUID, user_id: uuid.UUID
    ) -> Conversation:
        conv = await db.get(Conversation, conversation_id)
        if conv is None or conv.user_id != user_id:
            raise NotFoundError("会话不存在")
        return conv

    @staticmethod
    def repair_dangling_tool_calls(messages: list[ModelMessage]) -> list[ModelMessage]:
        """补齐被中断轮次中未闭合的 ToolCallPart，避免下游 LLM 校验或 UI 误判为审批等待。"""
        returned_ids = {
            part.tool_call_id
            for msg in messages
            if isinstance(msg, ModelRequest)
            for part in msg.parts
            if isinstance(part, ToolReturnPart)
        }
        repaired: list[ModelMessage] = []
        i = 0
        while i < len(messages):
            msg = messages[i]
            repaired.append(msg)
            if isinstance(msg, ModelResponse):
                missing = [
                    part
                    for part in msg.parts
                    if isinstance(part, ToolCallPart) and part.tool_call_id not in returned_ids
                ]
                if missing:
                    synthetic = [
                        ToolReturnPart(
                            tool_name=tc.tool_name,
                            content="工具执行已中断",
                            tool_call_id=tc.tool_call_id,
                            tool_kind=tc.tool_kind,
                            outcome="interrupted",
                        )
                        for tc in missing
                    ]
                    for tc in missing:
                        returned_ids.add(tc.tool_call_id)
                    if i + 1 < len(messages) and isinstance(messages[i + 1], ModelRequest):
                        next_req = messages[i + 1]
                        repaired.append(replace(next_req, parts=[*synthetic, *next_req.parts]))
                        i += 1
                    else:
                        repaired.append(ModelRequest(parts=synthetic))
            i += 1
        return repaired

    def load_history(self, conv: Conversation) -> list[ModelMessage]:
        raw = ModelMessagesTypeAdapter.validate_python(conv.messages or [])
        return self.repair_dangling_tool_calls(raw)

    async def get_owned_conversation(
        self, conversation_id: uuid.UUID, user_id: uuid.UUID
    ) -> Conversation:
        async with self._sessions() as db:
            return await self._fetch_owned(db, conversation_id, user_id)

    async def list_conversations(self, game_id: uuid.UUID) -> list[Conversation]:
        async with self._sessions() as db:
            rows = (
                await db.scalars(
                    select(Conversation)
                    .options(
                        load_only(
                            Conversation.id,
                            Conversation.game_id,
                            Conversation.user_id,
                            Conversation.title,
                            Conversation.created_at,
                            Conversation.updated_at,
                        )
                    )
                    .where(Conversation.game_id == game_id)
                    .order_by(Conversation.updated_at.desc())
                )
            ).all()
            return list(rows)

    async def create_conversation(
        self, game_id: uuid.UUID, user_id: uuid.UUID, title: str
    ) -> Conversation:
        async with self._sessions() as db:
            conv = Conversation(game_id=game_id, user_id=user_id, title=title.strip())
            db.add(conv)
            await db.commit()
            await db.refresh(conv)
            return conv

    async def is_game_running(self, game_id: uuid.UUID) -> bool:
        return await self._run_registry.is_run_active(game_id)

    async def delete_conversation(self, conversation_id: uuid.UUID, user_id: uuid.UUID) -> None:
        async with self._sessions() as db:
            conv = await self._fetch_owned(db, conversation_id, user_id)
            count = await db.scalar(
                select(func.count())
                .select_from(Conversation)
                .where(Conversation.game_id == conv.game_id)
            )
            if (count or 0) <= MIN_CONVERSATIONS_PER_GAME:
                raise BadRequestError("至少保留一个会话")
            await db.delete(conv)
            await db.commit()

    async def prepare_for_chat(
        self,
        conversation_id: uuid.UUID,
        user_id: uuid.UUID,
        latest_user_text: str | None,
    ) -> Conversation:
        async with self._sessions() as db:
            conv = await self._fetch_owned(db, conversation_id, user_id)
            if (
                conv.title in UNTITLED_CONVERSATION_TITLES
                and not conv.messages
                and latest_user_text
            ):
                conv.title = latest_user_text[:AUTO_CONVERSATION_TITLE_MAX_LENGTH]
                await db.commit()
                await db.refresh(conv)
            return conv

    async def persist_messages(
        self,
        conversation_id: uuid.UUID,
        game_id: uuid.UUID,
        all_messages: list[ModelMessage],
    ) -> None:
        repaired = self.repair_dangling_tool_calls(all_messages)
        raw_msgs = ModelMessagesTypeAdapter.dump_python(repaired, mode="json")
        ui_objs = VercelAIAdapter.dump_messages(repaired, sdk_version=VERCEL_AI_SDK_VERSION)
        ui_msgs = [m.model_dump(mode="json", by_alias=True, exclude_none=True) for m in ui_objs]

        async with self._sessions() as db:
            conv = await db.get(Conversation, conversation_id)
            if conv is not None:
                conv.messages = raw_msgs
                conv.ui_messages = ui_msgs
            await db.execute(
                update(Game).where(Game.id == game_id).values(updated_at=utc_now())
            )
            await db.commit()
