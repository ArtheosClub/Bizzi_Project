"""Scoped persistence and lineage for the owner-only synthetic Decision act."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.preproduction_guard import require_session
from app.models.context_package import ContextPackage
from app.models.decision import Decision
from app.models.result import Result
from app.models.result_review import ResultReview
from app.models.runtime_session import RuntimeSession
from app.models.runtime_start import RuntimeStartTransition
from app.models.task import Task
from app.models.task_outcome import TaskOutcomeRecord


def find_key(db: Session, workspace_id: UUID, actor_id: UUID, key: str) -> Decision | None:
    require_session(db)
    return db.scalar(
        select(Decision).where(
            Decision.workspace_id == workspace_id,
            Decision.decided_by_actor_id == actor_id,
            Decision.request_key == key,
        )
    )


def for_result(db: Session, workspace_id: UUID, result_id: UUID) -> Decision | None:
    require_session(db)
    return db.scalar(
        select(Decision).where(
            Decision.workspace_id == workspace_id, Decision.basis_result_id == result_id
        )
    )


def decision(db: Session, workspace_id: UUID, decision_id: UUID) -> Decision | None:
    require_session(db)
    return db.scalar(
        select(Decision)
        .where(
            Decision.workspace_id == workspace_id,
            Decision.id == decision_id,
        )
        .execution_options(populate_existing=True)
    )


def outcome_for_decision(
    db: Session,
    workspace_id: UUID,
    decision_id: UUID,
) -> TaskOutcomeRecord | None:
    require_session(db)
    return db.scalar(
        select(TaskOutcomeRecord)
        .where(
            TaskOutcomeRecord.workspace_id == workspace_id,
            TaskOutcomeRecord.basis_decision_id == decision_id,
        )
        .execution_options(populate_existing=True)
    )


def task(db: Session, workspace_id: UUID, task_id: UUID) -> Task | None:
    require_session(db)
    return db.scalar(
        select(Task)
        .where(
            Task.workspace_id == workspace_id,
            Task.id == task_id,
        )
        .execution_options(populate_existing=True)
    )


def history(db: Session, workspace_id: UUID, task_id: UUID) -> list[TaskOutcomeRecord]:
    require_session(db)
    return list(
        db.scalars(
            select(TaskOutcomeRecord).where(
                TaskOutcomeRecord.workspace_id == workspace_id,
                TaskOutcomeRecord.task_id == task_id,
            )
        )
    )


def basis(
    db: Session,
    workspace_id: UUID,
    task_id: UUID,
    result_id: UUID,
) -> tuple[Result, ResultReview, RuntimeSession, RuntimeStartTransition, ContextPackage] | None:
    require_session(db)
    row = db.execute(
        select(Result, ResultReview, RuntimeSession, RuntimeStartTransition, ContextPackage)
        .join(ResultReview, ResultReview.result_id == Result.id)
        .join(RuntimeSession, RuntimeSession.id == Result.source_session_id)
        .join(RuntimeStartTransition, RuntimeStartTransition.session_id == RuntimeSession.id)
        .join(ContextPackage, ContextPackage.id == RuntimeStartTransition.package_id)
        .where(
            Result.id == result_id,
            Result.workspace_id == workspace_id,
            Result.task_id == task_id,
            ResultReview.workspace_id == workspace_id,
            ResultReview.task_id == task_id,
            RuntimeSession.workspace_id == workspace_id,
            RuntimeSession.task_id == task_id,
            RuntimeStartTransition.workspace_id == workspace_id,
            ContextPackage.workspace_id == workspace_id,
            ContextPackage.task_id == task_id,
        )
    ).one_or_none()
    return None if row is None else (row[0], row[1], row[2], row[3], row[4])


def attempts(
    db: Session,
    workspace_id: UUID,
    task_id: UUID,
) -> list[tuple[UUID | None, int | None]]:
    require_session(db)
    rows = db.execute(
        select(RuntimeStartTransition.task_id, RuntimeStartTransition.task_attempt_seq)
        .select_from(RuntimeSession)
        .join(RuntimeStartTransition, RuntimeStartTransition.session_id == RuntimeSession.id)
        .where(
            RuntimeSession.workspace_id == workspace_id,
            RuntimeSession.task_id == task_id,
            RuntimeStartTransition.workspace_id == workspace_id,
        )
    )
    return [(task, seq) for task, seq in rows]


def add(db: Session, row: Decision | TaskOutcomeRecord) -> None:
    require_session(db)
    db.add(row)
    db.flush()
