# 沙盒生命周期定时任务重构需求（APScheduler + PG 咨询锁）

## 背景与现状

当前沙盒过期巡检采用 FastAPI `lifespan` 启动原生 `asyncio` 后台协程循环（`asyncio.create_task` + `stop_event` + `asyncio.wait_for`），主要存在以下问题：

1. **可读性与维护性差**：需要手写循环、事件停止信号与超时/取消异常处理，不如专业调度框架直观。
2. **与事件循环强耦合**：巡检逻辑直接耦合在 `SandboxManager` 中，并依赖进程内存状态（`_active_runs`、`_locks`）来判断任务是否运行中及防并发。
3. **不支持多进程部署**：若 `api` 容器开启多 worker（多进程），每个进程都会启动独立的巡检循环且内存状态互不可见，会导致重复扫库、锁失效及误杀运行中沙盒的问题。

## 改造需求

1. **调度器替换**：引入 **APScheduler**（`AsyncIOScheduler`）替代手写的 `sweep_loop` 与 `stop_event` 机制，在应用生命周期中以声明式方式配置固定间隔巡检任务。
2. **多进程防重执行**：巡检任务入口通过 **PostgreSQL 咨询锁（Advisory Lock）** 抢占全局锁，确保多 worker 部署下同一周期只有一个进程真正执行过期扫描与清理，其余进程直接跳过。
3. **状态与锁解耦（不依赖进程内共享）**：
   - 将单游戏并发锁（原 `SandboxManager._locks`）迁移至数据库层（如按 `game_id` 维度的 PG 咨询锁）。
   - 将 Agent 运行中状态（原 `SandboxManager._active_runs`）持久化到 Postgres（如运行态标记或心跳过期时间），使定时巡检无需与 API 请求共享事件循环内的内存状态。
4. **行为保持一致**：保持现有的沙盒 TTL、运行中自动顺延、到期先备份工作区到 OSS 再销毁沙盒等核心业务逻辑不变。
