"""Approved synthetic start-to-conclusion and crash-window evidence."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from threading import Event as Barrier

import pytest
from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError

from app.core.errors import AccessDeniedError
from app.models import (
    AuditRecord,
    ContextPackage,
    Model,
    Provider,
    Result,
    ResultReview,
    RuntimeConclusionIdempotency,
    RuntimeConclusionTransition,
    RuntimeOutputHandoff,
    RuntimeSession,
    RuntimeStartIdempotency,
    RuntimeStartTransition,
    WorkspaceProviderConfiguration,
)
from app.services import runtime_contracts as contracts
from app.services import runtime_execution_service as runner
from app.services.audit_service import AuditService
from app.services.runtime_adapter import AdapterFailure, AdapterReply, adapter_input
from app.services.runtime_start_service import StartStatus
from tests import test_slice1_runtime_start as slice1
from tests.test_slice1_runtime_start import clear_catalog, scenario  # noqa: F401


@pytest.fixture
def executable(scenario):  # noqa: F811
    _, sessions, fixture, _, _ = scenario
    kind, key, model, release = contracts.TARGET
    with sessions.begin() as db:
        config = db.scalars(select(WorkspaceProviderConfiguration).where(
            WorkspaceProviderConfiguration.workspace_id == fixture.actor.workspace_id,
            WorkspaceProviderConfiguration.provider_id == fixture.provider_id,
        )).one()
        config_fields = {name: getattr(config, name) for name in (
            "id", "workspace_id", "provider_id", "enabled", "credentials_reference",
        )}
        db.delete(config)
        db.flush()
        db.execute(
            update(Provider).where(Provider.id == fixture.provider_id).values(kind=kind, key=key)
        )
        db.add(WorkspaceProviderConfiguration(provider_kind=kind, **config_fields))
        db.execute(
            update(Model).where(Model.id == fixture.model_id).values(key=model, release=release)
        )
    try:
        yield scenario
    finally:
        with sessions.begin() as db:
            for table in (
                ResultReview,
                Result,
                RuntimeOutputHandoff,
                RuntimeConclusionIdempotency,
                RuntimeConclusionTransition,
            ):
                db.execute(delete(table).where(table.workspace_id == fixture.actor.workspace_id))


def invoke(fixture, key="v2"):
    engine, _, data, policy, verifier = fixture
    return runner.start_and_execute(
        engine,
        policy,
        verifier,
        token=slice1.TOKEN,
        request_id="slice2a",
        task_id=data.task_id,
        request_key=key,
    )


def counts(fixture):
    _, sessions, data, _, _ = fixture
    workspace = data.actor.workspace_id
    with sessions() as db:
        bindings = db.scalar(
            select(func.count())
            .select_from(RuntimeStartTransition)
            .where(
                RuntimeStartTransition.workspace_id == workspace,
                RuntimeStartTransition.dispatch_invocation_id.is_not(None),
            )
        )
        audits = [
            db.scalar(
                select(func.count())
                .select_from(AuditRecord)
                .where(
                    AuditRecord.workspace_id == workspace,
                    AuditRecord.action == action,
                )
            )
            for action in (
                "runtime_session.started",
                "context_package.created",
                "runtime_session.concluded",
            )
        ]
        transitions = db.scalar(
            select(func.count())
            .select_from(RuntimeConclusionTransition)
            .where(
                RuntimeConclusionTransition.workspace_id == workspace,
            )
        )
        running = db.scalar(
            select(func.count())
            .select_from(RuntimeSession)
            .where(
                RuntimeSession.workspace_id == workspace,
                RuntimeSession.phase == "running",
            )
        )
        return bindings, *audits, transitions, running


def test_fresh_success_replay_then_distinct_session(executable, monkeypatch):
    seen = []
    projections = []
    responder = runner._ADAPTER
    project = runner.project

    def capture(*args):
        projected = project(*args)
        projections.append(projected)
        return projected

    def observe(detached, selector):
        seen.append((detached, selector))
        return responder(detached, selector)

    monkeypatch.setattr(runner, "project", capture)
    monkeypatch.setattr(runner, "_ADAPTER", observe)
    first = invoke(executable)
    replay = invoke(executable)
    assert first.status == StartStatus.STARTED and first.disposition == "completed"
    assert replay.status == StartStatus.REPLAY and replay.disposition == "completed"
    assert replay.dispatch_invocation_id == first.dispatch_invocation_id
    assert counts(executable) == (1, 1, 1, 1, 1, 0) and len(seen) == 1
    _, sessions, data, _, _ = executable
    with sessions.begin() as db:
        transition = db.scalar(
            select(RuntimeConclusionTransition).where(
                RuntimeConclusionTransition.session_id == first.session_id,
            )
        )
        output = db.scalar(
            select(RuntimeOutputHandoff).where(RuntimeOutputHandoff.session_id == first.session_id)
        )
        audit = db.scalar(
            select(AuditRecord).where(AuditRecord.action == "runtime_session.concluded")
        )
        assert transition.requester_invocation_id == first.dispatch_invocation_id
        assert transition.effective_principal == audit.service_principal == "platform_runtime_alpha"
        assert audit.actor_id is audit.membership_id is None
        assert output.content["task_id"] == str(data.task_id)
        assert output.content["package_id"] == str(first.package_id)
    second = invoke(executable, "distinct")
    assert second.session_id != first.session_id and len(seen) == 2
    assert counts(executable) == (2, 2, 2, 2, 2, 0)
    with sessions.begin() as db:
        start = db.scalar(
            select(RuntimeStartTransition).where(
                RuntimeStartTransition.session_id == first.session_id
            )
        )
        package = db.get(ContextPackage, first.package_id)
        clear_catalog(db, data)
        monkeypatch.setattr(contracts, "default_projection", lambda: None)
        assert (
            contracts.project(
                start.projection_definition, package.format_version, package.content, start.e1_pin
            )
            == projections[0]
        )
        assert seen[0] == (
            adapter_input(projections[0]),
            tuple(start.e1_pin[key] for key in contracts.SELECTOR_KEYS),
        )


@pytest.mark.parametrize("same_key", [True, False])
def test_running_contender(executable, monkeypatch, same_key):
    entered, leave = Barrier(), Barrier()
    responder = runner._ADAPTER

    def pause(envelope, selector):
        entered.set()
        assert leave.wait(timeout=10)
        return responder(envelope, selector)

    monkeypatch.setattr(runner, "_ADAPTER", pause)
    with ThreadPoolExecutor() as pool:
        future = pool.submit(invoke, executable)
        try:
            assert entered.wait(timeout=10)
            competitor = invoke(executable, "v2" if same_key else "other")
            assert competitor.status == (StartStatus.REPLAY if same_key else StartStatus.REFUSED)
            assert competitor.review_state == "not_attempted" and competitor.review_id is None
            assert counts(executable) == (1, 1, 1, 0, 0, 1)
        finally:
            leave.set()
        assert future.result(timeout=10).disposition == "completed"
    assert counts(executable) == (1, 1, 1, 1, 1, 0)


@pytest.mark.parametrize("after_dispatch", [False, True])
def test_crash_and_one_use_in_same_process(executable, monkeypatch, after_dispatch):
    capabilities = []
    dispatched = []
    execute = runner._execute_bound
    responder = runner._ADAPTER

    def observe(envelope, selector):
        dispatched.append(envelope)
        return responder(envelope, selector)

    def crash(db, capability):
        capabilities.append(capability)
        if after_dispatch:
            execute(db, capability)
        raise RuntimeError("synthetic process loss")

    monkeypatch.setattr(runner, "_ADAPTER", observe)
    monkeypatch.setattr(runner, "_execute_bound", crash)
    with pytest.raises(RuntimeError, match="process loss"):
        invoke(executable)
    assert invoke(executable).status == StartStatus.REPLAY
    assert invoke(executable, "replacement").status == StartStatus.REFUSED
    (cap,) = capabilities
    _, sessions, _, _, _ = executable
    with sessions.begin() as db:
        for attempt in (
            cap,
            runner._DispatchCapability(cap._workspace_id, cap._session_id, cap._invocation_id),
        ):
            with pytest.raises(AccessDeniedError):
                execute(db, attempt)
    assert len(dispatched) == int(after_dispatch)
    assert counts(executable) == (1, 1, 1, 0, 0, 1)


def test_unacknowledged_start_commit(executable, monkeypatch):
    start = runner._start_attempt

    def lose_response(*args, **kwargs):
        start(*args, **kwargs)
        raise RuntimeError("lost acknowledgement")

    monkeypatch.setattr(runner, "_start_attempt", lose_response)
    with pytest.raises(RuntimeError, match="lost acknowledgement"):
        invoke(executable)
    monkeypatch.setattr(runner, "_start_attempt", start)
    assert invoke(executable).status == StartStatus.REPLAY
    assert counts(executable) == (1, 1, 1, 0, 0, 1)


def test_start_audits_and_binding_rollback(executable, monkeypatch):
    original = AuditService.record

    def rollback(db, **kwargs):
        original(db, **kwargs)
        if kwargs["action"] == "runtime_session.started":
            raise RuntimeError("before start commit")

    monkeypatch.setattr(AuditService, "record", rollback)
    with pytest.raises(RuntimeError, match="before start commit"):
        invoke(executable)
    assert counts(executable) == (0, 0, 0, 0, 0, 0)


def test_fresh_no_call_and_legacy_replay(scenario, monkeypatch):  # noqa: F811
    def forbidden(*args, **kwargs):
        pytest.fail("no-call or historical start minted dispatch authority")

    monkeypatch.setattr(runner, "_DispatchCapability", forbidden)
    fresh = invoke(scenario)
    assert fresh.status == StartStatus.STARTED and fresh.dispatch_invocation_id is None
    assert fresh.review_state == "not_attempted" and fresh.review_id is None
    _, sessions, _, _, _ = scenario
    with sessions.begin() as db:
        db.execute(
            update(RuntimeStartIdempotency)
            .where(RuntimeStartIdempotency.session_id == fresh.session_id)
            .values(effect_version="runtime_session.start/v1")
        )
    replay = invoke(scenario)
    assert replay.status == StartStatus.REPLAY and replay.dispatch_invocation_id is None
    assert counts(scenario) == (0, 1, 1, 0, 0, 1)


@pytest.mark.parametrize(
    "case", ["reported_mismatch", "unobserved_identity", "provider_error", "invalid_output"]
)
def test_failed_disposition(executable, monkeypatch, case):
    responder = runner._ADAPTER

    def fail(envelope, selector):
        reply = responder(envelope, selector)
        identity, output = reply.observed_identity, dict(reply.output)
        if case == "reported_mismatch":
            identity = (*selector[:3], "different")
        elif case == "unobserved_identity":
            identity = None
        elif case == "provider_error":
            raise AdapterFailure()
        elif case == "invalid_output":
            output["task_id"] = "foreign"
        return AdapterReply(identity, output)

    monkeypatch.setattr(runner, "_ADAPTER", fail)
    reply = invoke(executable)
    assert reply.disposition == "failed"
    assert reply.review_state == "not_attempted" and reply.review_id is None
    _, sessions, _, _, _ = executable
    with sessions() as db:
        assert db.scalar(select(RuntimeConclusionTransition.reason)) == case
        assert db.scalar(select(RuntimeOutputHandoff.id)) is None
        assert db.scalar(select(Result.id)) is None
        assert (
            db.scalar(select(AuditRecord.id).where(AuditRecord.action == "result.recorded")) is None
        )
    assert counts(executable) == (1, 1, 1, 1, 1, 0)


def test_report_replay_stale_and_conflict(executable, monkeypatch):
    conclude = runner._conclude

    def verify(db, runtime, start, report):
        with pytest.raises(AccessDeniedError):
            conclude(
                db, runtime, start, replace(report, expected_version=report.expected_version + 1)
            )
        assert conclude(db, runtime, start, report) == "completed"
        assert conclude(db, runtime, start, report) == "completed"
        with pytest.raises(AccessDeniedError):
            conclude(db, runtime, start, replace(report, reason="conflict"))
        return "completed"

    monkeypatch.setattr(runner, "_conclude", verify)
    assert invoke(executable).disposition == "completed"
    assert counts(executable) == (1, 1, 1, 1, 1, 0)


@pytest.mark.parametrize("mask", range(7))
def test_total_audit_check_rejects_partial_attribution(executable, mask):
    reply = invoke(executable)
    _, sessions, _, _, _ = executable
    names = ("service_principal", "service_origin", "authority_basis")
    with pytest.raises(IntegrityError), sessions.begin() as db:
        db.execute(
            update(AuditRecord)
            .where(
                AuditRecord.action == "runtime_session.concluded",
                AuditRecord.subject_runtime_session_id == reply.session_id,
            )
            .values({name: None for i, name in enumerate(names) if not mask & (1 << i)})
        )


def test_nowait_with_independent_holder(executable, monkeypatch):
    execute = runner._execute_bound
    _, sessions, _, _, _ = executable

    def contend(db, capability):
        with sessions.begin() as holder:
            holder.scalar(
                select(RuntimeSession)
                .where(
                    RuntimeSession.id == capability._session_id,
                )
                .with_for_update()
            )
            return execute(db, capability)

    def forbidden(*args, **kwargs):
        pytest.fail("busy invocation dispatched")

    monkeypatch.setattr(runner, "_execute_bound", contend)
    monkeypatch.setattr(runner, "_ADAPTER", forbidden)
    assert invoke(executable).session_phase == "running"
    assert invoke(executable).status == StartStatus.REPLAY
    assert counts(executable) == (1, 1, 1, 0, 0, 1)


@pytest.mark.parametrize("field", contracts.SELECTOR_KEYS)
def test_whole_selector_refused_at_execution(executable, monkeypatch, field):
    execute = runner._execute_bound
    _, sessions, _, _, _ = executable

    def mismatched(db, capability):
        with sessions.begin() as change:
            transition = change.scalar(
                select(RuntimeStartTransition).where(
                    RuntimeStartTransition.session_id == capability._session_id,
                )
            )
            transition.e1_pin = transition.e1_pin | {field: "mismatch"}
        return execute(db, capability)

    def forbidden(*args, **kwargs):
        pytest.fail("mismatched selector dispatched")

    monkeypatch.setattr(runner, "_execute_bound", mismatched)
    monkeypatch.setattr(runner, "_ADAPTER", forbidden)
    assert invoke(executable).session_phase == "running"
    assert counts(executable) == (1, 1, 1, 0, 0, 1)


@pytest.mark.parametrize("mutation", ["duplicate", "unknown", "explicit_null"])
def test_projection_rejects_bad_definition_or_value(mutation):
    package = {"source": {"request": {"approval_required": None}}}
    rule = {
        "from": "source.request.approval_required",
        "to": "approval_required",
        "required": False,
    }
    rules = [rule]
    if mutation != "explicit_null":
        package = {"source": {"request": {"approval_required": False}}}
        rules.append(rule if mutation == "duplicate" else rule | {"to": "undeclared"})
    definition = {"version": "bizzi-projection/1", "source_format": "adw06-mvp-1", "rules": rules}
    with pytest.raises(ValueError):
        contracts.project(definition, "adw06-mvp-1", package, {})


def test_downgrade_refuses_binding(executable, monkeypatch):
    from sqlalchemy.exc import DBAPIError

    from tests.slice1_migration import migrate_d2_1, migrate_slice2a

    def interrupt(*args, **kwargs):
        raise RuntimeError("after start")

    monkeypatch.setattr(runner, "_execute_bound", interrupt)
    with pytest.raises(RuntimeError, match="after start"):
        invoke(executable)
    _, sessions, _, _, _ = executable
    with sessions.begin() as db:
        # Isolate a binding as the sole downgrade refusal criterion.
        row = db.scalar(select(RuntimeStartTransition))
        row.e1_pin = {k: v for k, v in row.e1_pin.items() if k != "provider_kind"}
        row.projection_definition = None
        row.projection_sha256 = None
        row.task_id, row.task_attempt_seq = None, None
        db.flush()
        with pytest.raises(DBAPIError, match="Downgrade would discard slice 2a evidence"):
            with db.connection().begin_nested():
                migrate_d2_1(db.connection())
                db.execute(update(Provider).values(kind="synthetic_no_call"))
                migrate_slice2a(db.connection())
        assert row.dispatch_invocation_id is not None


def test_audit_writers_reject_mixed_or_wrong_actor(executable):
    from app.core.actor_context import ServiceActorContext

    reply = invoke(executable)
    _, sessions, data, _, _ = executable
    alpha = ServiceActorContext(
        "platform_runtime_alpha",
        "trusted_runtime_runner",
        "adw05_b3_7",
        data.actor.workspace_id,
        reply.dispatch_invocation_id,
    )
    content = {"phase": ["running", "concluded"]}
    with sessions.begin() as db:
        runtime = db.get(RuntimeSession, reply.session_id)
        for action, actor, service in (
            ("runtime_session.concluded", data.actor, None),
            ("runtime_session.concluded", data.actor, alpha),
            ("runtime_session.started", None, alpha),
        ):
            with pytest.raises(ValueError):
                AuditService.record(
                    db,
                    subject=runtime,
                    action=action,
                    content=content,
                    expected_workspace_id=data.actor.workspace_id,
                    actor_context=actor,
                    service_context=service,
                )
        with pytest.raises(AccessDeniedError):
            AuditService.record(
                db,
                subject=runtime,
                action="runtime_session.concluded",
                content=content,
                expected_workspace_id=data.actor.workspace_id,
                service_context=replace(alpha, invocation_id=data.task_id),
            )
    assert counts(executable) == (1, 1, 1, 1, 1, 0)


def test_start_continuation_does_not_inherit_owner_on_replay(executable):
    from app.models import WorkspaceMembership

    reply = invoke(executable)
    assert reply.disposition == "completed"
    _, sessions, data, _, _ = executable
    with sessions.begin() as db:
        db.execute(
            delete(WorkspaceMembership).where(WorkspaceMembership.id == data.actor.membership_id)
        )
    with pytest.raises(AccessDeniedError):
        invoke(executable)
    assert counts(executable) == (1, 1, 1, 1, 1, 0)
