from __future__ import annotations

import uuid

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import func, select

from app.api.games import get_owned_game
from app.deps import CurrentUser, DbSession, SandboxManagerDep
from app.models.conversation import Conversation
from app.schemas.conversation import (
    ConversationCreate,
    ConversationDetailOut,
    ConversationSummaryOut,
)

router = APIRouter(tags=["会话管理"])


@router.get(
    "/games/{game_id}/conversations",
    response_model=list[ConversationSummaryOut],
)
async def list_game_conversations(
    game_id: uuid.UUID, user: CurrentUser, db: DbSession
) -> list[ConversationSummaryOut]:
    await get_owned_game(db, game_id, user.id)
    rows = (
        await db.execute(
            select(
                Conversation.id,
                Conversation.game_id,
                Conversation.title,
                Conversation.created_at,
                Conversation.updated_at,
            )
            .where(Conversation.game_id == game_id)
            .order_by(Conversation.updated_at.desc())
        )
    ).all()
    return [
        ConversationSummaryOut(
            id=r.id,
            game_id=r.game_id,
            title=r.title,
            created_at=r.created_at,
            updated_at=r.updated_at,
        )
        for r in rows
    ]


@router.post(
    "/games/{game_id}/conversations",
    response_model=ConversationSummaryOut,
    status_code=status.HTTP_201_CREATED,
)
async def create_game_conversation(
    game_id: uuid.UUID,
    payload: ConversationCreate,
    user: CurrentUser,
    db: DbSession,
) -> ConversationSummaryOut:
    await get_owned_game(db, game_id, user.id)
    conv = Conversation(game_id=game_id, user_id=user.id, title=payload.title.strip())
    db.add(conv)
    await db.commit()
    await db.refresh(conv)
    return ConversationSummaryOut.model_validate(conv)


@router.get(
    "/conversations/{conversation_id}",
    response_model=ConversationDetailOut,
)
async def get_conversation_detail(
    conversation_id: uuid.UUID,
    user: CurrentUser,
    db: DbSession,
    sandbox_manager: SandboxManagerDep,
) -> ConversationDetailOut:
    conv = await db.get(Conversation, conversation_id)
    if conv is None or conv.user_id != user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="会话不存在")
    return ConversationDetailOut(
        id=conv.id,
        game_id=conv.game_id,
        title=conv.title,
        messages=conv.ui_messages or [],
        is_running=sandbox_manager.is_run_active(conv.game_id),
        created_at=conv.created_at,
        updated_at=conv.updated_at,
    )


@router.delete("/conversations/{conversation_id}")
async def delete_conversation(
    conversation_id: uuid.UUID,
    user: CurrentUser,
    db: DbSession,
) -> dict[str, bool]:
    conv = await db.get(Conversation, conversation_id)
    if conv is None or conv.user_id != user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="会话不存在")
    count = await db.scalar(
        select(func.count()).select_from(Conversation).where(Conversation.game_id == conv.game_id)
    )
    if (count or 0) <= 1:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="至少保留一个会话"
        )
    await db.delete(conv)
    await db.commit()
    return {"ok": True}
