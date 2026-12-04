# 游戏数据库连接简化需求（直接返回 URL 由 Agent 硬编码）

## 背景与决策

- 平台后续不会开放游戏源码下载/导出，且不需要兼容历史游戏数据。
- 当前游戏数据库连接存在较多胶水逻辑：`.env` 动态注入、沙盒启动/恢复重注入、`dev.mjs` 监听 `.env` 重启、CloudBase 部署传环境变量、以及 `GAME_DB_PASSWORD_MASTER_SECRET` 密码派生与双套 Host/Port 配置。
- 决定全面简化：由后端开通并持久化 `db_url` 后，直接将连接串返回给 Agent 写入游戏服务端源码。

## 改造需求

1. **移除 `.env` 动态注入与环境变量传递**
   - 移除 `SandboxManager.inject_env` 及沙盒创建/恢复时的 `DATABASE_URL` 注入逻辑。
   - `GameDbService.ensure_database_url` 仅负责查询/开通数据库并将 `db_url` 持久化到 `games.db_url`，不再连接沙盒写入 `.env`（可解除对 `SandboxManager` 的依赖）。
   - CloudBase 部署时不再注入 `DATABASE_URL` 环境变量（连接串已随服务端源码打包）。
   - 清理 `sandbox/game-template` 中 `.env` 加载、`dev.mjs` 对 `.env` 的监听重启逻辑及模板说明。

2. **Agent 工具与提示词调整**
   - `get_database_url` 工具直接返回游戏专属 PostgreSQL 连接 URL，不再提示“已写入 `.env`”或“使用 `process.env.DATABASE_URL`”。
   - 更新 Agent 提示词（`prompts.py`）与工具说明：引导 Agent 将返回的连接串直接写入服务端数据库配置/源码（如集中在一个服务端模块供 `db/migrate.js` 和 `server/routes.js` 复用），**严禁写入前端 `src/` 目录**。

3. **简化游戏数据库配置与密码生成（可选顺带清理）**
   - 合并重复的网络配置：将 `PG_ADMIN_HOST`/`PG_ADMIN_PORT` 与 `GAME_DB_HOST`/`GAME_DB_PORT` 合并为一套配置。
   - 移除 `GAME_DB_PASSWORD_MASTER_SECRET` 及 HMAC 派生逻辑，改为随机生成密码（如 `secrets.token_urlsafe`）并存入 `games.db_url`；在开通数据库时按 `game_id` 加锁（如 PG 咨询锁）保证并发幂等。
