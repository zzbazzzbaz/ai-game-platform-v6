from __future__ import annotations

import logging
import uuid

import e2b

from app.config import settings
from app.constants import APP_TAG
from app.exceptions import SandboxInfraError

logger = logging.getLogger(__name__)

SANDBOX_CMD_DEFAULT_TIMEOUT_SECONDS = 120.0
SANDBOX_CMD_ERR_TAIL_CHARS = 1500


class SandboxClient:
    """阿里云北京 Agent Sandbox (E2B 兼容协议) 底层驱动。"""

    def __init__(self) -> None:
        self.template = settings.e2b_template
        self.platform_timeout = settings.sandbox_platform_timeout_seconds
        self.workspace_dir = settings.sandbox_workspace_dir
        self.e2b = e2b.E2B(
            api_key=settings.e2b_api_key,
            api_url=settings.e2b_api_url,
            domain=settings.e2b_domain,
        )

    async def create(self, game_id: uuid.UUID) -> e2b.AsyncSandbox:
        try:
            return await self.e2b.AsyncSandbox.create(
                template=self.template,
                timeout=self.platform_timeout,
                metadata={"app": APP_TAG, "game_id": str(game_id)},
            )
        except Exception as err:
            raise SandboxInfraError(f"创建沙盒失败: {err}") from err

    async def connect(self, sandbox_id: str) -> e2b.AsyncSandbox:
        """连接已有沙盒并顺带刷新底层平台安全超时（默认 600s）。"""
        return await self.e2b.AsyncSandbox.connect(sandbox_id, timeout=self.platform_timeout)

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
        self,
        sandbox: e2b.AsyncSandbox,
        command: str,
        *,
        timeout: float = SANDBOX_CMD_DEFAULT_TIMEOUT_SECONDS,
    ) -> str:
        try:
            res = await sandbox.commands.run(command, timeout=timeout)
        except Exception as err:
            raise SandboxInfraError(f"沙盒执行命令异常: {err}") from err
        if res.exit_code != 0:
            combined = f"{res.stdout or ''}{res.stderr or ''}"
            raise SandboxInfraError(
                f"沙盒命令退出码 {res.exit_code}: {combined[-SANDBOX_CMD_ERR_TAIL_CHARS:]}"
            )
        return res.stdout or ""

    async def read_file_bytes(
        self,
        sandbox: e2b.AsyncSandbox,
        path: str,
        *,
        timeout: float = SANDBOX_CMD_DEFAULT_TIMEOUT_SECONDS,
    ) -> bytes:
        """从沙盒直接读取二进制文件内容（避免经过 stdout/base64 通道）。"""
        try:
            data = await sandbox.files.read(path, format="bytes", request_timeout=timeout)
            return bytes(data)
        except Exception as err:
            raise SandboxInfraError(f"读取沙盒文件失败 ({path}): {err}") from err

    def preview_url(self, sandbox: e2b.AsyncSandbox) -> str:
        return f"/sandbox/{sandbox.sandbox_id}/?dev=1"
