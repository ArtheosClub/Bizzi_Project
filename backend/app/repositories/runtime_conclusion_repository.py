"""Workspace-scoped persistence for the one WP21 conclusion transaction."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.preproduction_guard import require_session
from app.models.context_package import ContextPackage
from app.models.runtime_conclusion import (
    RuntimeConclusionIdempotency,
    RuntimeConclusionTransition,
    RuntimeOutputHandoff,
)
from app.models.runtime_session import RuntimeSession
from app.models.runtime_start import RuntimeStartTransition


def lock_runtime(session: Session, workspace_id: UUID, session_id: UUID) -> RuntimeSession | None:
    require_session(session)
    return session.scalar(
        select(RuntimeSession)
        .where(
            RuntimeSession.id == session_id,
            RuntimeSession.workspace_id == workspace_id,
        )
        .with_for_update(nowait=True)
        .execution_options(populate_existing=True)
    )


def bound_start(
    session: Session,
    workspace_id: UUID,
    session_id: UUID,
    task_id: UUID,
) -> tuple[RuntimeStartTransition, ContextPackage] | None:
    require_session(session)
    row = session.execute(
        select(RuntimeStartTransition, ContextPackage)
        .join(
            ContextPackage,
            ContextPackage.id == RuntimeStartTransition.package_id,
        )
        .where(
            RuntimeStartTransition.workspace_id == workspace_id,
            RuntimeStartTransition.session_id == session_id,
            ContextPackage.workspace_id == workspace_id,
            ContextPackage.task_id == task_id,
        )
    ).one_or_none()
    return None if row is None else (row[0], row[1])


def find_fact(
    session: Session, workspace_id: UUID, session_id: UUID
) -> RuntimeConclusionIdempotency | None:
    require_session(session)
    return session.scalar(
        select(RuntimeConclusionIdempotency).where(
            RuntimeConclusionIdempotency.workspace_id == workspace_id,
            RuntimeConclusionIdempotency.session_id == session_id,
        )
    )


def add(
    session: Session,
    row: RuntimeConclusionTransition | RuntimeOutputHandoff | RuntimeConclusionIdempotency,
) -> None:
    require_session(session)
    session.add(row)
