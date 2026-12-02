"""Immutable WP21 conclusion, synthetic output hand-off and idempotency facts."""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import DateTime, ForeignKey, Integer, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class RuntimeConclusionTransition(Base):
    __tablename__ = "runtime_conclusion_transitions"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    workspace_id: Mapped[UUID] = mapped_column(ForeignKey("workspaces.id"), index=True)
    session_id: Mapped[UUID] = mapped_column(ForeignKey("runtime_sessions.id"), unique=True)
    from_phase: Mapped[str] = mapped_column(String(16))
    to_phase: Mapped[str] = mapped_column(String(16))
    disposition: Mapped[str] = mapped_column(String(16))
    reason: Mapped[str] = mapped_column(String(40))
    requester_invocation_id: Mapped[UUID] = mapped_column()
    effective_principal: Mapped[str] = mapped_column(String(40))
    authority_basis: Mapped[str] = mapped_column(String(40))
    state_version: Mapped[int] = mapped_column(Integer)
    observations: Mapped[dict[str, object]] = mapped_column(JSONB)


class RuntimeOutputHandoff(Base):
    __tablename__ = "runtime_output_handoffs"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    workspace_id: Mapped[UUID] = mapped_column(ForeignKey("workspaces.id"), index=True)
    session_id: Mapped[UUID] = mapped_column(ForeignKey("runtime_sessions.id"), unique=True)
    format_version: Mapped[str] = mapped_column(String(32))
    content: Mapped[dict[str, object]] = mapped_column(JSONB)


class RuntimeConclusionIdempotency(Base):
    __tablename__ = "runtime_conclusion_idempotency"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    workspace_id: Mapped[UUID] = mapped_column(ForeignKey("workspaces.id"), index=True)
    session_id: Mapped[UUID] = mapped_column(ForeignKey("runtime_sessions.id"), unique=True)
    invocation_id: Mapped[UUID] = mapped_column()
    principal: Mapped[str] = mapped_column(String(40))
    origin: Mapped[str] = mapped_column(String(40))
    authority_basis: Mapped[str] = mapped_column(String(40))
    effect: Mapped[str] = mapped_column(String(40))
    expected_version: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    material_evidence: Mapped[dict[str, object]] = mapped_column(JSONB)
