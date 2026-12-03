from __future__ import annotations

import shlex

from pydantic_ai import RunContext

from app.agent.context import AgentDeps
from app.config import settings
from app.services.deploy_service import DeployBusyError


async def deploy_cloudbase(ctx: RunContext[AgentDeps]) -> str:
    """将当前游戏工作区编译校验后打包发布到腾讯云 CloudBase 云托管。"""
    # 先在沙盒内执行一次构建校验，确保编译错误能被 Agent 当场发现并修复
    info = await ctx.deps.sandbox_manager.ensure(ctx.deps.game_id)
    sandbox = await ctx.deps.sandbox_manager.sandbox_client.connect(info.sandbox_id)
    work_dir = shlex.quote(settings.sandbox_workspace_dir)
    await ctx.deps.sandbox_manager.sandbox_client.run_cmd(
        sandbox, f"cd {work_dir} && npm run build", timeout=120
    )

    try:
        dep = await ctx.deps.deploy_service.trigger_deploy(ctx.deps.game_id, wait=False)
    except DeployBusyError as err:
        return str(err)

    return (
        f"已通过构建校验并提交 CloudBase 云托管异步部署任务（版本号: v{dep.seq}，状态: {dep.status}）。"
        f"容器镜像构建与冷启动约需 2~3 分钟，用户可在右侧工具栏实时查看部署进度与最终公网访问链接。"
    )
