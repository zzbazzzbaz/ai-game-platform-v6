from __future__ import annotations

import uuid

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.deps import CurrentUser, DbSession, GameDbServiceDep, SandboxManagerDep
from app.infra.sandbox import SandboxInfraError
from app.models.conversation import Conversation
from app.models.game import Game
from app.schemas.game import (
    DatabaseUrlOut,
    GameCreate,
    GameOut,
    SandboxHeartbeatOut,
    SandboxOpenOut,
)

router = APIRouter(prefix="/games", tags=["游戏项目"])


async def get_owned_game(db: AsyncSession, game_id: uuid.UUID, user_id: uuid.UUID) -> Game:
    game = await db.get(Game, game_id)
    if game is None or game.user_id != user_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="游戏项目不存在")
    return game


async def _to_game_out(db: AsyncSession, game: Game) -> GameOut:
    latest_conv_id = await db.scalar(
        select(Conversation.id)
        .where(Conversation.game_id == game.id)
        .order_by(Conversation.updated_at.desc())
        .limit(1)
    )
    return GameOut(
        id=game.id,
        name=game.name,
        sandbox_id=game.sandbox_id,
        sandbox_expires_at=game.sandbox_expires_at,
        has_snapshot=bool(game.snapshot_key),
        db_url=game.db_url,
        public_url=game.public_url,
        default_conversation_id=latest_conv_id,
        created_at=game.created_at,
        updated_at=game.updated_at,
    )


@router.get("", response_model=list[GameOut])
async def list_games(user: CurrentUser, db: DbSession) -> list[GameOut]:
    games = (
        await db.scalars(
            select(Game).where(Game.user_id == user.id).order_by(Game.updated_at.desc())
        )
    ).all()
    return [await _to_game_out(db, g) for g in games]


@router.post("", response_model=GameOut, status_code=status.HTTP_201_CREATED)
async def create_game(payload: GameCreate, user: CurrentUser, db: DbSession) -> GameOut:
    game = Game(user_id=user.id, name=payload.name.strip())
    db.add(game)
    await db.flush()

    conv = Conversation(game_id=game.id, user_id=user.id, title="初始会话")
    db.add(conv)
    await db.commit()
    await db.refresh(game)
    return await _to_game_out(db, game)


@router.get("/{game_id}", response_model=GameOut)
async def get_game(game_id: uuid.UUID, user: CurrentUser, db: DbSession) -> GameOut:
    game = await get_owned_game(db, game_id, user.id)
    return await _to_game_out(db, game)


@router.delete("/{game_id}")
async def delete_game(
    game_id: uuid.UUID,
    user: CurrentUser,
    db: DbSession,
    sandbox_manager: SandboxManagerDep,
) -> dict[str, bool]:
    game = await get_owned_game(db, game_id, user.id)
    await sandbox_manager.cleanup_game(game.id, game.sandbox_id)
    await db.delete(game)
    await db.commit()
    return {"ok": True}


@router.post("/{game_id}/open", response_model=SandboxOpenOut)
async def open_game_sandbox(
    game_id: uuid.UUID,
    user: CurrentUser,
    db: DbSession,
    sandbox_manager: SandboxManagerDep,
) -> SandboxOpenOut:
    await get_owned_game(db, game_id, user.id)
    try:
        info = await sandbox_manager.ensure(game_id)
    except SandboxInfraError as err:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(err)
        ) from err
    return SandboxOpenOut(
        sandbox_id=info.sandbox_id,
        preview_url=info.preview_url,
        expires_at=info.expires_at,
    )


@router.post("/{game_id}/heartbeat", response_model=SandboxHeartbeatOut)
async def heartbeat_sandbox(
    game_id: uuid.UUID,
    user: CurrentUser,
    db: DbSession,
    sandbox_manager: SandboxManagerDep,
) -> SandboxHeartbeatOut:
    await get_owned_game(db, game_id, user.id)
    sandbox_id, expires_at = await sandbox_manager.renew(game_id)
    return SandboxHeartbeatOut(
        active=sandbox_id is not None,
        sandbox_id=sandbox_id,
        expires_at=expires_at,
    )


@router.post("/{game_id}/database", response_model=DatabaseUrlOut)
async def get_or_provision_database(
    game_id: uuid.UUID,
    user: CurrentUser,
    db: DbSession,
    game_db_service: GameDbServiceDep,
) -> DatabaseUrlOut:
    await get_owned_game(db, game_id, user.id)
    try:
        db_url = await game_db_service.ensure_database_url(game_id)
    except Exception as err:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY, detail=f"数据库开通失败: {err}"
        ) from err
    return DatabaseUrlOut(game_id=game_id, db_url=db_url)
