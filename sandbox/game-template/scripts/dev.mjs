import { spawn } from "node:child_process";
import fs from "node:fs";
import path from "node:path";

import { context } from "esbuild";

import { devOptions } from "./esbuild.config.mjs";

const notifyPlugin = {
  name: "notify-browser-reload",
  setup(build) {
    build.onEnd(async (result) => {
      if (result.errors.length > 0) return;
      try {
        await fetch(`http://127.0.0.1:${process.env.PORT || 3000}/__dev/notify`, {
          method: "POST",
        });
      } catch {
        // 服务刚启动时忽略
      }
    });
  },
};

const ctx = await context({
  ...devOptions,
  plugins: [...(devOptions.plugins || []), notifyPlugin],
});
await ctx.watch();
console.log("[dev] esbuild 监听中…");

let server = null;
let shuttingDown = false;

function killServerTree(sig = "SIGTERM") {
  if (!server || !server.pid) return;
  try {
    process.kill(-server.pid, sig);
  } catch {
    try {
      server.kill(sig);
    } catch {}
  }
}

function startServer() {
  if (shuttingDown) return;
  const child = spawn(
    process.execPath,
    ["--watch", "--watch-path=server", "--watch-path=shared", "server/index.js"],
    {
      stdio: "inherit",
      detached: true,
      env: { ...process.env, DEV_RELOAD: "1" },
    },
  );
  server = child;
  child.on("exit", () => {
    if (!shuttingDown && server === child) {
      setTimeout(startServer, 1000);
    }
  });
}

startServer();

// 监听 .env 变更（例如注入 DATABASE_URL 后自动重启游戏后端）
const envFile = path.resolve(".env");
fs.watchFile(envFile, { interval: 1000 }, (curr, prev) => {
  if (curr.mtimeMs !== prev.mtimeMs && !shuttingDown) {
    console.log("[dev] 检测到 .env 更新，重启 server/index.js…");
    const old = server;
    server = null;
    if (old?.pid) {
      try {
        process.kill(-old.pid, "SIGTERM");
      } catch {}
    }
    setTimeout(startServer, 400);
  }
});

for (const signal of ["SIGTERM", "SIGINT"]) {
  process.on(signal, async () => {
    shuttingDown = true;
    fs.unwatchFile(envFile);
    await ctx.dispose();
    killServerTree(signal);
    process.exit(0);
  });
}
