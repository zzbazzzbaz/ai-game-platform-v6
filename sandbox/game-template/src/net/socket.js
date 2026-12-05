// 多人联机 Socket.IO 按需连接工具：仅在需要实时联机的游戏中显式调用，单机游戏禁止引入或自动连接。
import { io } from "socket.io-client";

/**
 * 建立受控重连的 WebSocket 连接，并启用指数退避以适配 FC 3.0 超时/实例回收与并发限流。
 * @param {Parameters<typeof io>[0]} [options]
 */
export function connectGameSocket(options = {}) {
  return io({
    transports: ["websocket"],
    reconnection: true,
    reconnectionDelay: 1000,
    reconnectionDelayMax: 10000,
    randomizationFactor: 0.5,
    ...options,
  });
}
