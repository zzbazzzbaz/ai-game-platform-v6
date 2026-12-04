from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.dialects import postgresql
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.constants import INITIAL_CONVERSATION_TITLE
from app.exceptions import NotFoundError
from app.models.conversation import Conversation
from app.models.game import Game
from app.services.sandbox_manager import SandboxManager


@dataclass(frozen=True)
class GameSummary:
    game: Game
    default_conversation_id: uuid.UUID | None


class GameService:
    """游戏项目 CRUD 与归属鉴权服务。"""

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        sandbox_manager: SandboxManager,
    ) -> None:
        self._sessions = session_factory
        self._sandbox_manager = sandbox_manager

    @staticmethod
    async def _fetch_owned_game(
        db: AsyncSession, game_id: uuid.UUID, user_id: uuid.UUID
    ) -> Game:
        game = await db.get(Game, game_id)
        if game is None or game.user_id != user_id:
            raise NotFoundError("游戏项目不存在")
        return game

    @staticmethod
    async def _get_latest_conversation_ids(
        db: AsyncSession, game_ids: Sequence[uuid.UUID]
    ) -> dict[uuid.UUID, uuid.UUID]:
        if not game_ids:
            return {}
        stmt = (
            select(Conversation.game_id, Conversation.id)
            .where(Conversation.game_id.in_(game_ids))
            .ext(postgresql.distinct_on(Conversation.game_id))
            .order_by(Conversation.game_id, Conversation.updated_at.desc())
        )
        rows = (await db.execute(stmt)).all()
        return {row.game_id: row.id for row in rows}

    async def get_owned_game(self, game_id: uuid.UUID, user_id: uuid.UUID) -> Game:
        async with self._sessions() as db:
            return await self._fetch_owned_game(db, game_id, user_id)

    async def list_games(self, user_id: uuid.UUID) -> list[GameSummary]:
        async with self._sessions() as db:
            games = (
                await db.scalars(
                    select(Game).where(Game.user_id == user_id).order_by(Game.updated_at.desc())
                )
            ).all()
            latest_convs = await self._get_latest_conversation_ids(db, [g.id for g in games])
            return [GameSummary(game=g, default_conversation_id=latest_convs.get(g.id)) for g in games]

    async def create_game(self, user_id: uuid.UUID, name: str) -> GameSummary:
        async with self._sessions() as db:
            game = Game(user_id=user_id, name=name.strip())
            db.add(game)
            await db.flush()

            conv = Conversation(
                game_id=game.id, user_id=user_id, title=INITIAL_CONVERSATION_TITLE
            )
            db.add(conv)
            await db.commit()
            await db.refresh(game)
            return GameSummary(game=game, default_conversation_id=conv.id)

    async def get_game(self, game_id: uuid.UUID, user_id: uuid.UUID) -> GameSummary:
        async with self._sessions() as db:
            game = await self._fetch_owned_game(db, game_id, user_id)
            latest_convs = await self._get_latest_conversation_ids(db, [game.id])
            return GameSummary(game=game, default_conversation_id=latest_convs.get(game.id))

    async def delete_game(self, game_id: uuid.UUID) -> None:
        await self._sandbox_manager.cleanup_game(game_id)
        async with self._sessions() as db:
            target = await db.get(Game, game_id)
            if target is not None:
                await db.delete(target)
                await db.commit()
