"""Synthetic fixture-only evidence for wp31_01 and the D2-4b transaction owner."""

import json
from dataclasses import replace
from hashlib import sha256
from uuid import uuid4

import pytest
from sqlalchemy import delete, inspect, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.actor_context import ServiceActorContext
from app.core.authorization import DISPATCH_FIXTURE
from app.models import (
    AuditRecord,
    ContextPackage,
    ProviderDispatchFence,
    RuntimeSession,
    RuntimeStartTransition,
)
from app.models.spend_ledger import SpendMonth, SpendReservation
from app.repositories import provider_dispatch_repository as fences
from app.services import provider_dispatch_service as dispatch
from app.services.audit_actions import (
    DISPATCH_ARMED,
    DISPATCH_OUTCOME_RECORDED,
    DISPATCH_PROFILE_BREACH,
)
from app.services.audit_service import AuditService
from app.services.runtime_adapter import adapter_input
from app.services.runtime_contracts import TARGET, digest, project
from app.services.runtime_start_service import _start_attempt
from tests.slice1_migration import migrate_d2_4b
from tests.test_slice1_runtime_start import TOKEN
from tests.test_slice2a_execution import executable  # noqa: F401
from tests.test_spend_ledger_persistence import (
    FEB,
    JAN,
    _feb,
    _jan,
    _parallel,
    _reserve,
    _totals,
    scenario,  # noqa: F401
)


def _identity(sessions, ws, sid):
    with sessions() as db:
        start = db.scalar(
            select(RuntimeStartTransition).where(
                RuntimeStartTransition.workspace_id == ws,
                RuntimeStartTransition.session_id == sid,
            )
        )
        assert start is not None and start.dispatch_invocation_id and start.projection_sha256
        package = db.get(ContextPackage, start.package_id)
        assert package is not None and start.projection_definition is not None
        detached = adapter_input(
            project(
                start.projection_definition,
                package.format_version,
                package.content,
                start.e1_pin,
            )
        )
        body = json.dumps(
            detached, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ).encode()
        return (
            ServiceActorContext(*DISPATCH_FIXTURE, ws, start.dispatch_invocation_id),
            dispatch.FixtureBinding(
                ws,
                sid,
                start.state_version,
                digest(start.e1_pin),
                start.projection_sha256,
                TARGET,
                body,
                sha256(body).hexdigest(),
            ),
        )


@pytest.fixture
def attempts(executable):  # noqa: F811
    engine, sessions, data, policy, verifier = executable
    first, second = (
        _start_attempt(
            engine,
            policy,
            verifier,
            token=TOKEN,
            request_id="dispatch-fixture",
            task_id=task_id,
            request_key=f"dispatch-{task_id}",
            invocation_id=uuid4(),
        ).session_id
        for task_id in (data.task_id, data.second_task_id)
    )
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


@pytest.fixture
def fixture(attempts, scenario):  # noqa: F811
    sessions, ws, first, second = attempts
    engine, _, _, policy, _ = scenario
    ctx, binding = _identity(sessions, ws, first)
    try:
        yield engine, policy, ctx, binding
    finally:
        with sessions.begin() as db:
            db.execute(
                delete(ProviderDispatchFence).where(
                    ProviderDispatchFence.runtime_session_id.in_([first, second])
                )
            )


def _arm(fixture):
    return dispatch.arm(*fixture, clock=_jan)


def _record(fixture, **kwargs):
    engine, policy, ctx, binding = fixture
    return dispatch.record_outcome(
        engine,
        policy,
        ctx,
        dispatch.FixtureObservation(binding, 1, "uncertain", **kwargs),
        clock=_feb,
    )


def test_arm_atomically_and_refuse_replay(fixture, attempts):  # noqa: F811
    assert dispatch.inspect(*fixture).status == "absent"
    assert _reserve(attempts, bound=100_000).status == "reserved"
    assert dispatch.inspect(*fixture).status == "unarmed"
    assert _arm(fixture).status == "armed"
    assert _arm(fixture).status == "refused"
    result = dispatch.inspect(*fixture)
    assert (result.status, result.phase, result.version, result.month, result.marked) == (
        "observed",
        "armed",
        1,
        JAN,
        True,
    )
    assert [action for action, _ in result.audit_facts] == [DISPATCH_ARMED]
    assert not hasattr(result, "body") and not hasattr(result, "continuation")


