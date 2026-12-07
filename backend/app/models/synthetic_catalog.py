"""A-21 catalog persistence. Population is confined to synthetic test fixtures."""

from uuid import UUID, uuid4

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

SYNTHETIC_NO_CALL = "synthetic_no_call"
SYNTHETIC_DETERMINISTIC = "synthetic_deterministic"


class Provider(Base):
    __tablename__ = "providers"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('synthetic_no_call', 'synthetic_deterministic', 'openai_responses')",
            name="catalog_kind",
        ),
        UniqueConstraint("id", "kind", name="uq_providers_id_kind"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    key: Mapped[str] = mapped_column(String(128), unique=True)
    kind: Mapped[str] = mapped_column(String(32))


class Model(Base):
    __tablename__ = "models"
    __table_args__ = (
        UniqueConstraint("provider_id", "key", "release", name="uq_models_provider_key_release"),
        CheckConstraint(r"release ~ '\S'", name="release_nonblank"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    provider_id: Mapped[UUID] = mapped_column(ForeignKey("providers.id"))
    key: Mapped[str] = mapped_column(String(128))
    release: Mapped[str] = mapped_column(String(128))


class WorkspaceProviderConfiguration(Base):
    __tablename__ = "workspace_provider_configurations"
    __table_args__ = (
        UniqueConstraint(
            "workspace_id", "provider_id",
            name="uq_workspace_provider_configurations_workspace_provider",
        ),
        ForeignKeyConstraint(
            ["provider_id", "provider_kind"],
            ["providers.id", "providers.kind"],
            name="fk_workspace_provider_configurations_provider_kind",
            ondelete="RESTRICT",
            onupdate="RESTRICT",
        ),
        CheckConstraint(
            "credentials_reference IS NULL OR (provider_kind = 'openai_responses' "
            "AND credentials_reference ~ '^secretref:[a-z0-9_]{1,64}$')",
            name="credential_shape",
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    workspace_id: Mapped[UUID] = mapped_column(ForeignKey("workspaces.id"), index=True)
    provider_id: Mapped[UUID] = mapped_column(ForeignKey("providers.id"))
    provider_kind: Mapped[str] = mapped_column(String(32))
    enabled: Mapped[bool] = mapped_column(Boolean)
    credentials_reference: Mapped[str | None] = mapped_column(String(128))


class AgentConfiguration(Base):
    __tablename__ = "agent_configurations"
    __table_args__ = (
        UniqueConstraint(
            "workspace_id", "agent_definition_id",
            name="uq_agent_configurations_workspace_agent_definition",
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    workspace_id: Mapped[UUID] = mapped_column(ForeignKey("workspaces.id"), index=True)
    agent_definition_id: Mapped[UUID] = mapped_column(ForeignKey("agent_definitions.id"))
    model_id: Mapped[UUID] = mapped_column(ForeignKey("models.id"))
