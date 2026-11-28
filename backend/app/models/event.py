"""Immutable Event row for A-15 and ADW-07 Block 5."""

import uuid
from datetime import datetime
from types import MappingProxyType

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    String,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

EVENT_TYPE_KINDS = MappingProxyType(
    {
        "task.created": "Task",
        "task.completed": "Task",
        "task.cancelled": "Task",
        "runtime_session.started": "RuntimeSession",
        "runtime_session.completed": "RuntimeSession",
        "runtime_session.failed": "RuntimeSession",
        "result.produced": "Result",
        "result.review_passed": "Result",
        "result.review_failed": "Result",
        "decision.approved": "Decision",
        "decision.rejected": "Decision",
        "decision.rework_requested": "Decision",
    }
)

EVENT_TYPE_CHECK = "event_type IN (" + ", ".join(repr(name) for name in EVENT_TYPE_KINDS) + ")"
SUBJECT_KIND_CHECK = "subject_kind IN ('Task', 'RuntimeSession', 'Result', 'Decision')"
TYPE_KIND_CHECK = (
    "(event_type, subject_kind) IN ("
    + ", ".join(f"({event_type!r}, {kind!r})" for event_type, kind in EVENT_TYPE_KINDS.items())
    + ")"
)


class Event(Base):
    __tablename__ = "events"
    __table_args__ = (
        CheckConstraint(EVENT_TYPE_CHECK, name="event_type_is_known"),
        CheckConstraint(SUBJECT_KIND_CHECK, name="subject_kind_is_known"),
        CheckConstraint(TYPE_KIND_CHECK, name="event_type_matches_subject_kind"),
        Index(
            "ix_events_workspace_task_time_sequence",
            "workspace_id",
            "task_id",
            "recorded_at",
            "sequence",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    sequence: Mapped[int] = mapped_column(BigInteger, Identity(always=True), unique=True)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workspaces.id"), index=True
    )
    event_type: Mapped[str] = mapped_column(String)
    task_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("tasks.id"))
    subject_kind: Mapped[str] = mapped_column(String)
    subject_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
