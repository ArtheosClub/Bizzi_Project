"""ADR-0023's only read path to the synthetic global catalog."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.preproduction_guard import require_session
from app.models.synthetic_catalog import (
    SYNTHETIC_DETERMINISTIC,
    SYNTHETIC_NO_CALL,
    AgentConfiguration,
    Model,
    Provider,
    WorkspaceProviderConfiguration,
)


def resolve(
    session: Session, workspace_id: UUID, agent_id: UUID
) -> tuple[str, str, str, str] | None:
    require_session(session)
    config_ids = session.scalars(
        select(AgentConfiguration.id)
        .where(
            AgentConfiguration.workspace_id == workspace_id,
            AgentConfiguration.agent_definition_id == agent_id,
        )
        .limit(2)
        .with_for_update(read=True)
    ).all()
    if len(config_ids) != 1:
        return None
    rows = session.execute(
        select(Provider.kind, Provider.key, Model.key, Model.release)
        .select_from(AgentConfiguration)
        .join(Model, Model.id == AgentConfiguration.model_id)
        .join(Provider, Provider.id == Model.provider_id)
        .join(
            WorkspaceProviderConfiguration,
            WorkspaceProviderConfiguration.provider_id == Provider.id,
        )
        .where(
            AgentConfiguration.id == config_ids[0],
            AgentConfiguration.workspace_id == workspace_id,
            WorkspaceProviderConfiguration.workspace_id == workspace_id,
            WorkspaceProviderConfiguration.enabled.is_(True),
            WorkspaceProviderConfiguration.credentials_reference.is_(None),
            Provider.kind.in_((SYNTHETIC_NO_CALL, SYNTHETIC_DETERMINISTIC)),
        )
        .limit(2)
        .with_for_update(read=True, of=(Model, Provider, WorkspaceProviderConfiguration))
    ).all()
    if len(rows) != 1:
        return None
    kind, provider, model, release = rows[0]
    return (kind, provider, model, release) if all((kind, provider, model, release)) else None
