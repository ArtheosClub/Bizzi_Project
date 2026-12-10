"""Durable scoped identity for one synthetic intake pair."""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import CHAR, CheckConstraint, DateTime, ForeignKey, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

INTAKE_KEY_UNIQUE = "uq_business_request_idempotency_scope_key"


class BusinessRequestIdempotency(Base):
    __tablename__ = "business_request_idempotency"
    __table_args__ = (
        UniqueConstraint("workspace_id", "requester_id", "request_key", name=INTAKE_KEY_UNIQUE),
        UniqueConstraint("task_id", name="uq_business_request_idempotency_task_id"),
        UniqueConstraint(
            "enterprise_object_id", name="uq_business_request_idempotency_enterprise_object_id"
        ),
        CheckConstraint("request_key COLLATE \"C\" ~ '^[!-~]{1,128}$'", name="request_key"),
        CheckConstraint(
            "material_sha256 COLLATE \"C\" ~ '^[0-9a-f]{64}$'", name="material_sha256"
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    workspace_id: Mapped[UUID] = mapped_column(
        ForeignKey("workspaces.id", onupdate="RESTRICT", ondelete="RESTRICT")
    )
    requester_id: Mapped[UUID] = mapped_column()
    membership_id: Mapped[UUID] = mapped_column()
    request_key: Mapped[str] = mapped_column(String(128, collation="C"))
    material_sha256: Mapped[str] = mapped_column(CHAR(64))
    task_id: Mapped[UUID] = mapped_column(
        ForeignKey("tasks.id", onupdate="RESTRICT", ondelete="RESTRICT")
    )
    enterprise_object_id: Mapped[UUID] = mapped_column(
        ForeignKey(
            "enterprise_objects.id",
            name="fk_business_request_idempotency_eo_id_enterprise_objects",
            onupdate="RESTRICT",
            ondelete="RESTRICT",
        )
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
