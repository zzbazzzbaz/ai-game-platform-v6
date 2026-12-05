from __future__ import annotations


class AppError(Exception):
    status_code: int = 500

    def __init__(self, message: str, *, status_code: int | None = None) -> None:
        super().__init__(message)
        if status_code is not None:
            self.status_code = status_code


class BadRequestError(AppError):
    status_code = 400


class UnauthorizedError(AppError):
    status_code = 401


class NotFoundError(AppError):
    status_code = 404


class ConflictError(AppError):
    status_code = 409


class UnprocessableError(AppError):
    status_code = 422


class BadGatewayError(AppError):
    status_code = 502


class ServiceUnavailableError(AppError):
    status_code = 503


class DeployBusyError(ConflictError):
    pass


class SandboxInfraError(ServiceUnavailableError):
    pass


class RuntimeDeployError(BadGatewayError):
    pass


class GameDbProvisionError(BadGatewayError):
    pass
