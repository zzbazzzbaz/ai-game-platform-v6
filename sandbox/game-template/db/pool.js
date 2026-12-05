// PostgreSQL 连接池单例：按需懒初始化，供 server/routes.js 等服务端模块复用（严禁写入前端 src/ 或 shared/）。
import pg from "pg";

import { DATABASE_URL } from "./config.js";

const { Pool } = pg;

let pool = null;

/**
 * 返回进程内复用的 pg.Pool 实例，仅在首次访问时创建。
 * @returns {import("pg").Pool}
 */
export function getPool() {
  if (!pool) {
    if (!DATABASE_URL) {
      throw new Error("尚未配置 DATABASE_URL，请先调用 get_database_url 并写入 db/config.js");
    }
    pool = new Pool({
      connectionString: DATABASE_URL,
      max: 5,
      idleTimeoutMillis: 30000,
      connectionTimeoutMillis: 10000,
    });
  }
  return pool;
}

/**
 * 执行 SQL 查询。
 * @param {string} text
 * @param {unknown[]} [params]
 */
export function query(text, params) {
  return getPool().query(text, params);
}
