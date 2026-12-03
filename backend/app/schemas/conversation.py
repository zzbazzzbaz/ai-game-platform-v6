from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class ConversationCreate(BaseModel):
    title: str = Field(default="新会话", min_length=1, max_length=100)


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
