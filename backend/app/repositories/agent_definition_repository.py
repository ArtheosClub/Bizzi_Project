"""WP14/A-19 persistence within the caller's transaction."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.preproduction_guard import require_session
from app.models.agent_definition import AgentDefinition


def add(session: Session, definition: AgentDefinition) -> None:
    """Flush the new definition so ordinary audit can use its persisted identity."""
    require_session(session)
    session.add(definition)
    session.flush()


def active_ids(session: Session, workspace_id: UUID) -> list[UUID]:
    require_session(session)
    return list(
        session.scalars(
            select(AgentDefinition.id)
            .where(AgentDefinition.workspace_id == workspace_id, AgentDefinition.phase == "active")
            .limit(2)
        )
    )


def lock_active(session: Session, workspace_id: UUID, agent_id: UUID) -> bool:
    require_session(session)
    return session.scalar(
        select(AgentDefinition.id)
        .where(
            AgentDefinition.workspace_id == workspace_id,
            AgentDefinition.id == agent_id,
            AgentDefinition.phase == "active",
        )
        .with_for_update(read=True)
    ) is not None
