// Socket.IO WebSocket 长连接测试：经 Nginx 反代到 FC。
//
// 用法：
//   npm i socket.io-client@4
//   WS_URL=http://127.0.0.1:8088 GAME_SID=<32hex> HOLD_SECONDS=330 node ws_hold_test.mjs
//
// 断言：连接 transport=websocket；每秒 emit("ping")，收到 pong；
// 15 秒没 pong 视为失败；保持 HOLD_SECONDS 秒后主动断开。
import { io } from "socket.io-client";

const url = process.env.WS_URL || "http://127.0.0.1:8088";
const sid = process.env.GAME_SID || "0123456789abcdef0123456789abcdef";
const seconds = Number(process.env.HOLD_SECONDS || 330);
const useHost = process.env.USE_HOST_HEADER !== "0";

const opts = { transports: ["websocket"], reconnection: false, timeout: 20000 };
if (useHost) opts.extraHeaders = { Host: `${sid}.play.chatgqt.top` };

const started = Date.now();
const socket = io(url, opts);
let pongs = 0;
let watchdog;

const log = (...a) => console.log(new Date().toISOString(), ...a);

function resetWatchdog() {
  clearTimeout(watchdog);
  watchdog = setTimeout(() => {
    log(`WATCHDOG: no pong for 15s at ${pongs}`);
    process.exit(3);
  }, 15000);
}

socket.on("connect", () => {
  log("connected", socket.id, "transport=" + socket.io.engine.transport.name, "in " + (Date.now() - started) + "ms");
  resetWatchdog();
  const ping = setInterval(() => socket.emit("ping"), 1000);
  setTimeout(() => {
    clearInterval(ping);
    log("HOLD_DONE pongs=" + pongs + " elapsed=" + ((Date.now() - started) / 1000).toFixed(1) + "s");
    socket.disconnect();
    process.exit(0);
  }, seconds * 1000);
});
socket.on("pong", () => {
  pongs += 1;
  resetWatchdog();
  if (pongs % 30 === 0) log("pongs=" + pongs, "elapsed=" + ((Date.now() - started) / 1000).toFixed(1) + "s");
});
socket.on("disconnect", (reason) => log("disconnect", reason, "pongs=" + pongs));
socket.on("connect_error", (e) => { log("connect_error", e.message); process.exit(2); });
