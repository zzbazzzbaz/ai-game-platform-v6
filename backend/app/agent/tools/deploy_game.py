from __future__ import annotations

from pydantic_ai import RunContext

from app.agent.context import AgentDeps
from app.exceptions import DeployBusyError


async def deploy_game(ctx: RunContext[AgentDeps]) -> str:
    """将当前游戏工作区编译、执行数据库迁移并打包发布到阿里云函数计算 FC 3.0 线上运行时。"""
    try:
        dep = await ctx.deps.deploy_service.trigger_deploy(
            ctx.deps.game_id, precheck_build=True
        )
    except DeployBusyError as err:
        return str(err)

    return (
        f"已通过构建与迁移校验并提交 FC 3.0 异步发布任务（版本号: v{dep.seq}，状态: {dep.status}）。"
    )
