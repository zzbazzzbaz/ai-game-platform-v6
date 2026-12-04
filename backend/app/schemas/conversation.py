from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from app.constants import (
    CONVERSATION_TITLE_MAX_LENGTH,
    CONVERSATION_TITLE_MIN_LENGTH,
    NEW_CONVERSATION_TITLE,
)


class ConversationCreate(BaseModel):
    title: str = Field(
        default=NEW_CONVERSATION_TITLE,
        min_length=CONVERSATION_TITLE_MIN_LENGTH,
        max_length=CONVERSATION_TITLE_MAX_LENGTH,
    )


class ConversationSummaryOut(BaseModel):
    id: uuid.UUID
    game_id: uuid.UUID
    title: str
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class ConversationDetailOut(BaseModel):
    id: uuid.UUID
    game_id: uuid.UUID
    title: str
    messages: list[dict[str, Any]]
    is_running: bool = False
    created_at: datetime
    updated_at: datetime
