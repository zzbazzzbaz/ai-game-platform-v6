from __future__ import annotations

import logging
import uuid

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.constants import ENV_KEY_DATABASE_URL
from app.exceptions import GameDbProvisionError, NotFoundError
from app.infra.game_pg import GamePgClient
from app.models.game import Game
from app.services.sandbox_manager import SandboxManager

logger = logging.getLogger(__name__)


class GameDbService:
    """开通/获取游戏专属北京独立 PG 数据库连接串，并自动注入存活沙盒的 .env。"""

    def __init__(
        self,
        game_pg: GamePgClient,
        sandbox_manager: SandboxManager,
        session_factory: async_sessionmaker[AsyncSession],
    ) -> None:
        self._game_pg = game_pg
        self._sandbox_manager = sandbox_manager
        self._sessions = session_factory

    async def ensure_database_url(self, game_id: uuid.UUID) -> str:
        async with self._sessions() as db:
            game = await db.get(Game, game_id)
            if game is None:
                raise NotFoundError("游戏项目不存在")

            if not game.db_url:
                try:
                    db_url = await self._game_pg.provision_database(game_id)
                except Exception as err:
                    raise GameDbProvisionError(f"数据库开通失败: {err}") from err
                game.db_url = db_url
                await db.commit()
            else:
                db_url = game.db_url

            active_sandbox_id = game.sandbox_id

        if active_sandbox_id:
            try:
                sandbox = await self._sandbox_manager.sandbox_client.connect(active_sandbox_id)
                await self._sandbox_manager.inject_env(sandbox, {ENV_KEY_DATABASE_URL: db_url})
            except Exception as err:
                logger.warning("向运行中沙盒注入 DATABASE_URL 失败（下次唤醒会自动注入）: %s", err)

        return db_url
