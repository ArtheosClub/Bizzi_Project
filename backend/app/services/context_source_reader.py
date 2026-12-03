"""S4c: authorize only the exact Task and its originating R9 business request."""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.actor_context import ActorContext
from app.core.errors import AccessDeniedError
from app.models.task import Task
from app.repositories.context_source_repository import lock_source, lock_task
from app.services.audit_service import validate_actor


@dataclass(frozen=True)
class ContextSource:
    task_id: UUID
    task_phase: str
    source_id: UUID
    source_kind: str
    created_at: datetime
    problem_statement: str
    business_area: str | None
    urgency: str | None
    desired_outcome: str | None
    known_constraints: str | None
    approval_required: bool | None


def read_exact_source(session: Session, actor: ActorContext, task_id: UUID) -> ContextSource:
    source, _ = _read_exact_source_with_task(session, actor, task_id)
    return source


def _read_exact_source_with_task(
    session: Session, actor: ActorContext, task_id: UUID
) -> tuple[ContextSource, Task]:
    task = lock_task(session, actor.workspace_id, task_id)
    if task is None or task.source_object_id is None:
        raise AccessDeniedError()
    try:
        validate_actor(session, actor, task.workspace_id)
    except ValueError as exc:
        raise AccessDeniedError() from exc

    source = lock_source(session, actor.workspace_id, task.source_object_id)
    if source is None or source.type != "business_request":
        raise AccessDeniedError()
    try:
        validate_actor(session, actor, source.workspace_id)
    except ValueError as exc:
        raise AccessDeniedError() from exc
    statement = source.request_problem_statement
    if statement is None or not statement.strip():
        raise AccessDeniedError()
    projection = ContextSource(
        task.id,
        task.phase,
        source.id,
        source.type,
        source.created_at,
        statement,
        source.request_business_area,
        source.request_urgency,
        source.request_desired_outcome,
        source.request_known_constraints,
        source.request_approval_required,
    )
    return projection, task
