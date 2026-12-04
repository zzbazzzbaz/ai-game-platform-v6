from __future__ import annotations

import uuid
from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.dialects import postgresql
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.constants import INITIAL_CONVERSATION_TITLE
from app.exceptions import NotFoundError
from app.models.conversation import Conversation
from app.models.game import Game
from app.schemas.game import (
    DatabaseUrlOut,
    GameOut,
    SandboxHeartbeatOut,
    SandboxOpenOut,
)
from app.services.game_db_service import GameDbService
from app.services.sandbox_manager import SandboxManager


class GameService:
    """游戏项目 CRUD、归属鉴权与沙盒/数据库入口编排服务。"""

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        sandbox_manager: SandboxManager,
        game_db_service: GameDbService,
    ) -> None:
        self._sessions = session_factory
        self._sandbox_manager = sandbox_manager
        self._game_db = game_db_service

    @staticmethod
    def _to_game_out(game: Game, default_conversation_id: uuid.UUID | None) -> GameOut:
        return GameOut(
            id=game.id,
            name=game.name,
            sandbox_id=game.sandbox_id,
            sandbox_expires_at=game.sandbox_expires_at,
            has_snapshot=bool(game.snapshot_key),
            db_url=game.db_url,
            public_url=game.public_url,
            default_conversation_id=default_conversation_id,
            created_at=game.created_at,
            updated_at=game.updated_at,
        )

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

    async def list_games(self, user_id: uuid.UUID) -> list[GameOut]:
        async with self._sessions() as db:
            games = (
                await db.scalars(
                    select(Game).where(Game.user_id == user_id).order_by(Game.updated_at.desc())
                )
            ).all()
            latest_convs = await self._get_latest_conversation_ids(db, [g.id for g in games])
            return [self._to_game_out(g, latest_convs.get(g.id)) for g in games]

    async def create_game(self, user_id: uuid.UUID, name: str) -> GameOut:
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
            return self._to_game_out(game, conv.id)

    async def get_game(self, game_id: uuid.UUID, user_id: uuid.UUID) -> GameOut:
        async with self._sessions() as db:
            game = await self._fetch_owned_game(db, game_id, user_id)
            latest_conv_id = await db.scalar(
                select(Conversation.id)
                .where(Conversation.game_id == game.id)
                .order_by(Conversation.updated_at.desc())
                .limit(1)
            )
            return self._to_game_out(game, latest_conv_id)

    async def delete_game(self, game_id: uuid.UUID, user_id: uuid.UUID) -> None:
        game = await self.get_owned_game(game_id, user_id)
        await self._sandbox_manager.cleanup_game(game.id, game.sandbox_id)
        async with self._sessions() as db:
            target = await db.get(Game, game.id)
            if target is not None:
                await db.delete(target)
                await db.commit()

    async def open_sandbox(self, game_id: uuid.UUID, user_id: uuid.UUID) -> SandboxOpenOut:
        await self.get_owned_game(game_id, user_id)
        info = await self._sandbox_manager.ensure(game_id)
        return SandboxOpenOut(
            sandbox_id=info.sandbox_id,
            preview_url=info.preview_url,
            expires_at=info.expires_at,
        )

    async def heartbeat_sandbox(
        self, game_id: uuid.UUID, user_id: uuid.UUID
    ) -> SandboxHeartbeatOut:
        await self.get_owned_game(game_id, user_id)
        sandbox_id, expires_at = await self._sandbox_manager.renew(game_id)
        return SandboxHeartbeatOut(
            active=sandbox_id is not None,
            sandbox_id=sandbox_id,
            expires_at=expires_at,
        )

    async def provision_database(self, game_id: uuid.UUID, user_id: uuid.UUID) -> DatabaseUrlOut:
        await self.get_owned_game(game_id, user_id)
        db_url = await self._game_db.ensure_database_url(game_id)
        return DatabaseUrlOut(game_id=game_id, db_url=db_url)
