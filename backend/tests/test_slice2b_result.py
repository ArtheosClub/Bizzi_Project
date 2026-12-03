"""WP28 scope rev3: admitted write, read-only replay and failure boundaries."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event
from uuid import uuid4

import pytest
from sqlalchemy import delete, inspect, select, text, update
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AccessDeniedError
from app.models import (
    AuditRecord,
    Result,
    ResultReview,
    RuntimeOutputHandoff,
    RuntimeSession,
    RuntimeStartIdempotency,
    RuntimeStartTransition,
    Task,
    WorkspaceMembership,
)
from app.models.event import Event as DomainEvent
from app.services import runtime_result_service as writer
from app.services import runtime_start_service as start_service
from app.services.audit_service import AuditService
from app.services.runtime_contracts import digest
from app.services.runtime_start_service import StartStatus
from tests.slice1_migration import migrate_slice2b, migrate_slice3a, migrate_slice3b
from tests.test_slice1_runtime_start import TOKEN, scenario  # noqa: F401
from tests.test_slice2a_execution import executable, invoke  # noqa: F401


def observe(fixture):
    _, sessions, data, _, _ = fixture
    with sessions() as db:
        workspace = data.actor.workspace_id
        results = db.scalars(select(Result).where(Result.workspace_id == workspace)).all()
        audit = db.scalars(
            select(AuditRecord).where(
                AuditRecord.workspace_id == workspace, AuditRecord.action == "result.recorded"
            )
        ).all()
        return results, audit


def test_fresh_recording_preserves_task_and_handoff(executable):  # noqa: F811
    _, sessions, data, _, _ = executable
    with sessions() as db:
        task_before = tuple(db.execute(select(Task.__table__).where(Task.id == data.task_id)).one())
        events_before = db.scalars(
            select(DomainEvent.id).where(
                DomainEvent.workspace_id == data.actor.workspace_id,
            )
        ).all()
    reply = invoke(executable)
    assert reply.result_state == "recorded" and reply.result_id is not None
    result, audit = (rows[0] for rows in observe(executable))
    with sessions() as db:
        stored_session = db.get(RuntimeSession, reply.session_id)
        output = db.scalar(
            select(RuntimeOutputHandoff).where(
                RuntimeOutputHandoff.session_id == reply.session_id,
            )
        )
        start = db.scalar(
            select(RuntimeStartTransition).where(
                RuntimeStartTransition.session_id == reply.session_id,
            )
        )
        assert stored_session.phase == "concluded" and stored_session.state_version == 2
        assert result.source_session_id == stored_session.id
        assert result.agent_definition_id == stored_session.agent_definition_id
        assert str(result.agent_definition_id) == start.e1_pin["agent_definition_id"]
        assert result.content == output.content and result.content_sha256 == digest(output.content)
        assert result.task_id == data.task_id and result.workspace_id == data.actor.workspace_id
        assert result.recording_invocation_id != reply.dispatch_invocation_id
        assert result.id == reply.result_id == audit.subject_result_id
        assert result.recorder_principal == audit.service_principal == "platform_runtime_alpha"
        assert audit.actor_id is audit.membership_id is None
        assert set(audit.content) == {"result_id", "source_session_id", "content_sha256"}
        assert (
            tuple(db.execute(select(Task.__table__).where(Task.id == data.task_id)).one())
            == task_before
        )
        emitted = db.scalars(
            select(DomainEvent)
            .where(
                DomainEvent.workspace_id == data.actor.workspace_id,
                DomainEvent.id.not_in(events_before),
            )
            .order_by(DomainEvent.sequence)
        ).all()
        assert [(row.event_type, row.subject_id) for row in emitted] == [
            ("runtime_session.started", stored_session.id),
            ("runtime_session.completed", stored_session.id),
            ("result.produced", result.id),
            ("result.review_passed", result.id),
        ]
    replay = invoke(executable)
    assert replay.status == StartStatus.REPLAY and replay.result_id == result.id
    assert replay.result_state is None and [len(x) for x in observe(executable)] == [1, 1]


def test_writer_replay_and_conflict(executable):  # noqa: F811
    reply = invoke(executable)
    _, sessions, data, _, _ = executable
    with pytest.raises(AccessDeniedError):
        writer._record_result(
            sessions, writer._Continuation(data.actor.workspace_id, reply.session_id, uuid4())
        )
    proof = writer._continue_after_commit(data.actor.workspace_id, reply.session_id)
    replay = writer._record_result(sessions, proof)
    assert replay.result_id == reply.result_id and replay._fresh is None
    with pytest.raises(AccessDeniedError):
        writer._record_result(sessions, proof)
    with sessions.begin() as db:
        db.execute(
            update(Result).where(Result.id == reply.result_id).values(content_sha256="0" * 64)
        )
    outcome = writer._record_result(
        sessions, writer._continue_after_commit(data.actor.workspace_id, reply.session_id)
    )
    assert outcome.state == "unknown" and outcome.result_id is None
    assert [len(x) for x in observe(executable)] == [1, 1]


@pytest.mark.parametrize("field", ["task_id", "session_id", "package_id"])
def test_tampered_handoff_refs_are_refused(executable, monkeypatch, field):  # noqa: F811
    _, sessions, _, _, _ = executable
    original = writer._read_bound

    def corrupt(db, proof, *, lock):
        with sessions.begin() as independent:
            output = independent.scalar(
                select(RuntimeOutputHandoff).where(
                    RuntimeOutputHandoff.session_id == proof.session_id,
                )
            )
            output.content = output.content | {field: str(uuid4())}
        return original(db, proof, lock=lock)

    monkeypatch.setattr(writer, "_read_bound", corrupt)
    reply = invoke(executable)
    assert reply.disposition == "completed" and reply.result_id is None
    assert observe(executable) == ([], [])


def test_two_recorders_race_on_named_constraint(executable, monkeypatch):  # noqa: F811
    _, sessions, data, _, _ = executable
    mint = writer._continue_after_commit
    record = writer._record_result
    from app.services import runtime_execution_service as runner

    monkeypatch.setattr(
        runner, "_record_result", lambda *_: writer.RecordingOutcome(writer.ResultState.UNKNOWN)
    )
    reply = invoke(executable)
    original_lookup = writer._lookup
    barrier = Barrier(2, timeout=10)

    def contend(db, continuation, read):
        found = original_lookup(db, continuation, read)
        if found is None:
            barrier.wait()
        return found

    monkeypatch.setattr(writer, "_lookup", contend)
    proofs = [mint(data.actor.workspace_id, reply.session_id) for _ in range(2)]
    with ThreadPoolExecutor() as pool:
        outcomes = list(pool.map(lambda proof: record(sessions, proof), proofs))
    assert outcomes[0] == outcomes[1]
    assert outcomes[0].state == "recorded" and outcomes[0].result_id is not None
    assert sum(outcome._fresh is not None for outcome in outcomes) == 1
    assert [len(x) for x in observe(executable)] == [1, 1]
    with sessions() as db:
        events = db.scalars(
            select(DomainEvent).where(
                DomainEvent.workspace_id == data.actor.workspace_id,
                DomainEvent.event_type == "result.produced",
            )
        ).all()
        assert [row.subject_id for row in events] == [outcomes[0].result_id]


def test_unrelated_integrity_failure_fails_closed(executable, monkeypatch):  # noqa: F811
    _, sessions, _, _, _ = executable
    first = invoke(executable)
    insert = writer.store.add

    def violate_other_constraint(db, row):
        row.id = first.result_id
        insert(db, row)

    def forbidden(*args, **kwargs):
        pytest.fail("unrelated integrity failure was treated as a replay")

    monkeypatch.setattr(writer.store, "add", violate_other_constraint)
    monkeypatch.setattr(writer, "_resolve", forbidden)
    second = invoke(executable, "unrelated-integrity")
    assert second.disposition == "completed" and second.result_id is None
    assert [len(x) for x in observe(executable)] == [1, 1]
    with sessions() as db:
        assert db.get(RuntimeSession, second.session_id).phase == "concluded"


def test_verified_rollback_and_new_start_after_w3(executable, monkeypatch):  # noqa: F811
    original = AuditService.record

    def late_failure(db, **kwargs):
        original(db, **kwargs)
        if kwargs["action"] == "result.recorded":
            raise RuntimeError("synthetic Result rollback")

    monkeypatch.setattr(AuditService, "record", late_failure)
    absent = invoke(executable)
    assert absent.disposition == "completed" and absent.result_state == "absent"
    assert absent.result_id is None and observe(executable) == ([], [])
    assert absent.review_state == "not_attempted" and absent.review_id is None
    replay = invoke(executable)
    assert replay.status == StartStatus.REPLAY and replay.result_id is None
    assert observe(executable) == ([], [])
    monkeypatch.setattr(AuditService, "record", original)
    fresh = invoke(executable, "next-session")
    assert fresh.session_id != absent.session_id and fresh.result_state == "recorded"
    assert [len(x) for x in observe(executable)] == [1, 1]


@pytest.mark.parametrize("lookup_fails", [False, True])
def test_lost_ack_after_actual_result_commit(executable, monkeypatch, lookup_fails):  # noqa: F811
    commit = Session.commit

    def lose_ack(db):
        commit(db)
        raise RuntimeError("synthetic lost acknowledgement")

    read_bound = writer._read_bound

    def lookup(db, proof, *, lock):
        if not lock and lookup_fails:
            raise RuntimeError("synthetic read failure")
        return read_bound(db, proof, lock=lock)

    monkeypatch.setattr(Session, "commit", lose_ack)
    monkeypatch.setattr(writer, "_read_bound", lookup)
    reply = invoke(executable)
    assert reply.result_state == ("unknown" if lookup_fails else "recorded")
    assert reply.review_state == "not_attempted" and reply.review_id is None
    replay = invoke(executable)
    assert replay.result_id is not None and [len(x) for x in observe(executable)] == [1, 1]
    assert reply.result_id == (None if lookup_fails else replay.result_id)


def test_first_lookup_misses_result_writer_still_in_flight(executable, monkeypatch):  # noqa: F811
    ready, finish = Event(), Event()
    _, sessions, _, _, _ = executable
    seen = []
    insert = writer._insert

    def hold(db, proof, bound):
        result_id = insert(db, proof, bound)
        seen.append((proof, result_id))
        ready.set()
        assert finish.wait(10)
        return result_id

    monkeypatch.setattr(writer, "_insert", hold)
    with ThreadPoolExecutor() as pool:
        future = pool.submit(invoke, executable)
        try:
            assert ready.wait(10)
            observed = writer._resolve(sessions, seen[0][0])
            assert observed.state == "unknown" and observed.result_id is None
            assert observe(executable) == ([], []) and len(seen) == 1
        finally:
            finish.set()
        assert future.result(timeout=10).result_id == seen[0][1]
    assert invoke(executable).result_id == seen[0][1]
    assert [len(x) for x in observe(executable)] == [1, 1]


def test_s4d_scope_expiry_conflict_and_revoked_owner(executable):  # noqa: F811
    original = invoke(executable)
    _, sessions, data, _, _ = executable
    assert invoke(executable).result_id == original.result_id
    with sessions.begin() as db:
        db.execute(
            update(RuntimeStartIdempotency)
            .where(
                RuntimeStartIdempotency.session_id == original.session_id,
            )
            .values(expires_at=text("now() - interval '1 minute'"))
        )
    assert invoke(executable).status == StartStatus.EXPIRED
    with sessions.begin() as db:
        db.execute(
            update(RuntimeStartIdempotency)
            .where(
                RuntimeStartIdempotency.session_id == original.session_id,
            )
            .values(expires_at=text("now() + interval '1 minute'"), task_id=data.second_task_id)
        )
    conflict = invoke(executable)
    assert conflict.status == StartStatus.CONFLICT and conflict.result_id is None
    with sessions.begin() as db:
        db.execute(
            delete(WorkspaceMembership).where(WorkspaceMembership.id == data.actor.membership_id)
        )
    with pytest.raises(AccessDeniedError):
        invoke(executable)
    assert [len(x) for x in observe(executable)] == [1, 1]


@pytest.mark.parametrize("mask", range(7))
def test_result_audit_check_rejects_all_null_and_each_partial_mask(executable, mask):  # noqa: F811
    reply = invoke(executable)
    _, sessions, _, _, _ = executable
    attributes = ("service_principal", "service_origin", "authority_basis")
    with pytest.raises(IntegrityError), sessions.begin() as db:
        db.execute(
            update(AuditRecord)
            .where(AuditRecord.subject_result_id == reply.result_id)
            .values(
                {name: None for index, name in enumerate(attributes) if not mask & (1 << index)},
            )
        )


@pytest.mark.parametrize("kind", ["human", "wrong_subject", "wrong_action", "no_subject", "mixed"])
def test_result_audit_check_rejects_mixed_branches_and_subjects(executable, kind):  # noqa: F811
    reply = invoke(executable)
    _, sessions, data, _, _ = executable
    values = {
        "human": {"actor_id": data.actor.actor_id, "membership_id": data.actor.membership_id},
        "wrong_subject": {
            "subject_result_id": None,
            "subject_runtime_session_id": reply.session_id,
        },
        "wrong_action": {"action": "runtime_session.concluded"},
        "no_subject": {"subject_result_id": None},
        "mixed": {"subject_task_id": data.task_id},
    }[kind]
    with pytest.raises(IntegrityError), sessions.begin() as db:
        db.execute(
            update(AuditRecord)
            .where(AuditRecord.subject_result_id == reply.result_id)
            .values(values)
        )


def test_migration_preserves_historical_audit_and_result_fk_contract(identity_db, owner_graph):
    user, workspace, _ = owner_graph
    connection = identity_db.connection()
    migrate_slice2b(connection)
    row_id = uuid4()
    connection.execute(
        text(
            "INSERT INTO audit_records (id,workspace_id,action,content,subject_user_id) "
            "VALUES (:id,:ws,'legacy.fixture','{}',:user)"
        ),
        {"id": row_id, "ws": workspace.id, "user": user.id},
    )
    query = text("SELECT * FROM audit_records WHERE id=:id")
    before = dict(connection.execute(query, {"id": row_id}).mappings().one())
    migrate_slice2b(connection, upgrade=True)
    assert dict(connection.execute(query, {"id": row_id}).mappings().one()) == before | {
        "subject_result_id": None
    }
    foreign = inspect(connection).get_foreign_keys("results")
    assert {tuple(key["constrained_columns"]) for key in foreign} == {
        ("workspace_id",),
        ("task_id",),
    }
    rule = connection.scalar(
        text("SELECT confdeltype FROM pg_constraint WHERE conname='fk_results_task_id_tasks'")
    )
    assert rule == "a"


def test_downgrade_refuses_result_or_its_audit(executable):  # noqa: F811
    reply = invoke(executable)
    _, sessions, _, _, _ = executable
    with sessions.begin() as db:
        db.execute(update(RuntimeStartTransition).where(
            RuntimeStartTransition.session_id == reply.session_id
        ).values(task_id=None, task_attempt_seq=None))
        db.execute(
            delete(AuditRecord).where(AuditRecord.subject_result_review_id == reply.review_id)
        )
        db.execute(delete(ResultReview).where(ResultReview.id == reply.review_id))
        for remove in (None, Result):
            if remove is not None:
                db.execute(delete(remove).where(remove.id == reply.result_id))
            with pytest.raises(DBAPIError, match="Downgrade would discard slice 2b evidence"):
                with db.connection().begin_nested():
                    migrate_slice2b(db.connection())
        db.execute(delete(AuditRecord).where(AuditRecord.subject_result_id == reply.result_id))


def test_early_start_failure_precedes_binding(executable, monkeypatch):  # noqa: F811
    _, sessions, data, _, _ = executable

    def fail(*args, **kwargs):
        raise RuntimeError("early start rollback")

    monkeypatch.setattr(start_service, "create_package", fail)
    with pytest.raises(RuntimeError, match="early start rollback"):
        invoke(executable)
    with sessions() as db:
        assert (
            db.scalar(
                select(RuntimeSession).where(RuntimeSession.workspace_id == data.actor.workspace_id)
            )
            is None
        )
    assert observe(executable) == ([], [])


def test_legacy_entry_refuses_executable_selector(executable):  # noqa: F811
    engine, _, data, policy, verifier = executable
    reply = start_service.start_attempt(
        engine,
        policy,
        verifier,
        token=TOKEN,
        request_id="legacy",
        task_id=data.task_id,
        request_key="legacy",
    )
    assert reply.status == StartStatus.REFUSED and observe(executable) == ([], [])


def test_runner_denies_other_workspace_task_and_non_owner(executable):  # noqa: F811
    from app.models import User, Workspace
    from app.services import runtime_execution_service as runner

    engine, sessions, data, policy, verifier = executable
    with sessions.begin() as db:
        outsider = User(auth_issuer="synthetic-other", auth_subject=str(uuid4()))
        db.add(outsider)
        db.flush()
        foreign = Workspace(owner_id=outsider.id, name="Synthetic foreign")
        db.add(foreign)
        db.flush()
        foreign_id, outside_user = foreign.id, outsider.id
        row = Task(workspace_id=foreign.id, phase="active")
        db.add(row)
        db.flush()
        foreign_task = row.id
    try:
        with pytest.raises(AccessDeniedError):
            runner.start_and_execute(
                engine,
                policy,
                verifier,
                token=TOKEN,
                request_id="foreign",
                task_id=foreign_task,
                request_key="foreign",
            )
        with sessions.begin() as db:
            db.execute(
                update(Workspace)
                .where(Workspace.id == data.actor.workspace_id)
                .values(owner_id=outside_user)
            )
        with pytest.raises(AccessDeniedError):
            invoke(executable)
        assert observe(executable) == ([], [])
    finally:
        with sessions.begin() as db:
            db.execute(
                update(Workspace)
                .where(Workspace.id == data.actor.workspace_id)
                .values(owner_id=data.actor.actor_id)
            )
            db.execute(delete(Task).where(Task.id == foreign_task))
            db.execute(delete(Workspace).where(Workspace.id == foreign_id))
            db.execute(delete(User).where(User.id == outside_user))


def test_real_v1_rows_replay_after_wp28_upgrade(scenario):  # noqa: F811
    from tests.slice1_migration import migrate_slice2a

    _, sessions, data, _, _ = scenario
    with sessions.begin() as db:
        conn = db.connection()
        migrate_slice2a(conn)
        ids = {
            "sid": uuid4(),
            "pid": uuid4(),
            "start": uuid4(),
            "key": uuid4(),
            "ws": data.actor.workspace_id,
            "task": data.task_id,
            "agent": data.definition_id,
            "source": data.source_id,
            "owner": data.actor.actor_id,
            "membership": data.actor.membership_id,
        }
        conn.execute(
            text(
                "INSERT INTO runtime_sessions "
                "(id,workspace_id,task_id,agent_definition_id,phase,state_version) "
                "VALUES (:sid,:ws,:task,:agent,'running',1)"
            ),
            ids,
        )
        conn.execute(
            text(
                "INSERT INTO context_packages "
                "(id,workspace_id,task_id,source_id,format_version,content) "
                "VALUES (:pid,:ws,:task,:source,'adw06-mvp-1','{}')"
            ),
            ids,
        )
        conn.execute(
            text(
                "INSERT INTO runtime_start_transitions "
                "(id,workspace_id,session_id,package_id,to_phase,reason,request_id,authority_basis,"
                "requester_id,effective_actor_id,state_version,e1_pin) "
                "VALUES (:start,:ws,:sid,:pid,'running','human_requested_start','v1',"
                "'q07_workspace_owner',:owner,:owner,1,'{}')"
            ),
            ids,
        )
        conn.execute(
            text(
                "INSERT INTO runtime_start_idempotency "
                "(id,workspace_id,requester_id,membership_id,authority_basis,request_key,task_id,"
                "operation,effect_version,created_at,expires_at,material_evidence,session_id) "
                "VALUES (:key,:ws,:owner,:membership,'q07_workspace_owner','v1-key',:task,"
                "'runtime_session.start','runtime_session.start/v1',now(),"
                "now()+interval '1 hour','{}',:sid)"
            ),
            ids,
        )
        migrate_slice2a(conn, upgrade=True)
        migrate_slice2b(conn, upgrade=True)
        migrate_slice3a(conn, upgrade=True)
        migrate_slice3b(conn, upgrade=True)
    reply = invoke(scenario, "v1-key")
    assert reply.status == StartStatus.REPLAY and reply.session_id == ids["sid"]
    assert reply.result_id is None and reply.dispatch_invocation_id is None
    with sessions() as db:
        stored = db.scalar(
            select(RuntimeStartTransition).where(RuntimeStartTransition.session_id == ids["sid"])
        )
        assert stored.projection_definition is None and stored.e1_pin == {}


def test_result_store_has_no_update_or_delete_surface():
    import ast
    from pathlib import Path
    from types import FunctionType

    public = {
        k
        for k, v in vars(writer.store).items()
        if isinstance(v, FunctionType)
        and v.__module__ == writer.store.__name__
        and not k.startswith("_")
    }
    assert public == {"source", "source_facts", "find", "add"}
    for module in (writer, writer.store):
        tree = ast.parse(Path(module.__file__).read_text())
        assert not any(
            isinstance(n, ast.Call)
            and (
                isinstance(n.func, ast.Attribute)
                and n.func.attr in {"delete", "update"}
                or isinstance(n.func, ast.Name)
                and n.func.id in {"delete", "update"}
            )
            for n in ast.walk(tree)
        )


@pytest.mark.parametrize("case", ["running", "failed", "missing", "wrong_format", "pin", "foreign"])
def test_recorder_refuses_wrong_source(executable, monkeypatch, case):  # noqa: F811
    from app.services import runtime_execution_service as runner

    _, sessions, data, _, _ = executable
    record = writer._record_result
    monkeypatch.setattr(
        runner, "_record_result", lambda *_: writer.RecordingOutcome(writer.ResultState.UNKNOWN)
    )
    reply = invoke(executable)
    workspace = data.actor.workspace_id
    with sessions.begin() as db:
        runtime = db.get(RuntimeSession, reply.session_id)
        output = db.scalar(
            select(RuntimeOutputHandoff).where(RuntimeOutputHandoff.session_id == reply.session_id)
        )
        start = db.scalar(
            select(RuntimeStartTransition).where(
                RuntimeStartTransition.session_id == reply.session_id
            )
        )
        if case == "running":
            runtime.phase, runtime.disposition = "running", None
        elif case == "failed":
            runtime.disposition = "failed"
        elif case == "missing":
            db.delete(output)
        elif case == "wrong_format":
            output.format_version = "unknown"
        elif case == "pin":
            start.e1_pin = start.e1_pin | {"agent_definition_id": str(uuid4())}
        else:
            workspace = uuid4()
    outcome = record(sessions, writer._continue_after_commit(workspace, reply.session_id))
    assert outcome.result_id is None and observe(executable) == ([], [])


def test_exact_result_audit_subject_validation(executable):  # noqa: F811
    from app.core.actor_context import ServiceActorContext

    reply = invoke(executable)
    _, sessions, data, _, _ = executable
    with sessions.begin() as db:
        result = db.get(Result, reply.result_id)
        actor = ServiceActorContext(
            result.recorder_principal,
            result.recorder_origin,
            result.authority_basis,
            result.workspace_id,
            result.recording_invocation_id,
        )
        content = {
            "result_id": [None, str(result.id)],
            "source_session_id": [None, str(result.source_session_id)],
            "content_sha256": [None, result.content_sha256],
        }

        def attempt(subject, workspace=data.actor.workspace_id):
            AuditService.record(
                db,
                subject=subject,
                action="result.recorded",
                content=content,
                expected_workspace_id=workspace,
                service_context=actor,
            )

        with pytest.raises(TypeError):
            attempt(object())
        with pytest.raises(ValueError):
            attempt(Result())
        with pytest.raises(ValueError):
            attempt(result, uuid4())
        db.expunge(result)
        with pytest.raises(ValueError):
            attempt(result)
        result = db.get(Result, reply.result_id)
        db.delete(result)
        with pytest.raises(ValueError):
            attempt(result)
        db.rollback()
    with sessions.begin() as db:
        result = db.get(Result, reply.result_id)
        db.execute(delete(ResultReview).where(ResultReview.result_id == result.id))
        db.execute(
            delete(Result)
            .where(Result.id == reply.result_id)
            .execution_options(synchronize_session=False)
        )
        with pytest.raises(ValueError, match="missing from its Workspace"):
            attempt(result)
        db.rollback()
    assert [len(x) for x in observe(executable)] == [1, 1]
