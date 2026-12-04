from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, StringConstraints

from app.constants import GAME_NAME_MAX_LENGTH, GAME_NAME_MIN_LENGTH


class GameCreate(BaseModel):
    name: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True,
            min_length=GAME_NAME_MIN_LENGTH,
            max_length=GAME_NAME_MAX_LENGTH,
        ),
    ]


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
