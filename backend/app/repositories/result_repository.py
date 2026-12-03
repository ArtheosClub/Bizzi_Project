"""Workspace-scoped, append-only WP28 persistence."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.preproduction_guard import require_session
from app.models.result import Result
from app.models.runtime_conclusion import RuntimeOutputHandoff
from app.models.runtime_session import RuntimeSession
from app.models.runtime_start import RuntimeStartTransition
from app.models.task import Task


def source(
    db: Session,
    workspace_id: UUID,
    session_id: UUID,
    *,
    lock: bool,
) -> RuntimeSession | None:
    require_session(db)
    query = select(RuntimeSession).where(
        RuntimeSession.id == session_id,
        RuntimeSession.workspace_id == workspace_id,
    )
    if lock:
        query = query.with_for_update(read=True)
    return db.scalar(query.execution_options(populate_existing=True))


def source_facts(
    db: Session,
    runtime: RuntimeSession,
) -> tuple[RuntimeStartTransition, RuntimeOutputHandoff] | None:
    require_session(db)
    row = db.execute(
        select(RuntimeStartTransition, RuntimeOutputHandoff)
        .join(
            RuntimeOutputHandoff,
            RuntimeOutputHandoff.session_id == RuntimeStartTransition.session_id,
        )
        .join(Task, Task.id == runtime.task_id)
        .where(
            RuntimeStartTransition.session_id == runtime.id,
            RuntimeStartTransition.workspace_id == runtime.workspace_id,
            RuntimeOutputHandoff.workspace_id == runtime.workspace_id,
            Task.workspace_id == runtime.workspace_id,
        )
    ).one_or_none()
    return None if row is None else (row[0], row[1])


def find(db: Session, workspace_id: UUID, session_id: UUID) -> Result | None:
    require_session(db)
    return db.scalar(
        select(Result).where(
            Result.workspace_id == workspace_id,
            Result.source_session_id == session_id,
        )
    )


def add(db: Session, result: Result) -> None:
    require_session(db)
    db.add(result)
    db.flush()
