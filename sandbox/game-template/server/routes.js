// 游戏自定义服务端逻辑入口（AI 可自由修改本文件以添加 /api/* 接口或 Socket.IO 联机逻辑）。
// 如需访问数据库，请先调用 get_database_url 工具并将连接串写入 db/config.js，再从 ../db/config.js 导入 DATABASE_URL 配合 `pg` 模块使用（严禁写入前端 src/）。

/**
 * @param {import("express").Express} app
 * @param {import("socket.io").Server} io
 */
export default async function registerRoutes(app, io) {
  // 示例：app.get("/api/leaderboard", async (req, res) => { ... });
}
