"""A-16 foundation and A-24 lifecycle state for the no-call start."""

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

VALID_DISPOSITION = (
    "(disposition IS NULL AND phase IS DISTINCT FROM 'concluded') OR "
    "(phase IS NOT NULL AND phase = 'concluded' AND disposition IS NOT NULL "
    "AND disposition IN ('completed', 'failed'))"
)


class RuntimeSession(Base):
    __tablename__ = "runtime_sessions"
    __table_args__ = (
        UniqueConstraint("id", "workspace_id", name="uq_runtime_sessions_id_workspace_id"),
        CheckConstraint(VALID_DISPOSITION, name="valid_disposition"),
        CheckConstraint(
            "(phase IS NULL AND state_version IS NULL) OR "
            "(phase IS NOT NULL AND phase IN ('running', 'concluded') "
            "AND state_version IS NOT NULL AND state_version > 0)",
            name="valid_lifecycle",
        ),
        CheckConstraint("phase <> 'running' OR task_id IS NOT NULL", name="running_task"),
        Index(
            "uq_runtime_sessions_running_task",
            "task_id",
            unique=True,
            postgresql_where=text("phase = 'running'"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workspaces.id"), nullable=False, index=True
    )
    task_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("tasks.id"))
    agent_definition_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("agent_definitions.id")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    phase: Mapped[str | None] = mapped_column(String(16))
    state_version: Mapped[int | None] = mapped_column(Integer)
    disposition: Mapped[str | None] = mapped_column(String(16))
