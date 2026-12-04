import { spawn } from "node:child_process";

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
    ["--watch", "--watch-path=server", "--watch-path=shared", "--watch-path=db", "server/index.js"],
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

for (const signal of ["SIGTERM", "SIGINT"]) {
  process.on(signal, async () => {
    shuttingDown = true;
    await ctx.dispose();
    killServerTree(signal);
    process.exit(0);
  });
}
