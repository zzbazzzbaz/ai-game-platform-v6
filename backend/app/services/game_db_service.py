from __future__ import annotations

import uuid

from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.exceptions import GameDbProvisionError, NotFoundError
from app.infra.game_pg import GamePgClient
from app.infra.pg_lock import PgAdvisoryLocker
from app.models.game import Game


class GameDbService:
    """开通并持久化游戏专属北京独立 PostgreSQL 数据库连接串（按 game_id 加咨询锁幂等开通）。"""

    def __init__(
        self,
        game_pg: GamePgClient,
        session_factory: async_sessionmaker[AsyncSession],
        pg_locker: PgAdvisoryLocker,
    ) -> None:
        self._game_pg = game_pg
        self._sessions = session_factory
        self._locker = pg_locker

    async def ensure_database_url(self, game_id: uuid.UUID) -> str:
        async with self._sessions() as db:
            game = await db.get(Game, game_id)
            if game is None:
                raise NotFoundError("游戏项目不存在")
            if game.db_url:
                return game.db_url

        async with self._locker.game_db_lock(game_id):
            async with self._sessions() as db:
                game = await db.get(Game, game_id)
                if game is None:
                    raise NotFoundError("游戏项目不存在")
                if game.db_url:
                    return game.db_url

            try:
                db_url = await self._game_pg.provision_database(game_id)
            except Exception as err:
                raise GameDbProvisionError(f"数据库开通失败: {err}") from err

            async with self._sessions() as db:
                await db.execute(update(Game).where(Game.id == game_id).values(db_url=db_url))
                await db.commit()
                return db_url