@pytest.mark.parametrize(
    "kind",
    [
        "principal",
        "workspace",
        "invocation",
        "state",
        "pin",
        "projection",
        "selector",
        "body",
        "request",
    ],
)
def test_arm_revalidates_exact_fixture_before_commit(fixture, attempts, kind):  # noqa: F811
    engine, policy, ctx, binding = fixture
    assert _reserve(attempts, bound=100_000).status == "reserved"
    contexts = {
        "principal": replace(ctx, principal="platform_runtime_alpha"),
        "workspace": replace(ctx, workspace_id=uuid4()),
        "invocation": replace(ctx, invocation_id=uuid4()),
    }
    bindings = {
        "state": replace(binding, state_version=9),
        "pin": replace(binding, pin_sha256="0" * 64),
        "projection": replace(binding, projection_sha256="0" * 64),
        "selector": replace(binding, selector=(*TARGET[:3], "changed")),
        "body": replace(binding, detached_request=b"changed"),
        "request": replace(binding, request_sha256="0" * 64),
    }
    assert (
        dispatch.arm(
            engine, policy, contexts.get(kind, ctx), bindings.get(kind, binding), clock=_jan
        ).status
        == "refused"
    )
    result = dispatch.inspect(*fixture)
    assert result.status == "unarmed" and not result.marked and not result.audit_facts


def test_audit_failure_rolls_back_fence_marker_and_outcome(fixture, attempts, monkeypatch):  # noqa: F811
    assert _reserve(attempts, bound=100_000).status == "reserved"

    def refuse(*args, **kwargs):
        raise ValueError("fixture audit refuses")

    with monkeypatch.context() as patch:
        patch.setattr(AuditService, "record", refuse)
        assert _arm(fixture).status == "refused"
    assert dispatch.inspect(*fixture).status == "unarmed"
    assert _arm(fixture).status == "armed"
    with monkeypatch.context() as patch:
        patch.setattr(AuditService, "record", refuse)
        assert _record(fixture, attributed_usage=(3, 5), profile_breach=True).status == "refused"
    result = dispatch.inspect(*fixture)
    assert result.phase == "armed" and result.marked and result.charged_micro_usd is None
    assert _totals(attempts[0]) == (100_000, 0, 0, None)


def test_nowait_and_global_marker_across_months(fixture, attempts):  # noqa: F811
    engine, policy, _, _ = fixture
    sessions, ws, first, second = attempts
    assert _reserve(attempts, bound=100_000).status == "reserved"
    assert _reserve(attempts, use_second=True, clock=_feb, bound=100_000).status == "reserved"
    with sessions.begin() as db:
        db.scalar(select(RuntimeSession).where(RuntimeSession.id == first).with_for_update())
        assert _arm(fixture).status == "refused"
    ctx2, binding2 = _identity(sessions, ws, second)
    statuses = _parallel(
        lambda: _arm(fixture).status,
        lambda: dispatch.arm(engine, policy, ctx2, binding2, clock=_feb).status,
    )
    assert sorted(statuses) == ["armed", "refused"]


@pytest.mark.parametrize(
    ("charged", "breach", "expected"),
    [
        (None, False, (100_000, 0, 0, None)),
        (None, True, (100_000, 0, 0, "profile_breach")),
        ((3, 5), True, (0, 26, 0, "profile_breach")),
        ((1, 25_000), True, (0, 100_000, 12_501, "proven_overrun")),
        ((3, 5), False, (0, 26, 0, None)),
    ],
)
def test_outcome_holds_or_settles_original_month(fixture, attempts, charged, breach, expected):  # noqa: F811
    assert _reserve(attempts, bound=100_000).status == "reserved"
    assert _arm(fixture).status == "armed"
    assert _record(fixture, attributed_usage=charged, profile_breach=breach).status == "recorded"
    assert _record(fixture, attributed_usage=charged, profile_breach=breach).status == "refused"
    assert _totals(attempts[0], JAN) == expected
    assert _totals(attempts[0], FEB) is None
    result = dispatch.inspect(*fixture)
    assert result.status == "observed" and result.phase == "uncertain" and result.version == 2
    assert result.marked is (charged is None)
    assert {action for action, _ in result.audit_facts} == {
        DISPATCH_ARMED,
        DISPATCH_OUTCOME_RECORDED,
        *({DISPATCH_PROFILE_BREACH} if breach else set()),
    }


