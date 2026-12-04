from __future__ import annotations

import uuid

from fastapi import APIRouter, status

from app.deps import CurrentUser, DeployServiceDep
from app.schemas.deployment import DeploymentOut

router = APIRouter(prefix="/games/{game_id}/deployments", tags=["CloudBase 部署"])


@router.get("", response_model=list[DeploymentOut])
async def list_deployments(
    game_id: uuid.UUID, user: CurrentUser, deploy_service: DeployServiceDep
) -> list[DeploymentOut]:
    return await deploy_service.list_user_deployments(game_id, user.id)


@router.post("", response_model=DeploymentOut, status_code=status.HTTP_202_ACCEPTED)
async def trigger_deployment(
    game_id: uuid.UUID, user: CurrentUser, deploy_service: DeployServiceDep
) -> DeploymentOut:
    return await deploy_service.trigger_user_deploy(game_id, user.id)
