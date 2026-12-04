from __future__ import annotations

import uuid

from fastapi import APIRouter, status

from app.deps import CurrentUser, GameServiceDep
from app.schemas.game import (
    DatabaseUrlOut,
    GameCreate,
    GameOut,
    SandboxHeartbeatOut,
    SandboxOpenOut,
)

router = APIRouter(prefix="/games", tags=["游戏项目"])


@router.get("", response_model=list[GameOut])
async def list_games(user: CurrentUser, game_service: GameServiceDep) -> list[GameOut]:
    return await game_service.list_games(user.id)


@router.post("", response_model=GameOut, status_code=status.HTTP_201_CREATED)
async def create_game(
    payload: GameCreate, user: CurrentUser, game_service: GameServiceDep
) -> GameOut:
    return await game_service.create_game(user.id, payload.name)


@router.get("/{game_id}", response_model=GameOut)
async def get_game(
    game_id: uuid.UUID, user: CurrentUser, game_service: GameServiceDep
) -> GameOut:
    return await game_service.get_game(game_id, user.id)


@router.delete("/{game_id}")
async def delete_game(
    game_id: uuid.UUID, user: CurrentUser, game_service: GameServiceDep
) -> dict[str, bool]:
    await game_service.delete_game(game_id, user.id)
    return {"ok": True}


@router.post("/{game_id}/open", response_model=SandboxOpenOut)
async def open_game_sandbox(
    game_id: uuid.UUID, user: CurrentUser, game_service: GameServiceDep
) -> SandboxOpenOut:
    return await game_service.open_sandbox(game_id, user.id)


@router.post("/{game_id}/heartbeat", response_model=SandboxHeartbeatOut)
async def heartbeat_sandbox(
    game_id: uuid.UUID, user: CurrentUser, game_service: GameServiceDep
) -> SandboxHeartbeatOut:
    return await game_service.heartbeat_sandbox(game_id, user.id)


@router.post("/{game_id}/database", response_model=DatabaseUrlOut)
async def get_or_provision_database(
    game_id: uuid.UUID, user: CurrentUser, game_service: GameServiceDep
) -> DatabaseUrlOut:
    return await game_service.provision_database(game_id, user.id)
