# 游戏工程模板（Lite 沙盒版）

Express + Socket.IO + Phaser 4 + PostgreSQL 单服务同源模板，客户端 `dist/game.js` 直接运行在用户浏览器端，支持毫秒级 SSE 热更新与一键发布至腾讯云 CloudBase 云托管。

## 目录约定

| 区域 | 文件 | 说明 |
|---|---|---|
| **平台核心（勿改）** | `package.json`、`index.html`、`server/index.js`、`scripts/`、`Dockerfile` | 平台维护入口、静态托管与热重载 |
| **游戏代码（可改）** | `src/**`（Phaser 客户端）、`server/routes.js`（自定义后端接口与 Socket.IO）、`shared/**`、`db/config.js`、`db/migrate.js`、`public/**` | AI 自由编写区域 |

## 常用脚本

- `npm run dev`：`esbuild --watch` + `node --watch server/index.js`（沙盒内常驻）
- `npm run build`：生产编译生成 `dist/game.js`（部署 CloudBase 前校验）
- `npm run db:migrate`：读取 `db/config.js` 中的 `DATABASE_URL` 执行表结构迁移
