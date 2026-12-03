"""Append-only outcome of bounded synthetic Result validation."""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import CHAR, CheckConstraint, DateTime, ForeignKey, String, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

REVIEW_RULES = "bizzi-review/1"
REVIEW_UNIQUE = "uq_result_reviews_result_id"
REVIEW_REASONS = (
    "approval_flag_mismatch",
    "assumptions_missing",
    "risks_missing",
    "symptoms_missing",
)
REASONS_CHECK = (
    "jsonb_typeof(reasons) = 'array' AND reasons <@ "
    """'["approval_flag_mismatch","assumptions_missing","risks_missing","symptoms_missing"]'"""
    "::jsonb "
    "AND ((outcome = 'passed') = (reasons = '[]'::jsonb))"
)


class ResultReview(Base):
    __tablename__ = "result_reviews"
    __table_args__ = (
        UniqueConstraint("result_id", name=REVIEW_UNIQUE),
        CheckConstraint("rules_version = 'bizzi-review/1'", name="rules_version"),
        CheckConstraint("outcome IN ('passed', 'failed')", name="outcome"),
        CheckConstraint(REASONS_CHECK, name="reasons"),
        CheckConstraint(
            "validator_principal = 'platform_review_validator' "
            "AND validator_origin = 'trusted_review_validator' AND authority_basis = 'adw05_b3_9'",
            name="validator_attribution",
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    workspace_id: Mapped[UUID] = mapped_column(ForeignKey("workspaces.id"))
    result_id: Mapped[UUID] = mapped_column(ForeignKey("results.id", ondelete="NO ACTION"))
    task_id: Mapped[UUID] = mapped_column(ForeignKey("tasks.id", ondelete="NO ACTION"))
    rules_version: Mapped[str] = mapped_column(String(32))
    outcome: Mapped[str] = mapped_column(String(16))
    reasons: Mapped[list[str]] = mapped_column(JSONB)
    result_content_sha256: Mapped[str] = mapped_column(CHAR(64))
    review_invocation_id: Mapped[UUID] = mapped_column()
    validator_principal: Mapped[str] = mapped_column(String(40))
    validator_origin: Mapped[str] = mapped_column(String(40))
    authority_basis: Mapped[str] = mapped_column(String(40))
    reviewed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
