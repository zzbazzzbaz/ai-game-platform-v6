// 数据库迁移：读取 db/config.js 中的 DATABASE_URL 并执行建表。
import { DATABASE_URL } from "./config.js";

if (!DATABASE_URL) {
  console.log("[db] 未配置 DATABASE_URL，跳过迁移");
  process.exit(0);
}

const { default: pg } = await import("pg");
const { Client } = pg;
const client = new Client({ connectionString: DATABASE_URL });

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
