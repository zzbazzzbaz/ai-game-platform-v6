from __future__ import annotations


class AppError(Exception):
    """领域层基础异常，由全局异常处理器映射为标准 HTTP 响应。"""

    status_code: int = 500

    def __init__(self, message: str, *, status_code: int | None = None) -> None:
        super().__init__(message)
        if status_code is not None:
            self.status_code = status_code


class BadRequestError(AppError):
    """请求参数或业务前置校验失败（400）。"""

    status_code = 400


class UnauthorizedError(AppError):
    """未登录、会话失效或凭证错误（401）。"""

    status_code = 401


class NotFoundError(AppError):
    """目标资源不存在或无权访问（404）。"""

    status_code = 404


class ConflictError(AppError):
    """资源状态冲突或并发任务正在进行（409）。"""

    status_code = 409


class UnprocessableError(AppError):
    """协议解析或数据校验失败（422）。"""

    status_code = 422


class BadGatewayError(AppError):
    """上游外部服务调用失败（502）。"""

    status_code = 502


class ServiceUnavailableError(AppError):
    """底层依赖服务暂不可用（503）。"""

    status_code = 503


class DeployBusyError(ConflictError):
    """该游戏当前已有正在进行的部署任务。"""


class SandboxInfraError(ServiceUnavailableError):
    """底层沙盒连接或命令执行异常。"""


class CloudBaseError(BadGatewayError):
    """CloudBase 构建或云托管发布异常。"""


class GameDbProvisionError(BadGatewayError):
    """游戏专属数据库开通失败。"""
