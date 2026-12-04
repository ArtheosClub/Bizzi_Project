"""Workspace-scoped lock reads for S4c. Authorization belongs to the reader."""

from uuid import UUID

from sqlalchemy import select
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
