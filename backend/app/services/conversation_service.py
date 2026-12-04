from __future__ import annotations

import uuid
from datetime import UTC, datetime

from pydantic_ai.messages import ModelMessage, ModelMessagesTypeAdapter
from pydantic_ai.ui.vercel_ai import VercelAIAdapter
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.constants import (
    AUTO_CONVERSATION_TITLE_MAX_LENGTH,
    MIN_CONVERSATIONS_PER_GAME,
    UNTITLED_CONVERSATION_TITLES,
    VERCEL_AI_SDK_VERSION,
)
from app.exceptions import BadRequestError, NotFoundError
from app.models.conversation import Conversation
from app.models.game import Game
from app.schemas.conversation import ConversationDetailOut, ConversationSummaryOut
from app.services.game_service import GameService
from app.services.sandbox_manager import SandboxManager


class ConversationService:
    """游戏会话管理、归属鉴权、标题自动生成与消息持久化服务。"""

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        game_service: GameService,
        sandbox_manager: SandboxManager,
    ) -> None:
        self._sessions = session_factory
        self._game_service = game_service
        self._sandbox_manager = sandbox_manager

    async def get_owned_conversation(
        self, conversation_id: uuid.UUID, user_id: uuid.UUID
    ) -> Conversation:
        async with self._sessions() as db:
            conv = await db.get(Conversation, conversation_id)
        if conv is None or conv.user_id != user_id:
            raise NotFoundError("会话不存在")
        return conv

    async def list_conversations(
        self, game_id: uuid.UUID, user_id: uuid.UUID
    ) -> list[ConversationSummaryOut]:
        await self._game_service.get_owned_game(game_id, user_id)
        async with self._sessions() as db:
            rows = (
                await db.execute(
                    select(
                        Conversation.id,
                        Conversation.game_id,
                        Conversation.title,
                        Conversation.created_at,
                        Conversation.updated_at,
                    )
                    .where(Conversation.game_id == game_id)
                    .order_by(Conversation.updated_at.desc())
                )
            ).all()
        return [
            ConversationSummaryOut(
                id=r.id,
                game_id=r.game_id,
                title=r.title,
                created_at=r.created_at,
                updated_at=r.updated_at,
            )
            for r in rows
        ]

    async def create_conversation(
        self, game_id: uuid.UUID, user_id: uuid.UUID, title: str
    ) -> ConversationSummaryOut:
        await self._game_service.get_owned_game(game_id, user_id)
        async with self._sessions() as db:
            conv = Conversation(game_id=game_id, user_id=user_id, title=title.strip())
            db.add(conv)
            await db.commit()
            await db.refresh(conv)
            return ConversationSummaryOut.model_validate(conv)

    async def get_conversation_detail(
        self, conversation_id: uuid.UUID, user_id: uuid.UUID
    ) -> ConversationDetailOut:
        conv = await self.get_owned_conversation(conversation_id, user_id)
        return ConversationDetailOut(
            id=conv.id,
            game_id=conv.game_id,
            title=conv.title,
            messages=conv.ui_messages or [],
            is_running=await self._sandbox_manager.is_run_active(conv.game_id),
            created_at=conv.created_at,
            updated_at=conv.updated_at,
        )

    async def delete_conversation(self, conversation_id: uuid.UUID, user_id: uuid.UUID) -> None:
        async with self._sessions() as db:
            conv = await db.get(Conversation, conversation_id)
            if conv is None or conv.user_id != user_id:
                raise NotFoundError("会话不存在")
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
            conv = await db.get(Conversation, conversation_id)
            if conv is None or conv.user_id != user_id:
                raise NotFoundError("会话不存在")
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
        raw_msgs = ModelMessagesTypeAdapter.dump_python(all_messages, mode="json")
        ui_objs = VercelAIAdapter.dump_messages(all_messages, sdk_version=VERCEL_AI_SDK_VERSION)
        ui_msgs = [m.model_dump(mode="json", by_alias=True, exclude_none=True) for m in ui_objs]

        now = datetime.now(UTC)
        async with self._sessions() as db:
            conv = await db.get(Conversation, conversation_id)
            if conv is not None:
                conv.messages = raw_msgs
                conv.ui_messages = ui_msgs
                conv.updated_at = now
            game = await db.get(Game, game_id)
            if game is not None:
                game.updated_at = now
            await db.commit()
