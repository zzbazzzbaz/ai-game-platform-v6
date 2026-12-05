from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel

from app.models.deployment import DeploymentStatus


class DeploymentOut(BaseModel):
    id: uuid.UUID
    game_id: uuid.UUID
    seq: int
    status: DeploymentStatus | str
    url: str | None
    fc_version: str | None = None
    is_active: bool = False
    error_message: str | None
    created_at: datetime
    finished_at: datetime | None

    model_config = {"from_attributes": True}
