"""Immutable human determination with historical evidence and R8/R10 attribution."""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    CHAR,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

DECISION_RESULT_UNIQUE = "uq_decisions_basis_result_id"
DECISION_KEY_UNIQUE = "uq_decisions_workspace_actor_request_key"
DECISION_RATIONALE_CHECK = (
    "(outcome = 'approve' OR rationale IS NOT NULL) "
    "AND (rationale IS NULL OR char_length(rationale) BETWEEN 1 AND 4000)"
)
DECISION_ROLE_CHECK = (
    "(outcome = 'approve' AND attribution_role = 'approved_by') OR "
    "(outcome IN ('reject', 'rework') AND attribution_role = 'issued_by')"
)


class Decision(Base):
    __tablename__ = "decisions"
    __table_args__ = (
        UniqueConstraint("basis_result_id", name=DECISION_RESULT_UNIQUE),
        UniqueConstraint("basis_review_id", name="uq_decisions_basis_review_id"),
        UniqueConstraint(
            "workspace_id", "decided_by_actor_id", "request_key", name=DECISION_KEY_UNIQUE
        ),
        CheckConstraint(DECISION_ROLE_CHECK, name="outcome_role"),
        CheckConstraint(DECISION_RATIONALE_CHECK, name="rationale"),
        CheckConstraint("char_length(request_key) BETWEEN 1 AND 128", name="request_key"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    workspace_id: Mapped[UUID] = mapped_column(ForeignKey("workspaces.id"))
    outcome: Mapped[str] = mapped_column(String(16))
    rationale: Mapped[str | None] = mapped_column(Text)
    concerns_enterprise_object_id: Mapped[UUID] = mapped_column()
    basis_result_id: Mapped[UUID] = mapped_column()
    basis_review_id: Mapped[UUID] = mapped_column()
    decided_by_actor_id: Mapped[UUID] = mapped_column()
    decided_by_membership_id: Mapped[UUID] = mapped_column()
    attribution_role: Mapped[str] = mapped_column(String(16))
    approver_is_run_requester: Mapped[bool] = mapped_column(Boolean)
    request_key: Mapped[str] = mapped_column(String(128))
    request_digest: Mapped[str] = mapped_column(CHAR(64))
    decided_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
