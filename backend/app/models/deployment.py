from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from app.constants import DEPLOYMENT_STATUS_MAX_LENGTH
from app.models.base import Base


class DeploymentStatus(StrEnum):
    DEPLOYING = "deploying"
    DEPLOYED = "deployed"
    FAILED = "failed"


class Deployment(Base):
    __tablename__ = "deployments"
    __table_args__ = (UniqueConstraint("game_id", "seq", name="uq_deployments_game_seq"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    game_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("games.id", ondelete="CASCADE"), index=True, nullable=False
    )
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(
        String(DEPLOYMENT_STATUS_MAX_LENGTH), nullable=False, default=DeploymentStatus.DEPLOYING
    )
    url: Mapped[str | None] = mapped_column(Text, nullable=True)
    archive_key: Mapped[str | None] = mapped_column(Text, nullable=True)
    fc_version: Mapped[str | None] = mapped_column(Text, nullable=True)
    runtime_host: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
