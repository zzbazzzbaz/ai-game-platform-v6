from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel


class DeploymentOut(BaseModel):
    id: uuid.UUID
    game_id: uuid.UUID
    seq: int
    status: str
    url: str | None
    error_message: str | None
    created_at: datetime
    finished_at: datetime | None

    model_config = {"from_attributes": True}
