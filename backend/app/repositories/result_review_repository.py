"""Scoped reads and insertion for the bounded synthetic review."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.preproduction_guard import require_session
from app.models.context_package import ContextPackage
from app.models.result import Result
from app.models.result_review import ResultReview
from app.models.runtime_session import RuntimeSession
from app.models.runtime_start import RuntimeStartTransition
from app.models.task import Task


def source(db: Session, workspace_id: UUID, result_id: UUID, *, lock: bool) -> Result | None:
    require_session(db)
    query = select(Result).where(Result.id == result_id, Result.workspace_id == workspace_id)
    if lock:
        query = query.with_for_update(read=True)
    return db.scalar(query.execution_options(populate_existing=True))


def source_facts(
    db: Session, result: Result
) -> tuple[RuntimeStartTransition, ContextPackage] | None:
    require_session(db)
    row = db.execute(
        select(RuntimeStartTransition, ContextPackage)
        .join(ContextPackage, ContextPackage.id == RuntimeStartTransition.package_id)
        .join(RuntimeSession, RuntimeSession.id == RuntimeStartTransition.session_id)
        .join(Task, Task.id == RuntimeSession.task_id)
        .where(
            RuntimeSession.id == result.source_session_id,
            RuntimeSession.workspace_id == result.workspace_id,
            RuntimeSession.task_id == result.task_id,
            Task.workspace_id == result.workspace_id,
            RuntimeStartTransition.workspace_id == result.workspace_id,
            ContextPackage.workspace_id == result.workspace_id,
            ContextPackage.task_id == result.task_id,
        )
        .execution_options(populate_existing=True)
    ).one_or_none()
    return None if row is None else (row[0], row[1])


def find(db: Session, workspace_id: UUID, result_id: UUID) -> ResultReview | None:
    require_session(db)
    return db.scalar(
        select(ResultReview)
        .where(ResultReview.workspace_id == workspace_id, ResultReview.result_id == result_id)
        .execution_options(populate_existing=True)
    )


def add(db: Session, review: ResultReview) -> None:
    require_session(db)
    db.add(review)
    db.flush()
