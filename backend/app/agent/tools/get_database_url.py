from __future__ import annotations

from pydantic_ai import RunContext

from app.agent.context import AgentDeps


async def get_database_url(ctx: RunContext[AgentDeps]) -> str:
    """获取当前游戏专属的 PostgreSQL 数据库连接 URL，并自动注入沙盒工作区 `.env` 的 `DATABASE_URL`。"""
    url = await ctx.deps.game_db_service.ensure_database_url(ctx.deps.game_id)
    return (
        f"已开通并注入专属 PostgreSQL 数据库：\n"
        f"DATABASE_URL={url}\n"
        f"（已写入 `/home/user/workspace/.env`，沙盒开发服务会自动重启加载；"
        f"可在 `db/migrate.js` 中建表并运行 `npm run db:migrate`，在 `server/routes.js` 中通过 `process.env.DATABASE_URL` 使用。）"
    )
