"""WP14/A-19 persistence within the caller's transaction."""

from sqlalchemy.orm import Session

from app.core.preproduction_guard import require_session
from app.models.agent_definition import AgentDefinition


def add(session: Session, definition: AgentDefinition) -> None:
    """Flush the new definition so ordinary audit can use its persisted identity."""
    require_session(session)
    session.add(definition)
    session.flush()
