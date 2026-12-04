from __future__ import annotations

import uuid

from fastapi import APIRouter, Request
from starlette.responses import Response

from app.deps import ChatServiceDep, CurrentUser

router = APIRouter(tags=["流式对话"])


@router.post("/chat")
async def chat(request: Request, user: CurrentUser, chat_service: ChatServiceDep) -> Response:
    return await chat_service.stream_chat(
        await request.body(),
        accept=request.headers.get("accept"),
        user_id=user.id,
    )


@router.post("/conversations/{conversation_id}/cancel")
async def cancel_chat(
    conversation_id: uuid.UUID, user: CurrentUser, chat_service: ChatServiceDep
) -> dict[str, bool]:
    cancelled = await chat_service.cancel_chat(conversation_id, user.id)
    return {"cancelled": cancelled}
