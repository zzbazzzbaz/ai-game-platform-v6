# 游戏工程模板（Lite 沙盒版）

Express + Socket.IO + Phaser 4 + PostgreSQL 单服务同源模板，客户端 `dist/game.js` 直接运行在用户浏览器端，支持毫秒级 SSE 热更新与一键发布至阿里云函数计算 FC 3.0。

## 目录约定

| 区域 | 文件 | 说明 |
|---|---|---|
| **平台核心（勿改）** | `package.json`、`index.html`、`server/index.js`、`scripts/` | 平台维护入口、静态托管与热重载 |
| **游戏代码（可改）** | `src/**`（Phaser 客户端，联机可用 `src/net/socket.js`）、`server/routes.js`（自定义后端接口与 Socket.IO）、`shared/**`、`db/config.js`、`db/pool.js`、`db/migrate.js`、`public/**` | AI 自由编写区域 |

## 常用脚本

- `npm run dev`：`esbuild --watch` + `node --watch server/index.js`（沙盒内常驻）
- `npm run build`：生产编译生成 `dist/game.js`（发布 FC 3.0 前校验）
- `npm run db:migrate`：读取 `db/config.js` 中的 `DATABASE_URL` 执行表结构迁移（发布时自动在沙盒执行）

## FC 3.0 运行时约定

- **数据库复用**：服务端从 `db/pool.js` 导入 `getPool` / `query` 复用连接池；`db/migrate.js` 必须幂等且只做增量兼容变更（加表/加列），避免影响仍在运行中的旧版本。
- **按需联机**：单机游戏严禁调用 `io()` 或导入 `src/net/socket.js`；需要实时联机时通过 `connectGameSocket()` 按需建立 WebSocket 连接，并处理断线重连后的状态恢复。
- **无常驻定时任务**：FC 在无请求/无连接时会冻结并在空闲后回收实例，内存状态会丢失。严禁无连接时运行全局 `setInterval`，房间主循环仅在 `io.engine.clientsCount > 0` 时启动并在连接清空后清理；需持久化数据一律写入 PostgreSQL。
