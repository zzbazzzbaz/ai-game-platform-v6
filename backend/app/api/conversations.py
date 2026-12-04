from __future__ import annotations

import uuid

from fastapi import APIRouter, status

from app.deps import ConversationServiceDep, CurrentUser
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
    game_id: uuid.UUID, user: CurrentUser, conversation_service: ConversationServiceDep
) -> list[ConversationSummaryOut]:
    return await conversation_service.list_conversations(game_id, user.id)


@router.post(
    "/games/{game_id}/conversations",
    response_model=ConversationSummaryOut,
    status_code=status.HTTP_201_CREATED,
)
async def create_game_conversation(
    game_id: uuid.UUID,
    payload: ConversationCreate,
    user: CurrentUser,
    conversation_service: ConversationServiceDep,
) -> ConversationSummaryOut:
    return await conversation_service.create_conversation(game_id, user.id, payload.title)


@router.get(
    "/conversations/{conversation_id}",
    response_model=ConversationDetailOut,
)
async def get_conversation_detail(
    conversation_id: uuid.UUID,
    user: CurrentUser,
    conversation_service: ConversationServiceDep,
) -> ConversationDetailOut:
    return await conversation_service.get_conversation_detail(conversation_id, user.id)


@router.delete("/conversations/{conversation_id}")
async def delete_conversation(
    conversation_id: uuid.UUID,
    user: CurrentUser,
    conversation_service: ConversationServiceDep,
) -> dict[str, bool]:
    await conversation_service.delete_conversation(conversation_id, user.id)
    return {"ok": True}
