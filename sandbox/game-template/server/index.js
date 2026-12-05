import http from "node:http";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import express from "express";
import { Server } from "socket.io";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");

const PORT = Number(process.env.PORT || 3000);
const IS_DEV = process.env.DEV_RELOAD === "1";
const PLAY_PROXY_TOKEN = process.env.PLAY_PROXY_TOKEN || "";

const app = express();
app.disable("x-powered-by");
app.use(express.json({ limit: "5mb" }));

if (IS_DEV) {
  app.use((_req, res, next) => {
    res.setHeader("Access-Control-Allow-Origin", "*");
    res.setHeader("Access-Control-Allow-Headers", "*");
    res.setHeader("Access-Control-Allow-Methods", "GET,POST,PUT,DELETE,OPTIONS");
    next();
  });
}

if (!IS_DEV && PLAY_PROXY_TOKEN) {
  app.use((req, res, next) => {
    if (req.headers["x-play-token"] !== PLAY_PROXY_TOKEN) {
      return res.status(403).json({ error: "forbidden" });
    }
    next();
  });
}

app.get("/api/health", (_req, res) => {
  res.json({ ok: true });
});

const sseClients = new Set();

function currentBuildVersion() {
  try {
    const stat = fs.statSync(path.join(ROOT, "dist/game.js"));
    return `${stat.mtimeMs}-${stat.size}`;
  } catch {
    return null;
  }
}

if (IS_DEV) {
  app.get("/api/dev/version", (_req, res) => {
    const version = currentBuildVersion();
    if (!version) return res.status(404).json({ error: "not_built" });
    res.json({ version });
  });

  app.get("/__dev/reload", (req, res) => {
    res.setHeader("Content-Type", "text/event-stream");
    res.setHeader("Cache-Control", "no-cache, no-transform");
    res.setHeader("Connection", "keep-alive");
    res.flushHeaders?.();

    const initVersion = currentBuildVersion();
    if (initVersion) {
      res.write(`data: ${JSON.stringify({ type: "init", version: initVersion })}\n\n`);
    }

    sseClients.add(res);
    const keepAlive = setInterval(() => {
      res.write(": ping\n\n");
    }, 15000);

    req.on("close", () => {
      clearInterval(keepAlive);
      sseClients.delete(res);
    });
  });

  app.post("/__dev/notify", (_req, res) => {
    const version = currentBuildVersion() || String(Date.now());
    const payload = `data: ${JSON.stringify({ type: "reload", version })}\n\n`;
    for (const client of sseClients) {
      client.write(payload);
    }
    res.json({ ok: true, clients: sseClients.size, version });
  });
}

const server = http.createServer(app);
const io = new Server(server, {
  cors: { origin: "*" },
  allowRequest: (req, callback) => {
    if (!IS_DEV && PLAY_PROXY_TOKEN && req.headers["x-play-token"] !== PLAY_PROXY_TOKEN) {
      return callback("Forbidden", false);
    }
    callback(null, true);
  },
});

io.on("connection", (socket) => {
  socket.on("ping", () => socket.emit("pong"));
});

const routesFile = path.join(ROOT, "server/routes.js");
if (fs.existsSync(routesFile)) {
  try {
    const mod = await import(`./routes.js?t=${Date.now()}`);
    if (typeof mod.default === "function") {
      await mod.default(app, io);
    }
  } catch (err) {
    console.error("[server] 加载 server/routes.js 失败:", err);
  }
}

app.use(
  "/dist",
  express.static(path.join(ROOT, "dist"), {
    etag: !IS_DEV,
    maxAge: IS_DEV ? 0 : "1h",
    setHeaders: IS_DEV ? (res) => res.setHeader("Cache-Control", "no-store") : undefined,
  }),
);
app.use(express.static(path.join(ROOT, "public")));

app.use((req, res, next) => {
  if (req.method !== "GET" || req.path.startsWith("/api/") || req.path.startsWith("/socket.io/")) {
    return next();
  }
  if (IS_DEV) {
    res.setHeader("Cache-Control", "no-store");
  }
  res.sendFile(path.join(ROOT, "index.html"));
});

server.listen(PORT, "0.0.0.0", () => {
  console.log(`[server] listening on http://0.0.0.0:${PORT}`);
});

function shutdown(signal) {
  console.log(`[server] ${signal} 收到，优雅退出`);
  for (const client of sseClients) {
    client.end();
  }
  io.close();
  server.close(() => process.exit(0));
  setTimeout(() => process.exit(0), 3000).unref();
}

process.on("SIGTERM", () => shutdown("SIGTERM"));
process.on("SIGINT", () => shutdown("SIGINT"));
