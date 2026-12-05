# AI Game Platform V6

基于 **FastAPI + Pydantic AI + 阿里云北京 Agent Sandbox (Lite) + 阿里云 OSS + 阿里云函数计算 FC 3.0** 重构的新一代全栈 AI 网页游戏创作平台。

## 核心架构特性

- **纯净 Lite 沙盒模式**：去除沙盒内浏览器与 VNC，`dist/game.js` 直接在用户浏览器端渲染运行，通过沙盒 `esbuild --watch` + SSE `/__dev/reload` 实现毫秒级实时热同步。
- **清晰的 5 分钟沙盒生命周期**：
  - 应用层 5 分钟存活期（底层 10 分钟安全兜底防丢数据）。
  - 双路自动续签：前端工作台每 60s 心跳续签 + Agent 每次工具调用自动续签。
  - 到期回收：先将工作区打包直传北京 OSS，校验成功后再 `kill` 释放沙盒；下次访问自动从北京 OSS 极速恢复。
- **官方原生 Pydantic AI 运行时**：直接采用 `VercelAIAdapter` (`manage_message_history='server'`) + `ModelMessagesTypeAdapter` + `pydantic-ai-harness` (`Coder`, `E2BSandbox`, `Skills`)，会话历史单表主键读取 `< 5ms`。
- **四大核心底座**：游戏项目创建（`1:N` 多会话）、SSE 流式对话、PostgreSQL 独立游戏库自动开通注入、阿里云 FC 3.0 自定义运行时一键发布（多版本保留、任意已发布版本秒级切换，含发布历史记录）。

## 本地开发启动

```bash
# 1. 启动本地 PostgreSQL 容器
make db-up

# 2. 安装前后端依赖
make install

# 3. 配置环境变量
cp .env.example .env

# 4. 分别启动后端 (:8000) 与前端 (:5173)
make dev-api
make dev-ui
```

## CI/CD 自动化流水线

- `.github/workflows/sandbox-image.yml`：构建公开 Lite 沙盒镜像推送到 Docker Hub，并自动构建更新阿里云北京区 Agent Sandbox 模板。
- `.github/workflows/deploy.yml`：构建公开 `api` 与 `web` 镜像推送到 Docker Hub，并通过 SSH 自动部署至腾讯云北京服务器。
