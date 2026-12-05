from __future__ import annotations

from fastapi import APIRouter, Query
from starlette.responses import Response

from app.deps import DeployServiceDep

router = APIRouter(
    prefix="/internal/play",
    tags=["内部网关解析"],
    include_in_schema=False,
)


@router.get("/resolve")
async def resolve_play_upstream(
    deploy_service: DeployServiceDep,
    sid: str = Query(default=""),
) -> Response:
    host = await deploy_service.resolve_runtime_host(sid)
    if not host:
        return Response(status_code=403)
    return Response(status_code=200, headers={"X-Fc-Host": host})
