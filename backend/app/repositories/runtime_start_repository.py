"""Workspace-scoped persistence and transaction locks for A-24."""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.core.actor_context import ActorContext
from app.core.preproduction_guard import require_session
from app.models.context_package import ContextPackage
from app.models.result import Result
from app.models.runtime_session import RuntimeSession
from app.models.runtime_start import RuntimeStartIdempotency, RuntimeStartTransition
from app.models.user import User
from app.models.workspace_membership import WorkspaceMembership


def try_key(session: Session, key: int) -> bool:
    require_session(session)
    return (
        session.scalar(
            text("SELECT pg_try_advisory_xact_lock(CAST(:key AS BIGINT))"),
            {
                "key": key,
            },
        )
        is True
    )


def wait_key(session: Session, key: int) -> None:
    require_session(session)
    session.execute(text("SET LOCAL lock_timeout = '2s'"))
    session.execute(text("SELECT pg_advisory_xact_lock(CAST(:key AS BIGINT))"), {"key": key})


def lock_authority(session: Session, actor: ActorContext) -> bool:
    require_session(session)
    user_id = session.scalar(
        select(User.id).where(User.id == actor.actor_id).with_for_update(read=True)
    )
    membership_id = session.scalar(
        select(WorkspaceMembership.id)
        .where(
            WorkspaceMembership.id == actor.membership_id,
            WorkspaceMembership.workspace_id == actor.workspace_id,
            WorkspaceMembership.user_id == actor.actor_id,
        )
        .with_for_update(read=True)
    )
    return user_id == actor.actor_id and membership_id == actor.membership_id


def find_fact(session: Session, actor: ActorContext, key: str) -> RuntimeStartIdempotency | None:
    require_session(session)
    return session.scalar(
        select(RuntimeStartIdempotency).where(
            RuntimeStartIdempotency.workspace_id == actor.workspace_id,
            RuntimeStartIdempotency.requester_id == actor.actor_id,
            RuntimeStartIdempotency.request_key == key,
        )
    )


def read_reply(
    session: Session, workspace_id: UUID, session_id: UUID, task_id: UUID
) -> tuple[UUID, str, str | None, UUID | None, UUID | None] | None:
    require_session(session)
    row = session.execute(
        select(
            ContextPackage.id,
            RuntimeSession.phase,
            RuntimeSession.disposition,
            RuntimeStartTransition.dispatch_invocation_id,
            Result.id,
        )
        .select_from(RuntimeSession)
        .join(RuntimeStartTransition, RuntimeStartTransition.session_id == RuntimeSession.id)
        .join(ContextPackage, ContextPackage.id == RuntimeStartTransition.package_id)
        .outerjoin(
            Result,
            (Result.workspace_id == RuntimeSession.workspace_id)
            & (Result.source_session_id == RuntimeSession.id)
            & (Result.task_id == RuntimeSession.task_id)
            & (RuntimeSession.phase == "concluded")
            & (RuntimeSession.disposition == "completed"),
        )
        .where(
            RuntimeSession.id == session_id,
            RuntimeSession.workspace_id == workspace_id,
            RuntimeSession.task_id == task_id,
            RuntimeStartTransition.workspace_id == workspace_id,
            ContextPackage.workspace_id == workspace_id,
            ContextPackage.task_id == task_id,
        )
    ).one_or_none()
    return (
        (row[0], row[1], row[2], row[3], row[4]) if row is not None and row[1] is not None else None
    )


def has_running(session: Session, workspace_id: UUID, task_id: UUID) -> bool:
    require_session(session)
    return (
        session.scalar(
            select(RuntimeSession.id)
            .where(
                RuntimeSession.workspace_id == workspace_id,
                RuntimeSession.task_id == task_id,
                RuntimeSession.phase == "running",
            )
            .limit(1)
        )
        is not None
    )


def latest_attempt_seq(session: Session, workspace_id: UUID, task_id: UUID) -> int:
    require_session(session)
    return session.scalar(
        select(func.max(RuntimeStartTransition.task_attempt_seq)).where(
            RuntimeStartTransition.workspace_id == workspace_id,
            RuntimeStartTransition.task_id == task_id,
        )
    ) or 0


def add(
    session: Session, row: RuntimeSession | RuntimeStartTransition | RuntimeStartIdempotency
) -> None:
    require_session(session)
    session.add(row)
    session.flush()


@dataclass(frozen=True, slots=True)
class AttemptFacts:
    sequence: int
    session_id: UUID
    phase: str | None
    disposition: str | None
    agent_definition_id: UUID | None
    created_at: datetime
    package_id: UUID


def list_for_task(session: Session, workspace_id: UUID, task_id: UUID) -> list[AttemptFacts]:
    require_session(session)
    rows = session.execute(
        select(
            RuntimeStartTransition.task_attempt_seq, RuntimeSession.id,
            RuntimeSession.phase, RuntimeSession.disposition, RuntimeSession.agent_definition_id,
            RuntimeSession.created_at, RuntimeStartTransition.package_id,
        )
        .join(RuntimeSession, RuntimeSession.id == RuntimeStartTransition.session_id)
        .where(
            RuntimeStartTransition.workspace_id == workspace_id,
            RuntimeStartTransition.task_id == task_id,
            RuntimeStartTransition.task_attempt_seq.is_not(None),
            RuntimeSession.workspace_id == workspace_id,
            RuntimeSession.task_id == task_id,
        )
        .order_by(RuntimeStartTransition.task_attempt_seq)
        .limit(51)
    )
    return [
        AttemptFacts(seq, ident, phase, disposition, agent, created, package)
        for seq, ident, phase, disposition, agent, created, package in rows
        if seq is not None
    ]
