"""Synthetic D2-1 transaction operations. The harness owns commit and recovery."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.preproduction_guard import require_session
from app.models.spend_ledger import MONTHLY_CAP, RESERVATION_AMOUNT, SCOPE_KEY, SpendReservation
from app.repositories import spend_ledger_repository as ledger

LedgerStatus = Literal[
    "reserved",
    "replayed",
    "settled",
    "no_charge",
    "held",
    "overrun_frozen",
    "frozen",
    "cap",
    "unknown_bound",
    "conflict",
    "marked",
    "profile_frozen",
    "already_frozen",
]
LedgerOperation = Literal[
    "inspect", "mark_pending", "settled", "no_charge", "held",
    "mark_pending_fresh", "freeze_breach", "settle_dispatch",
]

_MAX_CHARGE = 2**63 - 1
_EVIDENCE_KINDS = {
    "settled": "attributed_charge",
    "no_charge": "verified_no_send_no_charge",
    "held": "uncertain",
}


@dataclass(frozen=True, slots=True)
class LedgerResult:
    status: LedgerStatus
    runtime_session_id: UUID | None = None
    month_utc: date | None = None
    state: str | None = None
    charged_micro_usd: int | None = None
    overrun_micro_usd: int = 0
    adverse_pending: bool = False
    frozen_reason: str | None = None
    newly_frozen: bool = False


def _clock() -> datetime:
    return datetime.now(UTC)


def _utc(clock: Callable[[], datetime]) -> datetime:
    observed = clock()
    if not isinstance(observed, datetime) or observed.utcoffset() is None:
        raise ValueError("A trusted UTC clock is required")
    return observed.astimezone(UTC)


def _result(
    status: LedgerStatus, row: SpendReservation, frozen_reason: str | None = None,
    *, newly_frozen: bool = False
) -> LedgerResult:
    return LedgerResult(
        status,
        row.runtime_session_id,
        row.month_utc,
        row.state,
        row.charged_micro_usd,
        row.overrun_micro_usd,
        row.adverse_pending_at is not None,
        frozen_reason,
        newly_frozen,
    )


def _recorded_status(row: SpendReservation) -> LedgerStatus:
    if row.state == "settled":
        return "overrun_frozen" if row.overrun_micro_usd else "settled"
    if row.state == "no_charge":
        return "no_charge"
    return "held" if row.state == "held" else "reserved"


def reserve(
    session: Session,
    workspace_id: UUID,
    runtime_session_id: UUID,
    bound: object,
    *,
    original_month: date | None = None,
    clock: Callable[[], datetime] = _clock,
) -> LedgerResult:
    require_session(session)
    ledger.lock_scope(session)
    if not ledger.valid_start(session, workspace_id, runtime_session_id):
        return LedgerResult("conflict")
    prior = ledger.reservation_month(session, runtime_session_id)
    if prior is not None:
        ledger.lock_month(session, prior)
        row = ledger.lock_reservation(session, runtime_session_id)
        if (
            type(bound) is not int
            or row.admission_bound_micro_usd != bound
            or (original_month is not None and prior != original_month)
        ):
            return LedgerResult("conflict")
        return _result("replayed", row)
    if ledger.admission_closed(session):
        return LedgerResult("frozen")
    if type(bound) is not int or not 0 <= bound <= RESERVATION_AMOUNT:
        return LedgerResult("unknown_bound")
    now = _utc(clock)
    month_date = now.date().replace(day=1)
    if original_month is not None and original_month != month_date:
        return LedgerResult("conflict")
    month = ledger.lock_month(session, month_date)
    if month is None:
        ledger.ensure_month(session, month_date)
        month = ledger.lock_month(session, month_date)
        assert month is not None
    if month.reserved_micro_usd + month.settled_micro_usd + RESERVATION_AMOUNT > MONTHLY_CAP:
        return LedgerResult("cap")
    row = SpendReservation(
        runtime_session_id=runtime_session_id,
        scope_key=SCOPE_KEY,
        month_utc=month_date,
        state="reserved",
        amount_micro_usd=RESERVATION_AMOUNT,
        admission_bound_micro_usd=bound,
        created_at=now,
        overrun_micro_usd=0,
    )
    month.reserved_micro_usd += RESERVATION_AMOUNT
    month.version += 1
    ledger.insert_reservation(session, row)
    return _result("reserved", row)


def _evidence_valid(operation: LedgerOperation, ref: str | None, charge: int | None) -> bool:
    if ref is not None and (not isinstance(ref, str) or not 1 <= len(ref) <= 256):
        return False
    if operation == "settled":
        return ref is not None and type(charge) is int and 0 <= charge <= _MAX_CHARGE
    if operation == "no_charge":
        return ref is not None and type(charge) is int and charge == 0
    return charge is None


def change(
    session: Session,
    workspace_id: UUID,
    runtime_session_id: UUID,
    operation: LedgerOperation,
    *,
    evidence_ref: str | None = None,
    charged_micro_usd: int | None = None,
    profile_breach: bool = False,
    clock: Callable[[], datetime] = _clock,
) -> LedgerResult:
    """Stage an operation. Publish adverse results only after confirming commit."""
    require_session(session)
    ledger.lock_scope(session)
    if not ledger.valid_start(session, workspace_id, runtime_session_id):
        return LedgerResult("conflict")
    month_date = ledger.reservation_month(session, runtime_session_id)
    if month_date is None:
        return LedgerResult("conflict")
    month = ledger.lock_month(session, month_date)
    assert month is not None
    row = ledger.lock_reservation(session, runtime_session_id)
    if operation == "inspect":
        return _result(_recorded_status(row), row)
    if operation == "mark_pending_fresh":
        if evidence_ref is not None or charged_micro_usd is not None or row.state != "reserved":
            return LedgerResult("conflict")
        if ledger.admission_closed(session):
            return LedgerResult("frozen")
        row.adverse_pending_at = _utc(clock)
        row.version += 1
        return _result("marked", row)
    if operation == "freeze_breach":
        if row.state != "reserved" or row.adverse_pending_at is None:
            return LedgerResult("conflict")
        if month.frozen_at is not None:
            return _result("already_frozen", row, month.frozen_reason)
        month.frozen_at = _utc(clock)
        month.frozen_reason = "profile_breach"
        month.version += 1
        return _result("profile_frozen", row, month.frozen_reason, newly_frozen=True)
    dispatch_settlement = operation == "settle_dispatch"
    if dispatch_settlement:
        if row.state != "reserved" or row.adverse_pending_at is None:
            return LedgerResult("conflict")
        operation = "settled"
    if operation == "mark_pending":
        if evidence_ref is not None or charged_micro_usd is not None or row.state != "reserved":
            return LedgerResult("conflict")
        if row.adverse_pending_at is None:
            row.adverse_pending_at = _utc(clock)
            row.version += 1
        return _result("reserved", row)
    if operation not in _EVIDENCE_KINDS or not _evidence_valid(
        operation, evidence_ref, charged_micro_usd
    ):
        return LedgerResult("conflict")
    kind = _EVIDENCE_KINDS[operation]
    if row.state != "reserved":
        if (row.state, row.evidence_kind, row.evidence_ref, row.charged_micro_usd) == (
            operation,
            kind,
            evidence_ref,
            charged_micro_usd,
        ):
            return _result(_recorded_status(row), row)
        return LedgerResult("conflict")
    if (row.adverse_pending_at is not None) != (operation == "settled"):
        return LedgerResult("conflict")

    now = _utc(clock)
    charge = charged_micro_usd or 0
    overrun = max(0, charge - row.amount_micro_usd)
    if operation != "held":
        month.reserved_micro_usd -= row.amount_micro_usd
        month.settled_micro_usd += min(charge, row.amount_micro_usd)
        month.overrun_micro_usd = Decimal(int(month.overrun_micro_usd) + overrun)
        month.version += 1
    was_unfrozen = month.frozen_at is None
    if overrun and month.frozen_at is None:
        month.frozen_at = now
        month.frozen_reason = "proven_overrun"
    if dispatch_settlement and profile_breach and month.frozen_at is None:
        month.frozen_at = now
        month.frozen_reason = "profile_breach"
    row.state = operation
    row.evidence_kind = kind
    row.evidence_ref = evidence_ref
    row.charged_micro_usd = charged_micro_usd
    row.evidence_recorded_at = now
    row.overrun_micro_usd = overrun
    row.adverse_pending_at = None
    row.version += 1
    return _result(
        _recorded_status(row), row, month.frozen_reason if dispatch_settlement else None,
        newly_frozen=dispatch_settlement and was_unfrozen and month.frozen_at is not None,
    )
