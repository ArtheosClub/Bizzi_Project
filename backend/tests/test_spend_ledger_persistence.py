import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime
from pathlib import Path
from threading import Barrier
from uuid import uuid4

import pytest
from sqlalchemy import delete, select, text
from sqlalchemy.exc import IntegrityError

from app.models import RuntimeSession, SpendMonth, SpendReservation
from app.services.spend_ledger_service import change, reserve
from tests.test_slice1_runtime_start import invoke, scenario  # noqa: F401

JAN = date(2030, 1, 1)
FEB = date(2030, 2, 1)


def _jan():
    return datetime(2030, 1, 15, tzinfo=UTC)


def _feb():
    return datetime(2030, 2, 1, tzinfo=UTC)


@pytest.fixture
def attempts(scenario):  # noqa: F811
    _, sessions, data, _, _ = scenario
    first = invoke(scenario).session_id
    second = invoke(scenario, key="second", task_id=data.second_task_id).session_id
    assert first and second and first != second
    try:
        yield sessions, data.actor.workspace_id, first, second
    finally:
        with sessions.begin() as db:
            db.execute(
                delete(SpendReservation).where(
                    SpendReservation.runtime_session_id.in_([first, second])
                )
            )
            db.execute(delete(SpendMonth).where(SpendMonth.month_utc.in_([JAN, FEB])))


def _call(attempts, operation, *, use_second=False, **kwargs):
    sessions, ws, first, second = attempts
    with sessions.begin() as db:
        return change(db, ws, second if use_second else first, operation, clock=_jan, **kwargs)


def _reserve(attempts, *, use_second=False, clock=_jan, **kwargs):
    sessions, ws, first, second = attempts
    with sessions.begin() as db:
        return reserve(db, ws, second if use_second else first, clock=clock, **kwargs)


def _totals(sessions, month=JAN):
    with sessions() as db:
        row = db.get(SpendMonth, ("mvp_p1", month))
        return (
            None
            if row is None
            else (
                row.reserved_micro_usd,
                row.settled_micro_usd,
                row.overrun_micro_usd,
                row.frozen_reason,
            )
        )


def test_replay_rollover_bound_context_and_rollback(attempts):
    sessions, ws, first, second = attempts
    assert _reserve(attempts, bound=True).status == "unknown_bound"
    assert _totals(sessions) is None
    with sessions() as db:
        assert reserve(db, ws, first, 9, clock=_jan).status == "reserved"
        db.rollback()
    assert _totals(sessions) is None
    assert _reserve(attempts, bound=9).status == "reserved"
    assert _reserve(attempts, bound=9).status == "replayed"
    repeated = _reserve(attempts, clock=_feb, bound=9, original_month=JAN)
    assert (repeated.status, repeated.month_utc) == ("replayed", JAN)
    assert _reserve(attempts, clock=_feb, bound=9, original_month=FEB).status == "conflict"
    assert _reserve(attempts, clock=_feb, bound=8).status == "conflict"
    with sessions.begin() as db:
        assert reserve(db, uuid4(), first, 9, clock=_jan).status == "conflict"
    missing = uuid4()
    with sessions.begin() as db:
        db.add(RuntimeSession(id=missing, workspace_id=ws))
    try:
        with sessions.begin() as db:
            assert reserve(db, ws, missing, 9, clock=_jan).status == "conflict"
        with sessions.begin() as db:
            assert change(db, uuid4(), second, "inspect").status == "conflict"
    finally:
        with sessions.begin() as db:
            db.execute(delete(RuntimeSession).where(RuntimeSession.id == missing))
    assert _totals(sessions) == (100_000, 0, 0, None)
    assert _totals(sessions, FEB) is None


def _parallel(left, right):
    gate = Barrier(2, timeout=10)

    def synchronized(call):
        gate.wait()
        return call()

    with ThreadPoolExecutor(max_workers=2) as pool:
        a = pool.submit(synchronized, left)
        b = pool.submit(synchronized, right)
        return a.result(timeout=15), b.result(timeout=15)


