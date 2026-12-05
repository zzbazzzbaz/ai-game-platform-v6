from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, status

from app.deps import DeployServiceDep, require_game_owner
from app.schemas.deployment import DeploymentOut

router = APIRouter(
    prefix="/games/{game_id}/deployments",
    tags=["游戏发布"],
    dependencies=[Depends(require_game_owner)],
)


@router.get("", response_model=list[DeploymentOut])
async def list_deployments(
    game_id: uuid.UUID, deploy_service: DeployServiceDep
) -> list[DeploymentOut]:
    rows = await deploy_service.list_deployments(game_id)
    return [DeploymentOut.model_validate(r) for r in rows]


@router.post("", response_model=DeploymentOut, status_code=status.HTTP_202_ACCEPTED)
async def trigger_deployment(
    game_id: uuid.UUID, deploy_service: DeployServiceDep
) -> DeploymentOut:
    dep = await deploy_service.trigger_deploy(game_id)
    return DeploymentOut.model_validate(dep)


@router.post("/{deployment_id}/activate", response_model=DeploymentOut)
async def activate_deployment(
    game_id: uuid.UUID,
    deployment_id: uuid.UUID,
    deploy_service: DeployServiceDep,
) -> DeploymentOut:
    dep = await deploy_service.activate_deployment(game_id, deployment_id)
    return DeploymentOut.model_validate(dep)
