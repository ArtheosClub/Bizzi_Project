"""Workspace-scoped lock reads for S4c. Authorization belongs to the reader."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.core.preproduction_guard import require_session
from app.models.enterprise_object import EnterpriseObject
from app.models.task import Task


def lock_task(session: Session, workspace_id: UUID, task_id: UUID) -> Task | None:
    require_session(session)
    return session.scalar(
        select(Task)
        .where(Task.id == task_id, Task.workspace_id == workspace_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )


def read_task(session: Session, workspace_id: UUID, task_id: UUID | None) -> Task | None:
    require_session(session)
    return session.scalar(
        select(Task)
        .where(Task.id == task_id, Task.workspace_id == workspace_id)
        .execution_options(populate_existing=True)
    )


def lock_source(session: Session, workspace_id: UUID, source_id: UUID) -> EnterpriseObject | None:
    require_session(session)
    return session.scalar(
        select(EnterpriseObject)
        .where(EnterpriseObject.id == source_id, EnterpriseObject.workspace_id == workspace_id)
        .with_for_update(read=True)
        .execution_options(populate_existing=True)
    )


def read_source(session: Session, workspace_id: UUID, source_id: UUID) -> EnterpriseObject | None:
    require_session(session)
    return session.scalar(select(EnterpriseObject).where(
        EnterpriseObject.id == source_id,
        EnterpriseObject.workspace_id == workspace_id,
        EnterpriseObject.type == "business_request",
    ))


def list_tasks(
    session: Session,
    workspace_id: UUID,
    *,
    after: tuple[datetime, UUID] | None,
    limit: int,
) -> list[tuple[UUID, str, datetime]]:
    require_session(session)
    query = select(Task.id, Task.phase, Task.created_at).where(Task.workspace_id == workspace_id)
    if after is not None:
        created_at, task_id = after
        query = query.where(or_(
            Task.created_at < created_at,
            and_(Task.created_at == created_at, Task.id > task_id),
        ))
    rows = session.execute(query.order_by(Task.created_at.desc(), Task.id.asc()).limit(limit + 1))
    return [(task_id, phase, created_at) for task_id, phase, created_at in rows]
