"""Immutable significant transition and successful idempotency fact for A-24."""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

START_KEY_CONSTRAINT = "uq_runtime_start_idempotency_scope_key"
START_ATTEMPT_SEQUENCE_UNIQUE = "uq_start_task_attempt_seq"
START_CONTRACT = "runtime_session.start/v1"


class RuntimeStartTransition(Base):
    __tablename__ = "runtime_start_transitions"
    __table_args__ = (
        CheckConstraint("(task_id IS NULL) = (task_attempt_seq IS NULL)", name="task_attempt_pair"),
        CheckConstraint("task_attempt_seq >= 1", name="task_attempt_positive"),
        UniqueConstraint("task_id", "task_attempt_seq", name=START_ATTEMPT_SEQUENCE_UNIQUE),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    workspace_id: Mapped[UUID] = mapped_column(ForeignKey("workspaces.id"), index=True)
    session_id: Mapped[UUID] = mapped_column(ForeignKey("runtime_sessions.id"), unique=True)
    package_id: Mapped[UUID] = mapped_column(ForeignKey("context_packages.id"), unique=True)
    task_id: Mapped[UUID | None] = mapped_column()
    task_attempt_seq: Mapped[int | None] = mapped_column(BigInteger)
    from_phase: Mapped[str | None] = mapped_column(String(16))
    to_phase: Mapped[str] = mapped_column(String(16))
    disposition: Mapped[str | None] = mapped_column(String(16))
    reason: Mapped[str] = mapped_column(String(40))
    request_id: Mapped[str] = mapped_column(String(128))
    authority_basis: Mapped[str] = mapped_column(String(40))
    requester_id: Mapped[UUID] = mapped_column()
    effective_actor_id: Mapped[UUID] = mapped_column()
    state_version: Mapped[int] = mapped_column(Integer)
    e1_pin: Mapped[dict[str, object]] = mapped_column(JSONB)
    projection_definition: Mapped[dict[str, object] | None] = mapped_column(
        JSONB(none_as_null=True)
    )
    projection_sha256: Mapped[str | None] = mapped_column(String(64))
    dispatch_invocation_id: Mapped[UUID | None] = mapped_column()


class RuntimeStartIdempotency(Base):
    __tablename__ = "runtime_start_idempotency"
    __table_args__ = (
        UniqueConstraint("workspace_id", "requester_id", "request_key", name=START_KEY_CONSTRAINT),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    workspace_id: Mapped[UUID] = mapped_column(ForeignKey("workspaces.id"), index=True)
    requester_id: Mapped[UUID] = mapped_column()
    membership_id: Mapped[UUID] = mapped_column()
    authority_basis: Mapped[str] = mapped_column(String(40))
    request_key: Mapped[str] = mapped_column(String(256))
    task_id: Mapped[UUID] = mapped_column()
    operation: Mapped[str] = mapped_column(String(40))
    effect_version: Mapped[str] = mapped_column(String(40))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    material_evidence: Mapped[dict[str, object]] = mapped_column(JSONB)
    session_id: Mapped[UUID] = mapped_column(ForeignKey("runtime_sessions.id"), unique=True)
