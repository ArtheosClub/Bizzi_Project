"""Guarded persistence for the two-table P1 ledger."""

from datetime import date
from uuid import UUID

from sqlalchemy import exists, or_, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.preproduction_guard import require_session
from app.models.runtime_session import RuntimeSession
from app.models.runtime_start import RuntimeStartTransition
from app.models.spend_ledger import MONTHLY_CAP, SCOPE_KEY, SpendMonth, SpendReservation

# Stable bigint spelling of the scope name, shared across every month and attempt.
_SCOPE_LOCK = int.from_bytes(b"mvp_p1", "big")


def lock_scope(session: Session) -> None:
    require_session(session)
    previous = session.info.get("spend_ledger_transaction")
    if (
        session.new
        or session.dirty
        or session.deleted
        or session.in_nested_transaction()
        or (previous is not None and previous is session.get_transaction())
    ):
        raise ValueError("The ledger requires a fresh transaction")
    session.execute(text("SET TRANSACTION ISOLATION LEVEL READ COMMITTED"))
    session.info["spend_ledger_transaction"] = session.get_transaction()
    session.execute(
        text("SELECT pg_advisory_xact_lock(CAST(:key AS BIGINT))"), {"key": _SCOPE_LOCK}
    )


def valid_start(session: Session, workspace_id: UUID, runtime_session_id: UUID) -> bool:
    require_session(session)
    return (
        session.scalar(
            select(RuntimeSession.id)
            .join(RuntimeStartTransition, RuntimeStartTransition.session_id == RuntimeSession.id)
            .where(
                RuntimeSession.id == runtime_session_id,
                RuntimeSession.workspace_id == workspace_id,
                RuntimeStartTransition.workspace_id == workspace_id,
                RuntimeStartTransition.to_phase == "running",
            )
        )
        is not None
    )


def reservation_month(session: Session, runtime_session_id: UUID) -> date | None:
    require_session(session)
    return session.scalar(
        select(SpendReservation.month_utc).where(
            SpendReservation.runtime_session_id == runtime_session_id
        )
    )


def admission_closed(session: Session) -> bool:
    require_session(session)
    return bool(
        session.scalar(
            select(
                or_(
                    exists().where(
                        SpendMonth.scope_key == SCOPE_KEY, SpendMonth.frozen_at.is_not(None)
                    ),
                    exists().where(
                        SpendReservation.scope_key == SCOPE_KEY,
                        SpendReservation.adverse_pending_at.is_not(None),
                    ),
                )
            )
        )
    )


def lock_month(session: Session, month_utc: date) -> SpendMonth | None:
    require_session(session)
    return session.scalar(
        select(SpendMonth)
        .where(SpendMonth.scope_key == SCOPE_KEY, SpendMonth.month_utc == month_utc)
        .with_for_update()
    )


def ensure_month(session: Session, month_utc: date) -> None:
    require_session(session)
    session.execute(
        insert(SpendMonth)
        .values(scope_key=SCOPE_KEY, month_utc=month_utc, cap_micro_usd=MONTHLY_CAP)
        .on_conflict_do_nothing(index_elements=["scope_key", "month_utc"])
    )


def lock_reservation(session: Session, runtime_session_id: UUID) -> SpendReservation:
    require_session(session)
    return session.scalars(
        select(SpendReservation)
        .where(SpendReservation.runtime_session_id == runtime_session_id)
        .with_for_update()
    ).one()


def insert_reservation(session: Session, reservation: SpendReservation) -> None:
    require_session(session)
    session.add(reservation)
