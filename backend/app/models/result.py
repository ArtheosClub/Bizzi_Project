"""Append-only synthetic WP28 Result and independent recorder attribution."""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

RESULT_FORMAT = "bizzi-result/1"
RESULT_SOURCE_UNIQUE = "uq_results_source_session_id"


class Result(Base):
    __tablename__ = "results"
    __table_args__ = (
        UniqueConstraint("source_session_id", name=RESULT_SOURCE_UNIQUE),
        CheckConstraint("format_version = 'bizzi-result/1'", name="format_version"),
        CheckConstraint(
            "recorder_principal = 'platform_runtime_alpha' "
            "AND recorder_origin = 'trusted_runtime_runner' AND authority_basis = 'adw05_b3_7'",
            name="recorder_attribution",
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    workspace_id: Mapped[UUID] = mapped_column(ForeignKey("workspaces.id"), index=True)
    task_id: Mapped[UUID] = mapped_column(ForeignKey("tasks.id", ondelete="NO ACTION"), index=True)
    source_session_id: Mapped[UUID] = mapped_column()
    agent_definition_id: Mapped[UUID] = mapped_column()
    format_version: Mapped[str] = mapped_column(String(32))
    content: Mapped[dict[str, object]] = mapped_column(JSONB)
    content_sha256: Mapped[str] = mapped_column(String(64))
    recording_invocation_id: Mapped[UUID] = mapped_column()
    recorder_principal: Mapped[str] = mapped_column(String(40))
    recorder_origin: Mapped[str] = mapped_column(String(40))
    authority_basis: Mapped[str] = mapped_column(String(40))
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
