from __future__ import annotations

from pydantic_ai import RunContext

from app.agent.context import AgentDeps


async def get_database_url(ctx: RunContext[AgentDeps]) -> str:
    """获取当前游戏专属的 PostgreSQL 数据库连接 URL（首次调用将自动开通并返回完整连接串）。

    使用规范：
    1. 将返回的连接串直接写入服务端模块 `db/config.js`（导出 `DATABASE_URL`），供 `db/migrate.js` 与 `server/routes.js` 共同导入；
    2. 严禁将该连接串或 `db/config.js` 写入或导入到前端 `src/` 或前后端共用的 `shared/` 目录中。
    """
    return await ctx.deps.game_db_service.ensure_database_url(ctx.deps.game_id)
