from __future__ import annotations

from fastapi import APIRouter, Request
from starlette.responses import RedirectResponse, Response

from app.deps import SandboxProxyServiceDep

router = APIRouter(tags=["沙盒同源预览代理"])


@router.api_route("/sandbox/{sandbox_id}", methods=["GET", "HEAD"])
async def redirect_sandbox_slash(
    sandbox_id: str,
    request: Request,
    sandbox_proxy_service: SandboxProxyServiceDep,
) -> RedirectResponse:
    url = sandbox_proxy_service.build_slash_redirect_url(sandbox_id, request.url.query)
    return RedirectResponse(url=url, status_code=307)


@router.api_route(
    "/sandbox/{sandbox_id}/{path:path}",
    methods=["GET", "POST", "PUT", "DELETE", "PATCH", "OPTIONS", "HEAD"],
)
async def proxy_sandbox(
    sandbox_id: str,
    path: str,
    request: Request,
    sandbox_proxy_service: SandboxProxyServiceDep,
) -> Response:
    return await sandbox_proxy_service.proxy_request(
        sandbox_id,
        path,
        method=request.method,
        query=request.url.query,
        headers=request.headers,
        body=await request.body(),
    )
