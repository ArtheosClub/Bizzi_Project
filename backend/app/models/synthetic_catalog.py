"""A-21 catalog persistence. Population is confined to synthetic test fixtures."""

from uuid import UUID, uuid4

from sqlalchemy import Boolean, CheckConstraint, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

SYNTHETIC_NO_CALL = "synthetic_no_call"
SYNTHETIC_DETERMINISTIC = "synthetic_deterministic"


class Provider(Base):
    __tablename__ = "providers"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('synthetic_no_call', 'synthetic_deterministic')", name="synthetic_kind"
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    key: Mapped[str] = mapped_column(String(128), unique=True)
    kind: Mapped[str] = mapped_column(String(32))


class Model(Base):
    __tablename__ = "models"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    provider_id: Mapped[UUID] = mapped_column(ForeignKey("providers.id"))
    key: Mapped[str] = mapped_column(String(128))
    release: Mapped[str] = mapped_column(String(128))


class WorkspaceProviderConfiguration(Base):
    __tablename__ = "workspace_provider_configurations"
    __table_args__ = (CheckConstraint("credentials_reference IS NULL", name="no_credentials"),)

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    workspace_id: Mapped[UUID] = mapped_column(ForeignKey("workspaces.id"), index=True)
    provider_id: Mapped[UUID] = mapped_column(ForeignKey("providers.id"))
    enabled: Mapped[bool] = mapped_column(Boolean)
    credentials_reference: Mapped[str | None] = mapped_column(String(128))


class AgentConfiguration(Base):
    __tablename__ = "agent_configurations"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    workspace_id: Mapped[UUID] = mapped_column(ForeignKey("workspaces.id"), index=True)
    agent_definition_id: Mapped[UUID] = mapped_column(ForeignKey("agent_definitions.id"))
    model_id: Mapped[UUID] = mapped_column(ForeignKey("models.id"))
