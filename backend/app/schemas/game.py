from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, Field


class GameCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)


class GameOut(BaseModel):
    id: uuid.UUID
    name: str
    sandbox_id: str | None
    sandbox_expires_at: datetime | None
    has_snapshot: bool
    db_url: str | None
    public_url: str | None
    default_conversation_id: uuid.UUID | None = None
    created_at: datetime
    updated_at: datetime


class SandboxOpenOut(BaseModel):
    sandbox_id: str
    preview_url: str
    expires_at: datetime


class SandboxHeartbeatOut(BaseModel):
    active: bool
    sandbox_id: str | None
    expires_at: datetime | None


class DatabaseUrlOut(BaseModel):
    game_id: uuid.UUID
    db_url: str
