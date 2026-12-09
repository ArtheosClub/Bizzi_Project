"""Durable fixture dispatch facts, with Workspace-scoped identity."""

import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKeyConstraint,
    Integer,
    String,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

_BOUND_REQUEST = (
    "state_version > 0 AND version > 0 AND request_bytes BETWEEN 1 AND 32256 AND pin_sha256 ~ "
    "'^[0-9a-f]{64}$' AND projection_sha256 ~ '^[0-9a-f]{64}$' AND request_sha256 ~ "
    "'^[0-9a-f]{64}$'"
)

_SELECTOR = (
    "provider_kind COLLATE \"C\" ~ '^[A-Za-z0-9][A-Za-z0-9._-]{0,31}$' AND provider_key COLLATE "
    '"C" ~ \'^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$\' AND model_key COLLATE "C" ~ '
    "'^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$' AND model_release COLLATE \"C\" ~ "
    "'^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$'"
)

_PHASE = "phase IN ('armed', 'replied', 'failed_before_write', 'uncertain')"

_OUTCOME = (
    "((phase = 'armed' AND outcome_at IS NULL AND response_id IS NULL AND observed_model IS NULL"
    " AND observed_tier IS NULL AND input_tokens IS NULL AND output_tokens IS NULL AND "
    "http_status IS NULL) OR (outcome_at IS NOT NULL AND outcome_at >= armed_at AND ((phase = "
    "'replied' AND response_id IS NOT NULL AND observed_model IS NOT NULL AND observed_tier IS "
    "NOT NULL AND input_tokens IS NOT NULL AND output_tokens IS NOT NULL AND http_status IS NOT "
    "NULL AND response_id COLLATE \"C\" ~ '^resp_[A-Za-z0-9_-]{1,123}$' AND observed_model COLLATE"
    ' "C" ~ \'^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$\' AND observed_tier COLLATE "C" ~ '
    "'^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$' AND input_tokens BETWEEN 0 AND 17000 AND output_tokens"
    " BETWEEN 0 AND 16000 AND http_status = 200) OR (phase = 'failed_before_write' AND "
    "response_id IS NULL AND observed_model IS NULL AND observed_tier IS NULL AND input_tokens "
    "IS NULL AND output_tokens IS NULL AND http_status IS NULL) OR (phase = 'uncertain' AND "
    "response_id IS NULL AND observed_model IS NULL AND observed_tier IS NULL AND input_tokens "
    "IS NULL AND output_tokens IS NULL AND (http_status IS NULL OR http_status BETWEEN 200 AND "
    "599))))) IS TRUE"
)


class ProviderDispatchFence(Base):
    __tablename__ = "provider_dispatch_fences"
    __table_args__ = (
        ForeignKeyConstraint(
            ("runtime_session_id", "workspace_id"),
            ("runtime_sessions.id", "runtime_sessions.workspace_id"),
            name="fk_provider_dispatch_fences_session_workspace",
            onupdate="RESTRICT",
            ondelete="RESTRICT",
        ),
        CheckConstraint(_BOUND_REQUEST, name="bound_request"),
        CheckConstraint(_SELECTOR, name="selector"),
        CheckConstraint(_PHASE, name="phase"),
        CheckConstraint(_OUTCOME, name="outcome"),
    )

    runtime_session_id: Mapped[uuid.UUID] = mapped_column(UUID(), primary_key=True)
    workspace_id: Mapped[uuid.UUID] = mapped_column(UUID())
    invocation_id: Mapped[uuid.UUID] = mapped_column(UUID())
    state_version: Mapped[int] = mapped_column(Integer())
    pin_sha256: Mapped[str] = mapped_column(String(64))
    projection_sha256: Mapped[str] = mapped_column(String(64))
    request_sha256: Mapped[str] = mapped_column(String(64))
    request_bytes: Mapped[int] = mapped_column(Integer())
    provider_kind: Mapped[str] = mapped_column(String(32))
    provider_key: Mapped[str] = mapped_column(String(128))
    model_key: Mapped[str] = mapped_column(String(128))
    model_release: Mapped[str] = mapped_column(String(128))
    phase: Mapped[str] = mapped_column(String(32))
    version: Mapped[int] = mapped_column(BigInteger(), server_default=text("1"))
    armed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    outcome_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    response_id: Mapped[str | None] = mapped_column(String(128))
    observed_model: Mapped[str | None] = mapped_column(String(128))
    observed_tier: Mapped[str | None] = mapped_column(String(128))
    input_tokens: Mapped[int | None] = mapped_column(Integer())
    output_tokens: Mapped[int | None] = mapped_column(Integer())
    http_status: Mapped[int | None] = mapped_column(Integer())
