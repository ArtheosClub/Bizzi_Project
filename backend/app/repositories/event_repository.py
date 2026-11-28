"""Internal append-only storage. The owning caller controls the transaction."""

from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.preproduction_guard import require_session
from app.models.event import Event


def insert(session: Session, obj: Event) -> None:
    require_session(session)
    session.add(obj)
    session.flush()


def list_for_task(session: Session, workspace_id: UUID, task_id: UUID) -> Sequence[Event]:
    require_session(session)
    if not isinstance(workspace_id, UUID):
        raise ValueError("Event reads require a workspace scope")
    statement = (
        select(Event)
        .where(Event.workspace_id == workspace_id, Event.task_id == task_id)
        .order_by(Event.recorded_at, Event.sequence)
    )
    return session.scalars(statement).all()
