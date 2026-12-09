"""Approved synthetic Decision and Task outcome integration and safety checks."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from threading import Event as Signal
from uuid import uuid4

import pytest
from sqlalchemy import delete, event, inspect, select, text, update
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

from app.core.actor_context import ServiceActorContext
from app.core.errors import AccessDeniedError
from app.models import (
    AuditRecord,
    ContextPackage,
    Decision,
    Event,
    Result,
    ResultReview,
    RuntimeSession,
    RuntimeStartTransition,
    Task,
    TaskOutcomeRecord,
    WorkspaceMembership,
)
from app.services import decision_service as writer
from app.services import runtime_start_service as start_service
from app.services.audit_service import (
    AuditService,
    decision_audit_content,
    task_outcome_audit_content,
)
from app.services.runtime_adapter import AdapterReply
from app.services.task_outcome_service import _chain_head
from tests.slice1_migration import migrate_d2_4b, migrate_slice3b
from tests.test_slice1_runtime_start import scenario  # noqa: F401
from tests.test_slice2a_execution import executable, invoke  # noqa: F401


@pytest.fixture
def reviewed(executable):  # noqa: F811
    try:
        yield executable
    finally:
        _, sessions, data, _, _ = executable
        with sessions.begin() as db:
            for model in (TaskOutcomeRecord, Decision):
                db.execute(delete(model).where(model.workspace_id == data.actor.workspace_id))


def decide(fixture, result, *, outcome="approve", effect="complete", key="decision", **changes):
    engine, _, data, policy, _ = fixture
    args = {
        "task_id": data.task_id,
        "basis_result_id": result.result_id,
        "outcome": outcome,
        "task_effect": effect,
        "rationale": "synthetic rationale" if outcome != "approve" else None,
        "request_key": key,
    }
    actor = changes.pop("actor", data.actor)
    return writer.decide_and_close(engine, policy, actor, **(args | changes))


def _records(db, workspace):
    return [
        db.scalars(select(model).where(model.workspace_id == workspace)).all()
        for model in (Decision, TaskOutcomeRecord)
    ]


def _audits(db, workspace):
    return db.scalars(
        select(AuditRecord).where(
            AuditRecord.workspace_id == workspace,
            AuditRecord.action.in_(("decision.recorded", "task.outcome_recorded")),
        )
    ).all()


def test_approve_traces_exact_review_and_preserves_input(reviewed):
    reply = invoke(reviewed)
    assert reply.review_outcome == "passed"
    _, sessions, data, _, _ = reviewed
    with sessions() as db:
        snapshots = [
            db.execute(select(model.__table__).where(model.id == ident)).one()
            for model, ident in ((Result, reply.result_id), (ResultReview, reply.review_id))
        ]
        events = db.scalars(
            select(Event.id).where(Event.workspace_id == data.actor.workspace_id)
        ).all()
    result = decide(reviewed, reply)
    assert result.decision_state == "recorded" and result.recorded_phase == "completed"
    with sessions() as db:
        (decision,), (outcome,) = _records(db, data.actor.workspace_id)
        assert decision.id == result.decision_id == outcome.basis_decision_id
        assert decision.basis_result_id == reply.result_id
        assert decision.basis_review_id == reply.review_id
        assert decision.concerns_enterprise_object_id == data.source_id
        assert decision.approver_is_run_requester and decision.attribution_role == "approved_by"
        facts = writer.store.basis(
            db, data.actor.workspace_id, data.task_id, decision.basis_result_id
        )
        assert tuple(row.id for row in facts)[:3] == (
            reply.result_id,
            reply.review_id,
            reply.session_id,
        )
        assert facts[3].task_attempt_seq == outcome.basis_attempt_seq == 1
        assert facts[4].id == reply.package_id == facts[3].package_id
        assert outcome.previous_record_id is None and outcome.task_id == data.task_id
        assert outcome.phase_before == "active" and db.get(Task, data.task_id).phase == "completed"
        assert db.get(RuntimeSession, reply.session_id).phase == "concluded"
        assert snapshots == [
            db.execute(select(model.__table__).where(model.id == ident)).one()
            for model, ident in ((Result, reply.result_id), (ResultReview, reply.review_id))
        ]
        decision_event, terminal_event = db.scalars(
            select(Event)
            .where(Event.workspace_id == data.actor.workspace_id, Event.id.not_in(events))
            .order_by(Event.sequence)
        ).all()
        assert (decision_event.event_type, decision_event.subject_id, decision_event.task_id) == (
            "decision.approved",
            decision.id,
            data.task_id,
        )
        assert (terminal_event.event_type, terminal_event.subject_id, terminal_event.task_id) == (
            "task.completed",
            data.task_id,
            data.task_id,
        )
        assert decision_event.recorded_at == terminal_event.recorded_at
        assert decision_event.sequence < terminal_event.sequence
        rows = {audit.action: audit for audit in _audits(db, data.actor.workspace_id)}
        assert rows["decision.recorded"].subject_decision_id == decision.id
        assert rows["task.outcome_recorded"].subject_task_id == data.task_id
        assert rows["decision.recorded"].content == decision_audit_content(decision)
        assert rows["task.outcome_recorded"].content == task_outcome_audit_content(outcome)
        for audit in rows.values():
            assert (
                audit.actor_id == data.actor.actor_id
                and audit.membership_id == data.actor.membership_id
            )
    assert decide(reviewed, reply) == result
    assert decide(reviewed, reply, key="second").decision_state == "refused"
    assert decide(reviewed, reply, task_id=data.second_task_id).decision_state == "refused"
    assert invoke(reviewed, "after-close").session_id is None


def test_repeated_rework_then_reject_with_stable_replay(reviewed):
    first = invoke(reviewed)
    rework = dict(outcome="rework", effect="keep_active_rework")
    one = decide(reviewed, first, **rework, key="r1")
    assert one.recorded_phase == "active"
    second = invoke(reviewed, "s2")
    assert decide(reviewed, first, **rework, key="stale").decision_state == "refused"
    two = decide(reviewed, second, **rework, key="r2")
    assert two.recorded_phase == "active"
    third = invoke(reviewed, "s3")
    reject = decide(reviewed, third, outcome="reject", effect="cancel", key="deny")
    assert reject.recorded_phase == "cancelled"
    assert decide(reviewed, first, **rework, key="r1") == one
    assert (
        decide(reviewed, first, **rework, key="r1", rationale="changed").decision_state == "refused"
    )
    _, sessions, data, _, _ = reviewed
    with sessions() as db:
        decisions, history = _records(db, data.actor.workspace_id)
        chain = sorted(history, key=lambda x: x.basis_attempt_seq)
        assert [x.kind for x in chain] == ["rework_requested", "rework_requested", "cancelled"]
        assert [x.previous_record_id for x in chain] == [None, chain[0].id, chain[1].id]
        assert [x.basis_attempt_seq for x in chain] == [1, 2, 3]
        assert {x.attribution_role for x in decisions} == {"issued_by"}


@pytest.mark.parametrize(
    "case",
    [
        "failed_review",
        "later_start",
        "running",
        "failed_later",
        "no_call",
        "terminal",
        "null_source",
        "wrong_source",
        "wrong_task",
        "legacy",
        "review_task",
        "review_workspace",
        "no_requester",
        "effect",
        "bad_rationale",
    ],
)
def test_refusals_do_not_leave_decision_or_outcome(reviewed, monkeypatch, case):
    from app.models import Model, RuntimeStartTransition
    from app.services import runtime_execution_service as runner

    reply = invoke(reviewed)
    _, sessions, data, _, _ = reviewed
    req = {}
    if case in {"later_start", "running", "failed_later", "no_call"}:
        if case == "running":
            monkeypatch.setattr(runner, "_execute_bound", lambda *_: None)
        elif case == "failed_later":
            monkeypatch.setattr(runner, "_ADAPTER", lambda *_: AdapterReply(None, {}))
        elif case == "no_call":
            with sessions.begin() as db:
                db.get(Model, data.model_id).release = "no-call"
        assert invoke(reviewed, "later").session_id is not None
    with sessions.begin() as db:
        task = db.get(Task, data.task_id)
        review = db.get(ResultReview, reply.review_id)
        if case == "failed_review":
            review.outcome, review.reasons = "failed", ["risks_missing"]
        elif case == "terminal":
            task.phase = "completed"
        elif case in {"wrong_source", "null_source"}:
            task.source_object_id = (
                db.get(Task, data.second_task_id).source_object_id
                if case == "wrong_source"
                else None
            )
        elif case == "wrong_task":
            req["task_id"] = data.second_task_id
        elif case == "legacy":
            db.execute(
                update(RuntimeStartTransition)
                .where(RuntimeStartTransition.session_id == reply.session_id)
                .values(task_id=None, task_attempt_seq=None)
            )
        elif case == "review_task":
            review.task_id = data.second_task_id
        elif case == "review_workspace":
            req["actor"] = replace(data.actor, workspace_id=uuid4())
        elif case == "no_requester":
            db.execute(
                text(
                    "ALTER TABLE runtime_start_transitions ALTER COLUMN requester_id DROP NOT NULL"
                )
            )
            db.execute(
                update(RuntimeStartTransition)
                .where(RuntimeStartTransition.session_id == reply.session_id)
                .values(requester_id=None)
            )
        elif case == "effect":
            req["effect"] = "cancel"
        elif case == "bad_rationale":
            req |= dict(outcome="reject", effect="cancel", rationale="  ")
    try:
        assert decide(reviewed, reply, **req).decision_state == "refused"
        with sessions() as db:
            assert _records(db, data.actor.workspace_id) == [[], []]
            assert _audits(db, data.actor.workspace_id) == []
    finally:
        if case == "no_requester":
            with sessions.begin() as db:
                db.execute(
                    update(RuntimeStartTransition)
                    .where(RuntimeStartTransition.session_id == reply.session_id)
                    .values(requester_id=data.actor.actor_id)
                )
                db.execute(
                    text(
                        "ALTER TABLE runtime_start_transitions "
                        "ALTER COLUMN requester_id SET NOT NULL"
                    )
                )


@pytest.mark.parametrize("operation", ["decision.record", "task.record_outcome"])
def test_both_exact_permissions_required(reviewed, monkeypatch, operation):
    from app.core.authorization import AuthorizationService

    reply = invoke(reviewed)
    name = (
        "assert_decision_record" if operation == "decision.record" else "assert_task_record_outcome"
    )

    def deny(*args, **kwargs):
        raise AccessDeniedError()

    monkeypatch.setattr(AuthorizationService, name, deny)
    assert decide(reviewed, reply).decision_state == "refused"


def test_reissued_membership_and_non_human_refused(reviewed):
    reply = invoke(reviewed)
    _, sessions, data, _, _ = reviewed
    assert (
        decide(reviewed, reply, actor=replace(data.actor, actor_id=uuid4())).decision_state
        == "refused"
    )
    for principal in ("platform_runtime_alpha", "platform_review_validator"):
        actor = ServiceActorContext(principal, "trusted", "basis", data.actor.workspace_id, uuid4())
        assert decide(reviewed, reply, actor=actor).decision_state == "refused"
    assert decide(reviewed, reply).decision_state == "recorded"
    with sessions.begin() as db:
        db.execute(
            delete(WorkspaceMembership).where(WorkspaceMembership.id == data.actor.membership_id)
        )
    assert decide(reviewed, reply).decision_state == "refused"
    new_id = uuid4()
    with sessions.begin() as db:
        db.add(
            WorkspaceMembership(
                id=new_id,
                user_id=data.actor.actor_id,
                workspace_id=data.actor.workspace_id,
                role="owner",
            )
        )
    assert (
        decide(reviewed, reply, actor=replace(data.actor, membership_id=new_id)).decision_state
        == "refused"
    )


def test_current_owner_can_decide_even_if_not_run_requester(reviewed):
    reply = invoke(reviewed)
    _, sessions, data, _, _ = reviewed
    with sessions.begin() as db:
        db.execute(
            update(RuntimeStartTransition)
            .where(RuntimeStartTransition.session_id == reply.session_id)
            .values(requester_id=uuid4())
        )
    result = decide(reviewed, reply)
    with sessions() as db:
        assert db.get(Decision, result.decision_id).approver_is_run_requester is False


@pytest.mark.parametrize("case", ["decision.recorded", "task.outcome_recorded"])
def test_rollback_after_each_audit_flush(reviewed, monkeypatch, case):
    reply = invoke(reviewed)
    record = AuditService.record

    def fail(db, **kwargs):
        record(db, **kwargs)
        if kwargs["action"] == case:
            raise OSError("fixture: audit failure")

    monkeypatch.setattr(AuditService, "record", fail)
    assert decide(reviewed, reply).decision_state == "absent"
    _, sessions, data, _, _ = reviewed
    with sessions() as db:
        assert db.get(Task, data.task_id).phase == "active"
        assert _records(db, data.actor.workspace_id) == [[], []]
        assert not _audits(db, data.actor.workspace_id)


@pytest.mark.parametrize("case", ["lost_ack", "miss", "revoked"])
def test_resolver_is_read_only_without_row_locks(reviewed, monkeypatch, case):
    reply = invoke(reviewed)
    engine, sessions, data, _, _ = reviewed
    original = Session.commit
    mark = False
    statements = []

    def sql(_conn, _cursor, statement, _params, _context, _executemany):
        if mark:
            statements.append(statement.upper())

    def commit(db):
        nonlocal mark
        if case != "miss":
            original(db)
        if case == "revoked":
            with sessions.begin() as independent:
                independent.execute(
                    delete(WorkspaceMembership).where(
                        WorkspaceMembership.id == data.actor.membership_id
                    )
                )
        mark = True
        raise OSError("fixture: acknowledge unavailable")

    event.listen(engine, "before_cursor_execute", sql)
    try:
        with monkeypatch.context() as patch:
            patch.setattr(Session, "commit", commit)
            observed = decide(reviewed, reply)
    finally:
        event.remove(engine, "before_cursor_execute", sql)
    assert (
        observed.decision_state
        == {"lost_ack": "recorded", "miss": "unknown", "revoked": "refused"}[case]
    )
    assert statements[0] == "SET TRANSACTION READ ONLY"
    assert all(
        "FOR UPDATE" not in s and "FOR SHARE" not in s and "FOR NO KEY" not in s for s in statements
    )


def test_same_result_race_serializes_both_decisions(reviewed):
    reply = invoke(reviewed)
    with ThreadPoolExecutor() as pool:
        one = pool.submit(decide, reviewed, reply, key="one")
        two = pool.submit(decide, reviewed, reply, key="two")
        assert {one.result(timeout=12).decision_state, two.result(timeout=12).decision_state} == {
            "recorded",
            "refused",
        }
    _, sessions, data, _, _ = reviewed
    with sessions() as db:
        assert [len(rows) for rows in _records(db, data.actor.workspace_id)] == [1, 1]
        assert len(_audits(db, data.actor.workspace_id)) == 2


@pytest.mark.parametrize("first", ["start", "decision"])
def test_start_vs_decision_respect_shared_lock(reviewed, monkeypatch, first):
    original_result = invoke(reviewed)
    reached, release = Signal(), Signal()
    original = start_service._write_start if first == "start" else writer._act
    target = start_service if first == "start" else writer
    name = "_write_start" if first == "start" else "_act"

    def held(*args, **kwargs):
        reached.set()
        assert release.wait(10)
        return original(*args, **kwargs)

    monkeypatch.setattr(target, name, held)
    with ThreadPoolExecutor() as pool:

        def start():
            return invoke(reviewed, "race-start")

        def decision():
            return decide(reviewed, original_result)

        winner, contender = (start, decision) if first == "start" else (decision, start)
        left = pool.submit(winner)
        assert reached.wait(10)
        right = pool.submit(contender)
        release.set()
        outcomes = (left.result(timeout=15), right.result(timeout=15))
    started, decided = outcomes if first == "start" else outcomes[::-1]
    if first == "start":
        assert started.session_id is not None and decided.decision_state == "refused"
    else:
        assert started.session_id is None and decided.decision_state == "recorded"


def test_start_sequences_replay_other_task_and_collision(reviewed, monkeypatch):
    from app.services import runtime_execution_service as runner
    from tests.test_slice1_runtime_start import TOKEN

    reply = invoke(reviewed)
    assert invoke(reviewed).session_id == reply.session_id
    second = invoke(reviewed, "second")
    engine, sessions, data, policy, verifier = reviewed
    other = runner.start_and_execute(
        engine,
        policy,
        verifier,
        token=TOKEN,
        request_id="other",
        task_id=data.second_task_id,
        request_key="other-task",
    )
    third = invoke(reviewed, "third")
    with sessions() as db:
        for response, task_id, seq in [
            (reply, data.task_id, 1),
            (second, data.task_id, 2),
            (third, data.task_id, 3),
            (other, data.second_task_id, 1),
        ]:
            row = db.scalar(
                select(RuntimeStartTransition).where(
                    RuntimeStartTransition.session_id == response.session_id
                )
            )
            assert row.task_attempt_seq == seq and row.task_id == task_id
            assert db.get(RuntimeSession, response.session_id).task_id == task_id
        before = [
            db.scalars(select(m.id)).all() for m in (RuntimeSession, ContextPackage, AuditRecord)
        ]
    monkeypatch.setattr(start_service.start, "latest_attempt_seq", lambda *_: 0)

    def wrong_resolver(*args, **kwargs):
        pytest.fail("start sequence collision entered Decision resolver")

    monkeypatch.setattr(writer, "_resolve", wrong_resolver)
    assert invoke(reviewed, "collision").status == "refused"
    with sessions() as db:
        assert before == [
            db.scalars(select(m.id)).all() for m in (RuntimeSession, ContextPackage, AuditRecord)
        ]


@pytest.mark.parametrize("failure", ["cycle", "self_loop", "dangling", "foreign", "fork"])
def test_chain_rejects_malformed_history(failure):
    task, workspace = uuid4(), uuid4()
    root = TaskOutcomeRecord(
        id=uuid4(),
        task_id=task,
        workspace_id=workspace,
        basis_attempt_seq=1,
        phase_before="active",
        phase_after="active",
    )
    head = TaskOutcomeRecord(
        id=uuid4(),
        task_id=task,
        workspace_id=workspace,
        basis_attempt_seq=2,
        phase_before="active",
        phase_after="active",
        previous_record_id=root.id,
    )
    assert _chain_head([head, root]) is head and _chain_head([]) is None
    left, right = uuid4(), uuid4()
    if failure == "foreign":
        root.task_id = uuid4()
    elif failure == "fork":
        left_record = TaskOutcomeRecord(id=left, previous_record_id=root.id)
    elif failure == "dangling":
        head.previous_record_id = left
    elif failure == "self_loop":
        left_record = TaskOutcomeRecord(id=left, previous_record_id=left)
    else:
        left_record = TaskOutcomeRecord(id=left, previous_record_id=right)
        right_record = TaskOutcomeRecord(id=right, previous_record_id=left)
    records = [root, head]
    if failure in {"cycle", "self_loop", "fork"}:
        records.append(left_record)
    if failure == "cycle":
        records.append(right_record)
    with pytest.raises(AccessDeniedError):
        _chain_head(records)


@pytest.mark.parametrize(
    "case",
    [
        "decision_on_task",
        "legacy_on_decision",
        "no_actor",
        "no_member",
        "outcome_on_decision",
        "both",
        "none",
        "service",
    ],
)
def test_exact_audit_constraints_at_database(reviewed, case):
    reply = invoke(reviewed)
    recorded = decide(reviewed, reply)
    _, sessions, data, _, _ = reviewed
    base = dict(
        workspace_id=data.actor.workspace_id,
        action="decision.recorded",
        content={},
        subject_decision_id=recorded.decision_id,
        actor_id=data.actor.actor_id,
        membership_id=data.actor.membership_id,
    )
    invalid = {
        "decision_on_task": dict(subject_decision_id=None, subject_task_id=data.task_id),
        "legacy_on_decision": dict(action="task.updated"),
        "no_actor": dict(actor_id=None),
        "no_member": dict(membership_id=None),
        "outcome_on_decision": dict(action="task.outcome_recorded"),
        "both": dict(subject_task_id=data.task_id),
        "none": dict(subject_decision_id=None),
        "service": dict(service_principal="platform_review_validator"),
    }[case]
    with pytest.raises(IntegrityError), sessions.begin() as db:
        db.add(AuditRecord(**(base | invalid)))
        db.flush()


def test_prior_audit_and_legacy_terminal_task_survive_empty_round_trip(identity_db, owner_graph):
    _, workspace, _ = owner_graph
    conn = identity_db.connection()
    migrate_slice3b(conn)
    task = uuid4()
    conn.execute(
        text("INSERT INTO tasks (id,workspace_id,phase) VALUES (:id,:ws,'completed')"),
        {"id": task, "ws": workspace.id},
    )
    conn.execute(
        text(
            "INSERT INTO audit_records (id,workspace_id,action,content,subject_task_id)"
            " VALUES (:id,:ws,'fixture.prior','{}',:task)"
        ),
        {"id": uuid4(), "ws": workspace.id, "task": task},
    )
    query = text("SELECT * FROM audit_records WHERE action='fixture.prior'")
    prior = dict(conn.execute(query).mappings().one())
    migrate_slice3b(conn, upgrade=True)
    assert dict(conn.execute(query).mappings().one()) == prior | {
        "subject_decision_id": None,
        "subject_provider_id": None,
        "subject_model_id": None,
        "subject_workspace_provider_configuration_id": None,
        "subject_agent_configuration_id": None,
    }
    assert [f["referred_table"] for f in inspect(conn).get_foreign_keys("decisions")] == [
        "workspaces"
    ]
    migrate_slice3b(conn)
    assert conn.scalar(text("SELECT phase FROM tasks WHERE id=:id"), {"id": task}) == "completed"
    assert dict(conn.execute(query).mappings().one()) == prior
    migrate_slice3b(conn, upgrade=True)


@pytest.mark.parametrize(
    "occupied",
    ["decision", "outcome", "sequence", "task_id", "subject", "decision_action", "task_action"],
)
def test_downgrade_refuses_each_attributable_evidence_path(reviewed, occupied):
    reply = invoke(reviewed)
    assert decide(reviewed, reply).decision_state == "recorded"
    with reviewed[1].begin() as db:
        conn = db.connection()
        if occupied != "decision":
            db.execute(delete(Decision))
        if occupied != "outcome":
            db.execute(delete(TaskOutcomeRecord))
        if occupied in {"sequence", "task_id"}:
            conn.execute(
                text(
                    "ALTER TABLE runtime_start_transitions DROP CONSTRAINT "
                    "ck_runtime_start_transitions_task_attempt_pair"
                )
            )
            column = "task_id" if occupied == "sequence" else "task_attempt_seq"
            conn.execute(text(f"UPDATE runtime_start_transitions SET {column}=NULL"))
        else:
            db.execute(update(RuntimeStartTransition).values(task_id=None, task_attempt_seq=None))
        if occupied not in {"subject", "decision_action", "task_action"}:
            db.execute(
                delete(AuditRecord).where(
                    AuditRecord.action.in_(("decision.recorded", "task.outcome_recorded"))
                )
            )
        else:
            migrate_d2_4b(conn)
            conn.execute(
                text(
                    "ALTER TABLE audit_records DROP CONSTRAINT ck_audit_records_service_attribution"
                )
            )
            if occupied == "subject":
                conn.execute(text("DELETE FROM audit_records WHERE action='task.outcome_recorded'"))
                conn.execute(
                    text(
                        "UPDATE audit_records SET action='fixture.subject' "
                        "WHERE subject_decision_id IS NOT NULL"
                    )
                )
            elif occupied == "task_action":
                conn.execute(text("DELETE FROM audit_records WHERE action='decision.recorded'"))
            else:
                conn.execute(text("DELETE FROM audit_records WHERE action='task.outcome_recorded'"))
                conn.execute(
                    text(
                        "UPDATE audit_records SET subject_decision_id=NULL, "
                        "subject_task_id=:task WHERE action='decision.recorded'"
                    ),
                    {"task": reviewed[2].task_id},
                )
        with (
            pytest.raises(DBAPIError, match="would discard slice 3b evidence"),
            conn.begin_nested(),
        ):
            migrate_slice3b(conn)
        assert inspect(conn).has_table("decisions")
        db.rollback()


def test_migration_lock_timeout_preserves_schema(reviewed):
    engine = reviewed[0]
    with engine.begin() as holder, engine.begin() as conn:
        holder.execute(text("LOCK TABLE decisions IN ACCESS SHARE MODE"))
        with pytest.raises(DBAPIError) as failure, conn.begin_nested():
            migrate_slice3b(conn)
        assert failure.value.orig.sqlstate == "55P03"
        assert inspect(conn).has_table("task_outcome_records")


@pytest.mark.parametrize("case", ["detached", "transient", "deleted", "wrong_workspace", "payload"])
def test_decision_audit_requires_exact_persisted_subject(reviewed, case):
    reply = invoke(reviewed)
    decided = decide(reviewed, reply)
    _, sessions, data, _, _ = reviewed
    with sessions.begin() as db:
        row = db.get(Decision, decided.decision_id)
        content = decision_audit_content(row)
        workspace = data.actor.workspace_id
        if case == "detached":
            db.expunge(row)
        elif case == "transient":
            row = Decision(id=row.id, workspace_id=workspace)
        elif case == "deleted":
            db.delete(row)
        elif case == "wrong_workspace":
            workspace = uuid4()
        else:
            content["rationale"] = [None, "must never appear"]
        with pytest.raises(ValueError):
            AuditService.record(
                db,
                subject=row,
                action="decision.recorded",
                actor_context=data.actor,
                expected_workspace_id=workspace,
                content=content,
            )
        db.rollback()


@pytest.mark.parametrize("bad", [{"outcome": "reject"}, {"attribution_role": "issued_by"}])
def test_decision_role_and_rationale_checks(reviewed, bad):
    reply = invoke(reviewed)
    result = decide(reviewed, reply)
    with pytest.raises(IntegrityError), reviewed[1].begin() as db:
        db.execute(update(Decision).where(Decision.id == result.decision_id).values(**bad))


def test_snapshot_resolution_while_decision_in_flight(reviewed, monkeypatch):
    reply = invoke(reviewed)
    engine, _, data, policy, _ = reviewed
    real = writer._record_task_outcome
    ready, finish = Signal(), Signal()

    def hold(*args, **kwargs):
        row = real(*args, **kwargs)
        ready.set()
        assert finish.wait(10)
        return row

    monkeypatch.setattr(writer, "_record_task_outcome", hold)
    req = writer._request(data.task_id, reply.result_id, "approve", "complete", None, "decision")
    with ThreadPoolExecutor() as pool:
        running = pool.submit(decide, reviewed, reply)
        try:
            assert ready.wait(10)
            resolved = writer._resolve(engine, policy, data.actor, req)
            assert resolved.decision_state == "unknown" and resolved.decision_id is None
        finally:
            finish.set()
        assert running.result(timeout=12).decision_state == "recorded"


def test_resolver_revocation_after_snapshot_uses_one_consistent_view(reviewed, monkeypatch):
    reply = invoke(reviewed)
    committed = decide(reviewed, reply)
    engine, sessions, data, policy, _ = reviewed
    req = writer._request(data.task_id, reply.result_id, "approve", "complete", None, "decision")
    authorize = writer._authorize

    def revoke_after_read(db, actor):
        authorize(db, actor)
        with sessions.begin() as writer_db:
            writer_db.execute(
                delete(WorkspaceMembership).where(
                    WorkspaceMembership.id == data.actor.membership_id
                )
            )

    with monkeypatch.context() as patch:
        patch.setattr(writer, "_authorize", revoke_after_read)
        assert writer._resolve(engine, policy, data.actor, req) == committed
    assert writer._resolve(engine, policy, data.actor, req).decision_state == "refused"


def test_venue_refusal_before_any_sql(reviewed):
    from app.core.preproduction_guard import ExecutionPolicy

    reply = invoke(reviewed)
    engine, _, data, _, _ = reviewed
    denied = ExecutionPolicy("ci_compose")
    req = writer._request(data.task_id, reply.result_id, "approve", "complete", None, "decision")

    def unexpected(*args):
        pytest.fail("database statement before business-session admission")

    event.listen(engine, "before_cursor_execute", unexpected)
    try:
        assert writer._resolve(engine, denied, data.actor, req).decision_state == "refused"
        observed = writer.decide_and_close(
            engine,
            denied,
            data.actor,
            task_id=data.task_id,
            basis_result_id=reply.result_id,
            outcome="approve",
            task_effect="complete",
            rationale=None,
            request_key="decision",
        )
        assert observed.decision_state == "refused"
    finally:
        event.remove(engine, "before_cursor_execute", unexpected)
