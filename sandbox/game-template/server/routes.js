// 游戏自定义服务端逻辑入口（AI 可自由修改本文件以添加 /api/* 接口或 Socket.IO 联机逻辑）。
// 如需访问数据库，请先调用 get_database_url 工具并将连接串写入 db/config.js，再从 ../db/pool.js 导入 { getPool, query } 复用连接池（严禁写入前端 src/）。
// 注意 FC 3.0 运行时约束：无连接/请求时实例会被冻结并回收，禁止注册常驻全局 setInterval；仅在有活跃连接时运行房间循环且全部断开后清理。

/**
 * @param {import("express").Express} app
 * @param {import("socket.io").Server} io
 */
export default async function registerRoutes(app, io) {
  // 示例：import { query } from "../db/pool.js";
  // 示例：app.get("/api/leaderboard", async (req, res) => { ... });
}
