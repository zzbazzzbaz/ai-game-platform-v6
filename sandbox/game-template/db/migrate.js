// 数据库迁移：自动加载 .env 并连接平台注入的 DATABASE_URL。
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import pg from "pg";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const envPath = path.join(ROOT, ".env");
if (fs.existsSync(envPath) && typeof process.loadEnvFile === "function") {
  try {
    process.loadEnvFile(envPath);
  } catch {}
}

const { Client } = pg;
const url = process.env.DATABASE_URL;

if (!url) {
  console.log("[db] 未配置 DATABASE_URL，跳过迁移");
  process.exit(0);
}

const client = new Client({ connectionString: url });

try {
  await client.connect();
  await client.query(`
    CREATE TABLE IF NOT EXISTS game_state (
      key text PRIMARY KEY,
      value jsonb NOT NULL DEFAULT '{}'::jsonb,
      updated_at timestamptz NOT NULL DEFAULT now()
    )
  `);
  console.log("[db] 迁移完成（game_state）");
} catch (error) {
  console.error(`[db] 迁移失败：${error.message}`);
  process.exitCode = 1;
} finally {
  await client.end();
}