@pytest.mark.parametrize("at_cap", [False, True])
def test_serializes_first_month_and_final_reserve(attempts, at_cap):
    sessions, _, _, _ = attempts
    if at_cap:
        with sessions.begin() as db:
            db.add(
                SpendMonth(
                    scope_key="mvp_p1",
                    month_utc=JAN,
                    cap_micro_usd=20_000_000,
                    settled_micro_usd=19_900_000,
                )
            )
    results = _parallel(
        lambda: _reserve(attempts, bound=0),
        lambda: _reserve(attempts, use_second=True, bound=100_000),
    )
    assert sorted(result.status for result in results) == (
        ["cap", "reserved"] if at_cap else ["reserved", "reserved"]
    )
    assert _totals(sessions) == (
        (100_000, 19_900_000, 0, None) if at_cap else (200_000, 0, 0, None)
    )


def test_no_charge_hold_and_duplicate_terminal(attempts):
    sessions, _, _, _ = attempts
    _reserve(attempts, bound=100_000)
    _reserve(attempts, use_second=True, bound=0)
    no_charge, hold = _parallel(
        lambda: _call(attempts, "no_charge", evidence_ref="absent", charged_micro_usd=0),
        lambda: _call(attempts, "held", evidence_ref="uncertain"),
    )
    assert {no_charge.status, hold.status} in ({"no_charge", "conflict"}, {"held", "conflict"})
    if no_charge.status == "no_charge":
        assert _call(attempts, "no_charge", evidence_ref="absent", charged_micro_usd=0) == no_charge
        assert _totals(sessions) == (100_000, 0, 0, None)
    else:
        assert _call(attempts, "held", evidence_ref="uncertain") == hold
        assert _totals(sessions) == (200_000, 0, 0, None)
    assert _reserve(attempts, use_second=True, clock=_feb, bound=0).month_utc == JAN


def test_overrun_at_full_cap_and_exact_counter_after_commit(attempts):
    sessions, _, _, _ = attempts
    with sessions.begin() as db:
        db.add(
            SpendMonth(
                scope_key="mvp_p1",
                month_utc=JAN,
                cap_micro_usd=20_000_000,
                settled_micro_usd=19_900_000,
            )
        )
    assert _reserve(attempts, bound=100_000).status == "reserved"
    assert _reserve(attempts, use_second=True, bound=100_000).status == "cap"
    assert _call(attempts, "mark_pending").adverse_pending
    result = _call(attempts, "settled", evidence_ref="charge", charged_micro_usd=200_000)
    assert result.status == "overrun_frozen"
    assert _totals(sessions) == (0, 20_000_000, 100_000, "proven_overrun")
    assert _call(attempts, "inspect") == result
    assert _call(attempts, "settled", evidence_ref="charge", charged_micro_usd=200_000) == result
    conflict = _call(attempts, "settled", evidence_ref="different", charged_micro_usd=200_000)
    assert conflict.status == "conflict"
    assert _reserve(attempts, use_second=True, clock=_feb, bound=0).status == "frozen"
    assert _totals(sessions, FEB) is None


def test_overrun_total_above_bigint_is_exact(attempts):
    sessions, _, _, _ = attempts
    for use_second in (False, True):
        assert _reserve(attempts, use_second=use_second, bound=0).status == "reserved"
    for use_second in (False, True):
        assert _call(attempts, "mark_pending", use_second=use_second).adverse_pending
        assert (
            _call(
                attempts,
                "settled",
                use_second=use_second,
                evidence_ref="charge",
                charged_micro_usd=2**63 - 1,
            ).status
            == "overrun_frozen"
        )
    assert _totals(sessions) == (0, 200_000, 2 * (2**63 - 1 - 100_000), "proven_overrun")


def test_finalize_versus_first_next_month_reserve(attempts):
    assert _reserve(attempts, bound=0).status == "reserved"
    assert _call(attempts, "mark_pending").adverse_pending
    final, reserve_result = _parallel(
        lambda: _call(attempts, "settled", evidence_ref="charge", charged_micro_usd=100_001),
        lambda: _reserve(attempts, use_second=True, clock=_feb, bound=100_000),
    )
    assert final.status == "overrun_frozen" and reserve_result.status == "frozen"


class _LostAcknowledgement(RuntimeError):
    pass


