"""Bounded persistence for the three D2-2 writer authorities."""

from dataclasses import dataclass
from typing import Literal
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.preproduction_guard import require_session
from app.models.agent_definition import AgentDefinition
from app.models.synthetic_catalog import (
    AgentConfiguration,
    Model,
    Provider,
    WorkspaceProviderConfiguration,
)


@dataclass(frozen=True, slots=True)
class CatalogWriteResult:
    status: Literal["created", "updated", "replayed", "conflict", "refused"]
    subject_id: UUID | None = None


def insert_provider(db: Session, key: str, kind: str) -> Provider | None:
    require_session(db)
    stmt = insert(Provider).values(id=uuid4(), key=key, kind=kind)
    return db.scalar(stmt.on_conflict_do_nothing(index_elements=[Provider.key]).returning(Provider))


def provider_by_key(db: Session, key: str) -> Provider | None:
    require_session(db)
    return db.scalar(select(Provider).where(Provider.key == key))


def provider(db: Session, provider_id: UUID) -> Provider | None:
    require_session(db)
    return db.get(Provider, provider_id)


def insert_model(db: Session, provider_id: UUID, key: str, release: str) -> Model | None:
    require_session(db)
    stmt = insert(Model).values(id=uuid4(), provider_id=provider_id, key=key, release=release)
    return db.scalar(
        stmt.on_conflict_do_nothing(constraint="uq_models_provider_key_release").returning(Model)
    )


def model_by_key(db: Session, provider_id: UUID, key: str, release: str) -> Model | None:
    require_session(db)
    return db.scalar(
        select(Model).where(
            Model.provider_id == provider_id, Model.key == key, Model.release == release
        )
    )


def model(db: Session, model_id: UUID) -> Model | None:
    require_session(db)
    return db.get(Model, model_id)


def insert_workspace_configuration(
    db: Session,
    workspace_id: UUID,
    provider_id: UUID,
    provider_kind: str,
    enabled: bool,
) -> WorkspaceProviderConfiguration | None:
    require_session(db)
    stmt = insert(WorkspaceProviderConfiguration).values(
        id=uuid4(),
        workspace_id=workspace_id,
        provider_id=provider_id,
        provider_kind=provider_kind,
        enabled=enabled,
        credentials_reference=None,
    )
    return db.scalar(
        stmt.on_conflict_do_nothing(
            constraint="uq_workspace_provider_configurations_workspace_provider",
        ).returning(WorkspaceProviderConfiguration)
    )


def workspace_configuration(
    db: Session,
    workspace_id: UUID,
    provider_id: UUID,
) -> WorkspaceProviderConfiguration | None:
    require_session(db)
    return db.scalar(
        select(WorkspaceProviderConfiguration)
        .where(
            WorkspaceProviderConfiguration.workspace_id == workspace_id,
            WorkspaceProviderConfiguration.provider_id == provider_id,
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )


def lock_definition(db: Session, workspace_id: UUID, definition_id: UUID) -> bool:
    require_session(db)
    return (
        db.scalar(
            select(AgentDefinition.id)
            .where(
                AgentDefinition.id == definition_id,
                AgentDefinition.workspace_id == workspace_id,
            )
            .with_for_update()
        )
        is not None
    )


def agent_configuration(
    db: Session, workspace_id: UUID, definition_id: UUID
) -> AgentConfiguration | None:
    require_session(db)
    return db.scalar(
        select(AgentConfiguration)
        .where(
            AgentConfiguration.workspace_id == workspace_id,
            AgentConfiguration.agent_definition_id == definition_id,
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )


def insert_agent_configuration(
    db: Session,
    workspace_id: UUID,
    definition_id: UUID,
    model_id: UUID,
) -> AgentConfiguration | None:
    require_session(db)
    stmt = insert(AgentConfiguration).values(
        id=uuid4(),
        workspace_id=workspace_id,
        agent_definition_id=definition_id,
        model_id=model_id,
    )
    return db.scalar(
        stmt.on_conflict_do_nothing(
            constraint="uq_agent_configurations_workspace_agent_definition",
        ).returning(AgentConfiguration)
    )