def test_freeze_is_idempotent_and_preserves_original_exposure(fixture, attempts):  # noqa: F811
    engine, policy, ctx, binding = fixture
    assert _reserve(attempts, bound=100_000).status == "reserved"
    assert _arm(fixture).status == "armed"
    observation = dispatch.FixtureObservation(binding, 1, "uncertain", profile_breach=True)
    assert (
        dispatch.freeze_profile_breach(
            engine,
            policy,
            ctx,
            observation,
            clock=_jan,
        ).status
        == "profile_frozen"
    )
    assert (
        dispatch.freeze_profile_breach(
            engine,
            policy,
            ctx,
            observation,
            clock=_feb,
        ).status
        == "already_frozen"
    )
    with attempts[0]() as db:
        month = db.get(SpendMonth, ("mvp_p1", JAN))
        assert month.frozen_at == _jan()
    observed = dispatch.inspect(*fixture)
    assert observed.marked and observed.phase == "armed"
    assert [action for action, _ in observed.audit_facts].count(DISPATCH_PROFILE_BREACH) == 1
    assert _totals(attempts[0]) == (100_000, 0, 0, "profile_breach")
    assert _reserve(attempts, use_second=True, clock=_feb, bound=100_000).status == "frozen"


@pytest.mark.parametrize("stage", ["arm", "outcome"])
@pytest.mark.parametrize("committed", [True, False])
def test_commit_acknowledgement_is_distinct_from_durable_observation(
    fixture,
    attempts,  # noqa: F811
    monkeypatch,
    stage,
    committed,
):
    assert _reserve(attempts, bound=100_000).status == "reserved"
    if stage == "outcome":
        assert _arm(fixture).status == "armed"
    original = Session.commit

    def missing_ack(session):
        if committed:
            original(session)
        else:
            session.rollback()
        raise RuntimeError("fixture lost acknowledgement")

    with monkeypatch.context() as patch:
        patch.setattr(Session, "commit", missing_ack)
        outcome = (
            _arm(fixture)
            if stage == "arm"
            else _record(
                fixture,
                attributed_usage=(3, 5),
                profile_breach=True,
            )
        )
        assert outcome.status == "ambiguous"
    recovered = dispatch.inspect(*fixture)
    if stage == "outcome":
        assert recovered.phase == ("uncertain" if committed else "armed")
        assert recovered.marked is not committed
        assert _totals(attempts[0])[3] == ("profile_breach" if committed else None)
    else:
        assert recovered.phase == ("armed" if committed else None)
        assert recovered.marked is committed


def test_migration_schema_parity_and_clean_round_trip(identity_db):
    conn = identity_db.connection()
    table = ProviderDispatchFence.__table__
    schema = inspect(conn)
    dialect = conn.dialect
    assert [
        (c["name"], c["nullable"], c["type"].compile(dialect=dialect))
        for c in schema.get_columns(table.name)
    ] == [(c.name, c.nullable, c.type.compile(dialect=dialect)) for c in table.columns]
    (fk,) = schema.get_foreign_keys(table.name)
    assert fk["name"] == "fk_provider_dispatch_fences_session_workspace"
    assert fk["options"] == {"onupdate": "RESTRICT", "ondelete": "RESTRICT"}
    assert fk["constrained_columns"] == ["runtime_session_id", "workspace_id"]
    assert fk["referred_columns"] == ["id", "workspace_id"]
    migrate_d2_4b(conn)
    assert not inspect(conn).has_table(table.name)
    migrate_d2_4b(conn, upgrade=True)
    assert inspect(conn).has_table(table.name)


