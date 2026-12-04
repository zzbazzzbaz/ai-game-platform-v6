from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, status

from app.deps import (
    CurrentUser,
    GameDbServiceDep,
    GameServiceDep,
    SandboxManagerDep,
    require_game_owner,
)
from app.schemas.game import (
    DatabaseUrlOut,
    GameCreate,
    GameOut,
    SandboxHeartbeatOut,
    SandboxOpenOut,
)
from app.services.game_service import GameSummary

router = APIRouter(prefix="/games", tags=["游戏项目"])


def _to_game_out(summary: GameSummary) -> GameOut:
    game = summary.game
    return GameOut(
        id=game.id,
        name=game.name,
        sandbox_id=game.sandbox_id,
        sandbox_expires_at=game.sandbox_expires_at,
        has_snapshot=bool(game.snapshot_key),
        db_url=game.db_url,
        public_url=game.public_url,
        default_conversation_id=summary.default_conversation_id,
        created_at=game.created_at,
        updated_at=game.updated_at,
    )


@router.get("", response_model=list[GameOut])
async def list_games(user: CurrentUser, game_service: GameServiceDep) -> list[GameOut]:
    summaries = await game_service.list_games(user.id)
    return [_to_game_out(s) for s in summaries]


@router.post("", response_model=GameOut, status_code=status.HTTP_201_CREATED)
async def create_game(
    payload: GameCreate, user: CurrentUser, game_service: GameServiceDep
) -> GameOut:
    return _to_game_out(await game_service.create_game(user.id, payload.name))


@router.get("/{game_id}", response_model=GameOut)
async def get_game(
    game_id: uuid.UUID, user: CurrentUser, game_service: GameServiceDep
) -> GameOut:
    return _to_game_out(await game_service.get_game(game_id, user.id))


@router.delete("/{game_id}", dependencies=[Depends(require_game_owner)])
async def delete_game(
    game_id: uuid.UUID, game_service: GameServiceDep
) -> dict[str, bool]:
    await game_service.delete_game(game_id)
    return {"ok": True}


@router.post(
    "/{game_id}/open",
    response_model=SandboxOpenOut,
    dependencies=[Depends(require_game_owner)],
)
async def open_game_sandbox(
    game_id: uuid.UUID, sandbox_manager: SandboxManagerDep
) -> SandboxOpenOut:
    info = await sandbox_manager.ensure(game_id)
    return SandboxOpenOut(
        sandbox_id=info.sandbox_id,
        preview_url=info.preview_url,
        expires_at=info.expires_at,
    )


@router.post(
    "/{game_id}/heartbeat",
    response_model=SandboxHeartbeatOut,
    dependencies=[Depends(require_game_owner)],
)
async def heartbeat_sandbox(
    game_id: uuid.UUID, sandbox_manager: SandboxManagerDep
) -> SandboxHeartbeatOut:
    res = await sandbox_manager.renew(game_id)
    return SandboxHeartbeatOut(
        active=res.active,
        sandbox_id=res.sandbox_id,
        expires_at=res.expires_at,
    )


@router.post(
    "/{game_id}/database",
    response_model=DatabaseUrlOut,
    dependencies=[Depends(require_game_owner)],
)
async def get_or_provision_database(
    game_id: uuid.UUID, game_db_service: GameDbServiceDep
) -> DatabaseUrlOut:
    db_url = await game_db_service.ensure_database_url(game_id)
    return DatabaseUrlOut(game_id=game_id, db_url=db_url)
