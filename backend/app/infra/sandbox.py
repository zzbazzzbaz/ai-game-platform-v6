from __future__ import annotations

import logging
import uuid

import e2b

from app.config import settings

logger = logging.getLogger(__name__)

APP_TAG = "ai-game-platform-v6"


class SandboxInfraError(RuntimeError):
    """底层沙盒连接或命令执行异常。"""


class SandboxClient:
    """阿里云北京 Agent Sandbox (E2B 兼容协议) 底层驱动。"""

    def __init__(self) -> None:
        self.e2b = e2b.E2B(
            api_key=settings.e2b_api_key,
            api_url=settings.e2b_api_url,
            domain=settings.e2b_domain,
        )

    async def create(self, game_id: uuid.UUID) -> e2b.AsyncSandbox:
        try:
            return await self.e2b.AsyncSandbox.create(
                template=settings.e2b_template,
                timeout=settings.sandbox_platform_timeout_seconds,
                metadata={"app": APP_TAG, "game_id": str(game_id)},
            )
        except Exception as err:
            raise SandboxInfraError(f"创建沙盒失败: {err}") from err

    async def connect(self, sandbox_id: str) -> e2b.AsyncSandbox:
        """连接已有沙盒并顺带刷新底层平台安全超时（默认 600s）。"""
        return await self.e2b.AsyncSandbox.connect(
            sandbox_id, timeout=settings.sandbox_platform_timeout_seconds
        )

    async def kill(self, sandbox_id: str) -> None:
        try:
            await self.e2b.AsyncSandbox.kill(sandbox_id)
        except e2b.SandboxNotFoundException:
            return
        except Exception as err:
            if "STOPPED" in str(err) or "not found" in str(err).lower():
                return
            logger.warning("销毁沙盒 %s 时出现非致命异常: %s", sandbox_id, err)

    async def run_cmd(
        self, sandbox: e2b.AsyncSandbox, command: str, *, timeout: float = 120.0
    ) -> str:
        try:
            res = await sandbox.commands.run(command, timeout=timeout)
        except Exception as err:
            raise SandboxInfraError(f"沙盒执行命令异常: {err}") from err
        out = f"{res.stdout or ''}{res.stderr or ''}"
        if res.exit_code != 0:
            raise SandboxInfraError(f"沙盒命令退出码 {res.exit_code}: {out[-1500:]}")
        return out

    def preview_url(self, sandbox: e2b.AsyncSandbox) -> str:
        host = sandbox.get_host(settings.sandbox_game_port)
        base = host if host.startswith("http") else f"https://{host}"
        return f"{base.rstrip('/')}/?dev=1"