@pytest.mark.parametrize("committed", [True, False])
def test_lost_commit_recovery_blocks_after_process_restart(attempts, committed):
    sessions, ws, first, second = attempts
    assert _reserve(attempts, bound=0).status == "reserved"
    assert _call(attempts, "mark_pending").adverse_pending
    with pytest.raises(_LostAcknowledgement), sessions() as db:
        staged = change(
            db, ws, first, "settled", evidence_ref="charge", charged_micro_usd=123_456, clock=_jan
        )
        db.flush()
        assert staged.status == "overrun_frozen"
        if committed:
            db.commit()
        else:
            db.rollback()
        # Simulate lost acknowledgement at the harness boundary for both durable outcomes.
        raise _LostAcknowledgement

    script = """
import os, sys
from datetime import UTC, datetime
from uuid import UUID
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from app.core.config import get_settings
from app.core.preproduction_guard import POLICY_KEY, require_engine, resolve_policy
from app.services.spend_ledger_service import reserve
policy = resolve_policy(get_settings().synthetic_execution_profile)
engine = create_engine(os.environ['DATABASE_URL'])
require_engine(engine, policy)
with Session(engine, info={POLICY_KEY: policy}) as db, db.begin():
    result = reserve(db, UUID(sys.argv[1]), UUID(sys.argv[2]), 100000,
                     clock=lambda: datetime(2030, 2, 1, tzinfo=UTC))
    assert result.status == 'frozen'
engine.dispose()
"""
    subprocess.run(
        [sys.executable, "-c", script, str(ws), str(second)],
        check=True,
        cwd=Path(__file__).resolve().parents[1],
        timeout=15,
    )
    recovered = _call(attempts, "inspect")
    assert (recovered.state, recovered.adverse_pending) == (
        ("settled", False) if committed else ("reserved", True)
    )
    assert _call(attempts, "held", evidence_ref="cannot-overwrite").status == "conflict"
    assert _totals(sessions, FEB) is None


@pytest.mark.parametrize(
    ("state", "kind", "ref", "charge"),
    [
        ("reserved", "uncertain", None, None),
        ("settled", None, "ref", 0),
        ("settled", "attributed_charge", "ref", None),
        ("no_charge", "verified_no_send_no_charge", "ref", None),
        ("held", None, None, None),
    ],
)
def test_direct_sql_rejects_invalid_state_predicates(attempts, state, kind, ref, charge):
    sessions, _, first, _ = attempts
    assert _reserve(attempts, bound=0).status == "reserved"
    with sessions.begin() as db:
        with pytest.raises(IntegrityError, match=f"row_{state}"), db.begin_nested():
            db.execute(
                text("""
                UPDATE spend_reservations SET state=:state, evidence_kind=:kind, evidence_ref=:ref,
                  charged_micro_usd=:charge, evidence_recorded_at=CASE WHEN :state = 'reserved'
                  THEN NULL ELSE now() END WHERE runtime_session_id=:id
            """),
                {"state": state, "kind": kind, "ref": ref, "charge": charge, "id": first},
            )
    with sessions() as db:
        assert db.get(SpendReservation, first).state == "reserved"


def test_restrict_original_session_and_month(attempts):
    sessions, _, first, _ = attempts
    assert _reserve(attempts, bound=0).status == "reserved"
    with sessions.begin() as db:
        # Remove the independent start FK temporarily so the refusal proves the ledger FK.
        db.execute(
            text("DELETE FROM runtime_start_idempotencies WHERE session_id=:id"), {"id": first}
        )
        db.execute(
            text("DELETE FROM runtime_start_transitions WHERE session_id=:id"), {"id": first}
        )
        for statement, name in [
            (
                "DELETE FROM runtime_sessions WHERE id=:id",
                "fk_spend_reservations_runtime_session_id_runtime_sessions",
            ),
            (
                "DELETE FROM spend_months WHERE month_utc=DATE '2030-01-01'",
                "fk_spend_reservations_scope_key_spend_months",
            ),
        ]:
            with pytest.raises(IntegrityError, match=name), db.begin_nested():
                db.execute(text(statement), {"id": first})
        assert db.scalar(select(SpendReservation.runtime_session_id)) == first


def test_pending_and_finalize_require_separate_transactions(attempts):
    sessions, ws, first, _ = attempts
    assert _reserve(attempts, bound=0).status == "reserved"
    with sessions.begin() as db:
        assert change(db, ws, first, "mark_pending", clock=_jan).adverse_pending
        db.flush()
        with pytest.raises(ValueError, match="fresh transaction"):
            change(db, ws, first, "settled", evidence_ref="charge", charged_micro_usd=1, clock=_jan)
    assert (
        _call(attempts, "settled", evidence_ref="charge", charged_micro_usd=1).status == "settled"
    )
