from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, status

from app.deps import ConversationServiceDep, CurrentUser, require_game_owner
from app.schemas.conversation import (
    ConversationCreate,
    ConversationDetailOut,
    ConversationSummaryOut,
)

router = APIRouter(tags=["会话管理"])


@router.get(
    "/games/{game_id}/conversations",
    response_model=list[ConversationSummaryOut],
    dependencies=[Depends(require_game_owner)],
)
async def list_game_conversations(
    game_id: uuid.UUID, conversation_service: ConversationServiceDep
) -> list[ConversationSummaryOut]:
    rows = await conversation_service.list_conversations(game_id)
    return [ConversationSummaryOut.model_validate(r) for r in rows]


@router.post(
    "/games/{game_id}/conversations",
    response_model=ConversationSummaryOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_game_owner)],
)
async def create_game_conversation(
    game_id: uuid.UUID,
    payload: ConversationCreate,
    user: CurrentUser,
    conversation_service: ConversationServiceDep,
) -> ConversationSummaryOut:
    conv = await conversation_service.create_conversation(game_id, user.id, payload.title)
    return ConversationSummaryOut.model_validate(conv)


@router.get(
    "/conversations/{conversation_id}",
    response_model=ConversationDetailOut,
)
async def get_conversation_detail(
    conversation_id: uuid.UUID,
    user: CurrentUser,
    conversation_service: ConversationServiceDep,
) -> ConversationDetailOut:
    conv = await conversation_service.get_owned_conversation(conversation_id, user.id)
    return ConversationDetailOut(
        id=conv.id,
        game_id=conv.game_id,
        title=conv.title,
        messages=conv.ui_messages or [],
        is_running=await conversation_service.is_game_running(conv.game_id),
        created_at=conv.created_at,
        updated_at=conv.updated_at,
    )


@router.delete("/conversations/{conversation_id}")
async def delete_conversation(
    conversation_id: uuid.UUID,
    user: CurrentUser,
    conversation_service: ConversationServiceDep,
) -> dict[str, bool]:
    await conversation_service.delete_conversation(conversation_id, user.id)
    return {"ok": True}