@pytest.mark.parametrize(
    ("column", "sql", "check"),
    [
        ("phase", "'arbitrary'", "phase"),
        ("response_id", "'resp_body'", "outcome"),
        ("request_bytes", "32257", "bound_request"),
        ("provider_kind", "'bad value'", "selector"),
        ("workspace_id", "gen_random_uuid()", "session_workspace"),
    ],
)
def test_database_checks_and_downgrade_refusal(fixture, attempts, column, sql, check):  # noqa: F811
    assert _reserve(attempts, bound=100_000).status == "reserved"
    assert _arm(fixture).status == "armed"
    with attempts[0].begin() as db:
        with pytest.raises(IntegrityError, match=check), db.begin_nested():
            db.execute(text(f"UPDATE provider_dispatch_fences SET {column} = {sql}"))
        with pytest.raises(IntegrityError, match="outcome"), db.begin_nested():
            db.execute(
                text("UPDATE provider_dispatch_fences SET phase='replied', outcome_at=now()")
            )
        with pytest.raises(IntegrityError, match="service_attribution"), db.begin_nested():
            db.execute(
                text(
                    "UPDATE audit_records SET service_principal=NULL, service_origin=NULL, "
                    "authority_basis=NULL WHERE action=:action"
                ),
                {"action": DISPATCH_ARMED},
            )
        with pytest.raises(RuntimeError, match="would discard"), db.begin_nested():
            migrate_d2_4b(db.connection())
        with pytest.raises(ValueError, match="Stale"):
            fences.update_outcome(
                db,
                fixture[2].workspace_id,
                fixture[3].session_id,
                2,
                phase="uncertain",
                outcome_at=_feb(),
                response_id=None,
                observed_model=None,
                observed_tier=None,
                input_tokens=None,
                output_tokens=None,
                http_status=None,
            )
    assert dispatch.inspect(*fixture).version == 1


def test_s1_rollback_and_unacknowledged_commit_are_observable_without_arming(
    fixture,
    attempts,  # noqa: F811
):
    from app.services.spend_ledger_service import reserve

    sessions, ws, first, _ = attempts
    for committed in (False, True):
        with sessions() as db:
            assert reserve(db, ws, first, 100_000, clock=_jan).status == "reserved"
            if committed:
                db.commit()
            else:
                db.rollback()
        # A fresh transaction observes facts only and has no path to send.
        result = dispatch.inspect(*fixture)
        assert result.status == ("unarmed" if committed else "absent")
        assert not result.marked and not result.audit_facts


def test_breach_settlement_preserves_prior_reason_and_time(fixture, attempts):  # noqa: F811
    assert _reserve(attempts, bound=100_000).status == "reserved"
    assert _arm(fixture).status == "armed"
    with attempts[0].begin() as db:
        month = db.get(SpendMonth, ("mvp_p1", JAN))
        month.frozen_at = _jan()
        month.frozen_reason = "proven_overrun"
    assert _record(fixture, attributed_usage=(3, 5), profile_breach=True).status == "recorded"
    with attempts[0]() as db:
        month = db.get(SpendMonth, ("mvp_p1", JAN))
        assert (month.frozen_at, month.frozen_reason) == (_jan(), "proven_overrun")
    observed = dispatch.inspect(*fixture)
    assert observed.charged_micro_usd == 26 and not observed.marked


@pytest.mark.parametrize("evidence", ["audit", "freeze"])
def test_downgrade_refuses_dispatch_evidence_without_a_fence(
    identity_db,
    owner_graph,
    evidence,
):
    _, workspace, _ = owner_graph
    if evidence == "audit":
        identity_db.add(
            AuditRecord(
                workspace_id=workspace.id,
                subject_runtime_session_id=uuid4(),
                action=DISPATCH_ARMED,
                content={"fixture": [None, "dispatch"]},
                service_principal=DISPATCH_FIXTURE[0],
                service_origin=DISPATCH_FIXTURE[1],
                authority_basis=DISPATCH_FIXTURE[2],
            )
        )
    else:
        identity_db.add(
            SpendMonth(
                scope_key="mvp_p1",
                month_utc=JAN,
                cap_micro_usd=20_000_000,
                frozen_reason="profile_breach",
                frozen_at=_jan(),
            )
        )
    identity_db.flush()
    connection = identity_db.connection()
    with pytest.raises(RuntimeError, match="would discard"), connection.begin_nested():
        migrate_d2_4b(connection)
    assert inspect(connection).has_table("provider_dispatch_fences")
