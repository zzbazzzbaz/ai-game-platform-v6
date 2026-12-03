from __future__ import annotations

import uuid

from fastapi import APIRouter, HTTPException, status

from app.api.games import get_owned_game
from app.deps import CurrentUser, DbSession, DeployServiceDep
from app.schemas.deployment import DeploymentOut
from app.services.deploy_service import DeployBusyError

router = APIRouter(prefix="/games/{game_id}/deployments", tags=["CloudBase 部署"])


@router.get("", response_model=list[DeploymentOut])
async def list_deployments(
    game_id: uuid.UUID,
    user: CurrentUser,
    db: DbSession,
    deploy_service: DeployServiceDep,
) -> list[DeploymentOut]:
    await get_owned_game(db, game_id, user.id)
    rows = await deploy_service.list_deployments(game_id)
    return [DeploymentOut.model_validate(r) for r in rows]


@router.post("", response_model=DeploymentOut, status_code=status.HTTP_202_ACCEPTED)
async def trigger_deployment(
    game_id: uuid.UUID,
    user: CurrentUser,
    db: DbSession,
    deploy_service: DeployServiceDep,
) -> DeploymentOut:
    await get_owned_game(db, game_id, user.id)
    try:
        dep = await deploy_service.trigger_deploy(game_id, wait=False)
    except DeployBusyError as err:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(err)) from err
    return DeploymentOut.model_validate(dep)
