"""Task-owned append-only history of the governed 3b act."""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

OUTCOME_CHAIN_UNIQUE = "uq_task_outcome_records_task_predecessor"
OUTCOME_PHASE_CHECK = (
    "phase_before = 'active' AND ("
    "(kind = 'completed' AND phase_after = 'completed') OR "
    "(kind = 'cancelled' AND phase_after = 'cancelled') OR "
    "(kind = 'rework_requested' AND phase_after = 'active'))"
)


class TaskOutcomeRecord(Base):
    __tablename__ = "task_outcome_records"
    __table_args__ = (
        UniqueConstraint(
            "task_id",
            "previous_record_id",
            name=OUTCOME_CHAIN_UNIQUE,
            postgresql_nulls_not_distinct=True,
        ),
        UniqueConstraint("basis_decision_id", name="uq_task_outcome_records_basis_decision_id"),
        CheckConstraint(OUTCOME_PHASE_CHECK, name="phase_kind"),
        CheckConstraint("basis_attempt_seq >= 1", name="basis_attempt_seq"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    workspace_id: Mapped[UUID] = mapped_column(ForeignKey("workspaces.id"))
    task_id: Mapped[UUID] = mapped_column(ForeignKey("tasks.id"))
    previous_record_id: Mapped[UUID | None] = mapped_column()
    kind: Mapped[str] = mapped_column(String(24))
    phase_before: Mapped[str] = mapped_column(String(32))
    phase_after: Mapped[str] = mapped_column(String(32))
    basis_decision_id: Mapped[UUID] = mapped_column()
    basis_attempt_seq: Mapped[int] = mapped_column(BigInteger)
    actor_id: Mapped[UUID] = mapped_column()
    membership_id: Mapped[UUID] = mapped_column()
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
