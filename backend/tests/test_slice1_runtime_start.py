"""Approved synthetic P1 acceptance and real-connection overlap evidence."""

import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Event as Barrier
from uuid import UUID, uuid4

import pytest
from alembic.config import Config
from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext, MigrationStep
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, delete, func, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from app.core.actor_context import ActorContext
from app.core.errors import AccessDeniedError
from app.core.preproduction_guard import POLICY_KEY, require_engine
from app.models import (
    AgentConfiguration,
    AgentDefinition,
    AuditRecord,
    BusinessRequestIdempotency,
    ContextPackage,
    EnterpriseObject,
    Event,
    Model,
    Provider,
    RuntimeSession,
    RuntimeStartIdempotency,
    RuntimeStartTransition,
    Task,
    User,
    Workspace,
    WorkspaceMembership,
    WorkspaceProviderConfiguration,
)
from app.schemas.business_request_intake import BusinessRequestInput
from app.services import runtime_start_service as service
from app.services.agent_definition_service import create_agent_definition
from app.services.audit_actions import CONTEXT_PACKAGE_CREATED, RUNTIME_SESSION_STARTED
from app.services.audit_service import AuditService
from app.services.business_request_intake_service import BusinessRequestIntakeService
from app.services.enterprise_object_service import EnterpriseObjectService
from app.services.runtime_start_service import StartStatus
from tests.slice1_migration import migrate_d2_2, migrate_d2_4b

TOKEN = "synthetic-test-token"
START_MODELS = (ContextPackage, RuntimeSession, RuntimeStartTransition, RuntimeStartIdempotency)
ACTIONS = (CONTEXT_PACKAGE_CREATED, RUNTIME_SESSION_STARTED)


@dataclass
class Fixture:
    actor: ActorContext
    task_id: UUID
    second_task_id: UUID
    source_id: UUID
    definition_id: UUID
    provider_id: UUID
    model_id: UUID


def _scenario_engine(execution_policy, request):
    engine = create_engine(os.environ["DATABASE_URL"])
    require_engine(engine, execution_policy)
    case = getattr(getattr(request.node, "callspec", None), "params", {}).get("case")
    legacy_case = ("ambiguous", "test_selection_and_resolution_fail_closed")
    if (case, request.node.originalname) != legacy_case:
        request.addfinalizer(engine.dispose)
        return engine
    schema = f"legacy_catalog_{uuid4().hex}"
    with engine.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    legacy = create_engine(
        os.environ["DATABASE_URL"], connect_args={"options": f"-c search_path={schema}"},
    )
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    script = ScriptDirectory.from_config(config)
    revisions = list(reversed(list(script.walk_revisions(base="base", head="wp31_01"))))

    def cleanup():
        legacy.dispose()
        with engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        engine.dispose()

    request.addfinalizer(cleanup)
    with legacy.begin() as connection:
        steps = [MigrationStep.upgrade_from_script(script.revision_map, rev) for rev in revisions]
        context = MigrationContext.configure(connection, opts={"fn": lambda heads, ctx: steps})
        with Operations.context(context):
            context.run_migrations()
    return legacy


@pytest.fixture
def scenario(execution_policy, verifier, request):
    engine = _scenario_engine(execution_policy, request)
    sessions = sessionmaker(bind=engine, info={POLICY_KEY: execution_policy})
    with sessions.begin() as db:
        user = User(auth_issuer="synthetic-issuer", auth_subject="synthetic-owner")
        db.add(user)
        db.flush()
        workspace = Workspace(owner_id=user.id, name="Synthetic P1")
        db.add(workspace)
        db.flush()
        membership = WorkspaceMembership(workspace_id=workspace.id, user_id=user.id, role="owner")
        db.add(membership)
        db.flush()
        actor = ActorContext(user.id, workspace.id, membership.id, "s01-fixture")
        definition = create_agent_definition(db, actor_context=actor)
        task_id = BusinessRequestIntakeService.create(
            db,
            actor_context=actor,
            content=BusinessRequestInput(
                problem_statement="  original synthetic input  ",
                desired_outcome="verify",
                approval_required=False,
            ),
        )
        second_task = BusinessRequestIntakeService.create(
            db, actor_context=actor, content=BusinessRequestInput(problem_statement="other Task")
        )
        source_id = db.get(Task, task_id).source_object_id
        provider = Provider(key="synthetic-provider", kind="synthetic_no_call")
        db.add(provider)
        db.flush()
        model = Model(provider_id=provider.id, key="synthetic-model", release="1")
        db.add(model)
        db.flush()
        db.add_all(
            (
                AgentConfiguration(
                    workspace_id=workspace.id, agent_definition_id=definition, model_id=model.id
                ),
                WorkspaceProviderConfiguration(
                    workspace_id=workspace.id, provider_id=provider.id,
                    provider_kind=provider.kind, enabled=True
                ),
            )
        )
        fixture = Fixture(actor, task_id, second_task, source_id, definition, provider.id, model.id)
    try:
        yield engine, sessions, fixture, execution_policy, verifier
    finally:
        with sessions.begin() as db:
            clear_slice(db, fixture)
            ws = fixture.actor.workspace_id
            if MigrationContext.configure(db.connection()).get_current_heads() == ("wp23_02",):
                db.execute(
                    delete(BusinessRequestIdempotency).where(
                        BusinessRequestIdempotency.workspace_id == ws
                    )
                )
            for cls in (
                Event,
                AuditRecord,
                Task,
                EnterpriseObject,
                AgentDefinition,
                WorkspaceMembership,
            ):
                db.execute(delete(cls).where(cls.workspace_id == ws))
            db.execute(delete(Workspace).where(Workspace.id == ws))
            db.execute(delete(User).where(User.id == fixture.actor.actor_id))
        engine.dispose()


def clear_catalog(db, fixture):
    workspace = fixture.actor.workspace_id
    db.execute(delete(AgentConfiguration).where(AgentConfiguration.workspace_id == workspace))
    db.execute(
        delete(WorkspaceProviderConfiguration).where(
            WorkspaceProviderConfiguration.workspace_id == workspace
        )
    )
    db.execute(delete(Model).where(Model.id == fixture.model_id))
    db.execute(delete(Provider).where(Provider.id == fixture.provider_id))


def clear_slice(db, fixture):
    for cls in reversed(START_MODELS):
        db.execute(delete(cls).where(cls.workspace_id == fixture.actor.workspace_id))
    clear_catalog(db, fixture)


def invoke(scenario, key="start-1", task_id=None):
    engine, _, fixture, policy, verifier = scenario
    return service.start_attempt(
        engine,
        policy,
        verifier,
        token=TOKEN,
        request_id="s01-start",
        task_id=task_id or fixture.task_id,
        request_key=key,
    )


def state(scenario):
    _, sessions, fixture, _, _ = scenario
    workspace = fixture.actor.workspace_id
    with sessions() as db:
        counts = [
            db.scalar(select(func.count()).select_from(cls).where(cls.workspace_id == workspace))
            for cls in START_MODELS
        ]
        audit = db.scalar(
            select(func.count())
            .select_from(AuditRecord)
            .where(AuditRecord.workspace_id == workspace, AuditRecord.action.in_(ACTIONS))
        )
        events = db.scalar(
            select(func.count()).select_from(Event).where(Event.workspace_id == workspace)
        )
    return [*counts, audit, events]


def test_atomic_start_package_provenance_pin_and_replay(scenario, monkeypatch):
    _, sessions, fixture, _, _ = scenario
    baseline = state(scenario)
    assert baseline[:5] == [0, 0, 0, 0, 0]
    reply = invoke(scenario)
    assert reply.status == StartStatus.STARTED
    assert state(scenario) == [1, 1, 1, 1, 2, baseline[-1] + 1]
    with sessions.begin() as db:
        clear_catalog(db, fixture)
        transition = db.scalar(
            select(RuntimeStartTransition).where(
                RuntimeStartTransition.session_id == reply.session_id
            )
        )
        package = db.get(ContextPackage, reply.package_id)
        fact = db.scalar(
            select(RuntimeStartIdempotency).where(
                RuntimeStartIdempotency.session_id == reply.session_id
            )
        )
        source = db.get(EnterpriseObject, fixture.source_id)
        assert package.content == {
            "task": {"id": str(fixture.task_id), "phase": "active"},
            "source": {
                "id": str(source.id),
                "type": "business_request",
                "creation_provenance": source.created_at.isoformat(),
                "request": {
                    "problem_statement": "  original synthetic input  ",
                    "desired_outcome": "verify",
                    "approval_required": False,
                },
            },
        }
        assert package.format_version == "adw06-mvp-1"
        assert transition.package_id == reply.package_id
        assert transition.e1_pin == {
            "agent_definition_id": str(fixture.definition_id),
            "provider_kind": "synthetic_no_call",
            "provider_key": "synthetic-provider",
            "model_key": "synthetic-model",
            "model_release": "1",
            "configuration": {},
        }
        assert transition.from_phase is transition.disposition is None
        assert transition.state_version == 1
        assert transition.to_phase == "running"
        assert transition.requester_id == transition.effective_actor_id == fixture.actor.actor_id
        assert fact.expires_at - fact.created_at == timedelta(hours=24)
        assert fact.material_evidence == {}
        records = db.scalars(
            select(AuditRecord).where(
                AuditRecord.workspace_id == fixture.actor.workspace_id,
                AuditRecord.action.in_(ACTIONS),
            )
        ).all()
        assert {rec.actor_id for rec in records} == {fixture.actor.actor_id}
        assert {rec.subject_context_package_id for rec in records} == {reply.package_id, None}
        assert {rec.subject_runtime_session_id for rec in records} == {reply.session_id, None}
        assert all("original synthetic input" not in repr(rec.content) for rec in records)
        db.execute(update(Task).where(Task.id == fixture.task_id).values(phase="archived"))

    def forbidden(*args, **kwargs):
        pytest.fail("replay attempted fresh work")

    monkeypatch.setattr(service, "_read_exact_source_with_task", forbidden)
    monkeypatch.setattr(service, "assemble", forbidden)
    monkeypatch.setattr(service, "resolve", forbidden)
    replay = invoke(scenario)
    assert replay.status == StartStatus.REPLAY
    assert (replay.session_id, replay.package_id) == (reply.session_id, reply.package_id)
    assert not hasattr(replay, "content")
    assert invoke(scenario, task_id=fixture.second_task_id).status == StartStatus.CONFLICT
    assert state(scenario) == [1, 1, 1, 1, 2, baseline[-1] + 1]


@pytest.mark.parametrize("case", ["zero_agents", "multiple_agents", "disabled", "ambiguous"])
def test_selection_and_resolution_fail_closed(scenario, case):
    _, sessions, f, _, _ = scenario
    before = state(scenario)
    if case == "ambiguous":
        duplicate_id = uuid4()
        with sessions.begin() as db:
            migrate_d2_2(db.connection())
            assert MigrationContext.configure(db.connection()).get_current_heads() == ("wp30_01",)
        try:
            with sessions.begin() as db:
                db.add(WorkspaceProviderConfiguration(
                    id=duplicate_id, workspace_id=f.actor.workspace_id, provider_id=f.provider_id,
                    provider_kind=db.get(Provider, f.provider_id).kind, enabled=True,
                ))
            assert invoke(scenario).status == StartStatus.REFUSED
            assert state(scenario) == before
        finally:
            with sessions.begin() as db:
                db.execute(delete(WorkspaceProviderConfiguration).where(
                    WorkspaceProviderConfiguration.id == duplicate_id,
                ))
                migrate_d2_2(db.connection(), upgrade=True)
                migrate_d2_4b(db.connection(), upgrade=True)
        return
    with sessions.begin() as db:
        if case == "zero_agents":
            db.execute(
                update(AgentDefinition)
                .where(AgentDefinition.id == f.definition_id)
                .values(phase="archived")
            )
        elif case == "multiple_agents":
            create_agent_definition(db, actor_context=f.actor)
        elif case == "disabled":
            db.execute(
                update(WorkspaceProviderConfiguration)
                .where(WorkspaceProviderConfiguration.workspace_id == f.actor.workspace_id)
                .values(enabled=False)
            )
    assert invoke(scenario).status == StartStatus.REFUSED
    assert state(scenario) == before


def test_source_and_task_denials_signal_without_writes(scenario, caplog):
    _, sessions, f, _, _ = scenario
    before = state(scenario)
    with pytest.raises(AccessDeniedError):
        invoke(scenario, task_id=uuid4())
    with sessions.begin() as db:
        db.execute(update(Task).where(Task.id == f.task_id).values(source_object_id=None))
    with pytest.raises(AccessDeniedError):
        invoke(scenario)
    assert state(scenario) == before
    assert [r.message for r in caplog.records if r.name == service.__name__] == [
        "Synthetic runtime start denied",
        "Synthetic runtime start denied",
    ]


def test_forced_late_failure_leaves_no_committed_artifacts(scenario, monkeypatch):
    before = state(scenario)
    add = service.start.add

    def fail_after_fact(db, row):
        add(db, row)
        if isinstance(row, RuntimeStartIdempotency):
            raise RuntimeError("forced late rollback")

    monkeypatch.setattr(service.start, "add", fail_after_fact)
    with pytest.raises(RuntimeError, match="forced late rollback"):
        invoke(scenario)
    assert state(scenario) == before


def test_new_attempt_after_synthetic_failed_fixture(scenario):
    _, sessions, f, _, _ = scenario
    earlier = invoke(scenario)
    with sessions.begin() as db:
        # Terminal state is a test fixture only, not a conclusion writer.
        db.execute(
            update(RuntimeSession)
            .where(RuntimeSession.id == earlier.session_id)
            .values(phase="concluded", state_version=2, disposition="failed")
        )
    next_attempt = invoke(scenario, "second-attempt")
    assert next_attempt.status == StartStatus.STARTED
    assert next_attempt.package_id != earlier.package_id
    assert next_attempt.session_id != earlier.session_id


@pytest.mark.parametrize(
    "subject, action",
    [
        (ContextPackage, CONTEXT_PACKAGE_CREATED),
        (RuntimeSession, RUNTIME_SESSION_STARTED),
    ],
)
def test_first_writer_audit_requires_persisted_exact_workspace(scenario, subject, action):
    _, sessions, f, _, _ = scenario
    change = {"id": [None, "synthetic"]}
    with sessions.begin() as db:
        with pytest.raises(ValueError):
            AuditService.record(
                db,
                subject=subject(),
                action=action,
                content=change,
                expected_workspace_id=f.actor.workspace_id,
                actor_context=f.actor,
            )
    outcome = invoke(scenario)
    with sessions.begin() as db:
        obj = db.get(
            subject, outcome.package_id if subject is ContextPackage else outcome.session_id
        )
        with pytest.raises(ValueError, match="workspace mismatch"):
            AuditService.record(
                db,
                subject=obj,
                action=action,
                content=change,
                expected_workspace_id=uuid4(),
                actor_context=f.actor,
            )
        db.expunge(obj)
        with pytest.raises(ValueError):
            AuditService.record(
                db,
                subject=obj,
                action=action,
                content=change,
                expected_workspace_id=f.actor.workspace_id,
                actor_context=f.actor,
            )


def test_credentials_and_mixed_audit_paths_are_refused(scenario):
    _, sessions, f, _, _ = scenario
    with sessions.begin() as db:
        with pytest.raises(IntegrityError, match="credential_shape"), db.begin_nested():
            db.add(
                WorkspaceProviderConfiguration(
                    workspace_id=f.actor.workspace_id,
                    provider_id=f.provider_id,
                    provider_kind=db.get(Provider, f.provider_id).kind,
                    enabled=True,
                    credentials_reference="invalid-fixture-placeholder",
                )
            )
            db.flush()
        with (
            pytest.raises(IntegrityError, match="exactly_one_subject_reference"),
            db.begin_nested(),
        ):
            db.add(
                AuditRecord(
                    workspace_id=f.actor.workspace_id,
                    action="fixture.check",
                    content={},
                    subject_task_id=f.task_id,
                    subject_context_package_id=uuid4(),
                )
            )
            db.flush()
        with (
            pytest.raises(IntegrityError, match="exactly_one_subject_reference"),
            db.begin_nested(),
        ):
            db.add(
                AuditRecord(workspace_id=f.actor.workspace_id, action="fixture.check", content={})
            )
            db.flush()


@pytest.mark.parametrize("outcome", ["match", "changed_task", "rollback", "expiry"])
def test_overlapping_same_key_is_lookup_only(scenario, monkeypatch, outcome):
    before = state(scenario)
    _, _, f, _, _ = scenario
    staged, waiting, release = Barrier(), Barrier(), Barrier()
    original_write = service._write_start
    original_wait = service.start.wait_key
    original_read = service._read_exact_source_with_task
    original_selection = service.definitions.active_ids
    selections = []
    fresh_calls = []
    clock = [datetime.now(UTC)]

    def paused_write(*args, **kwargs):
        result = original_write(*args, **kwargs)
        staged.set()
        assert release.wait(5)
        if outcome == "rollback":
            raise RuntimeError("winner rolled back")
        return result

    def observed_wait(db, key):
        waiting.set()
        original_wait(db, key)

    def fresh_read(*args):
        fresh_calls.append(1)
        return original_read(*args)

    def select_agents(*args):
        selections.append(1)
        return original_selection(*args)

    monkeypatch.setattr(service.definitions, "active_ids", select_agents)
    monkeypatch.setattr(service, "_write_start", paused_write)
    monkeypatch.setattr(service.start, "wait_key", observed_wait)
    monkeypatch.setattr(service, "_read_exact_source_with_task", fresh_read)
    monkeypatch.setattr(service, "_clock", lambda: clock[0])
    with ThreadPoolExecutor(max_workers=2) as workers:
        winner = workers.submit(invoke, scenario)
        assert staged.wait(5)
        loser = workers.submit(
            invoke, scenario, "start-1", f.second_task_id if outcome == "changed_task" else None
        )
        try:
            assert waiting.wait(5)
            if outcome == "expiry":
                clock[0] += timedelta(hours=24)
        finally:
            release.set()
        if outcome == "rollback":
            with pytest.raises(RuntimeError, match="winner rolled back"):
                winner.result(5)
        else:
            assert winner.result(5).status == StartStatus.STARTED
        assert (
            loser.result(5).status
            == {
                "match": StartStatus.REPLAY,
                "changed_task": StartStatus.CONFLICT,
                "rollback": StartStatus.NO_DURABLE_RESULT,
                "expiry": StartStatus.EXPIRED,
            }[outcome]
        )
    assert fresh_calls == [1]
    assert selections == [1, 1]
    expected = before if outcome == "rollback" else [1, 1, 1, 1, 2, before[-1] + 1]
    assert state(scenario) == expected


@pytest.mark.parametrize("revoked", [False, True])
def test_timeout_reauthorizes_before_pending(scenario, monkeypatch, revoked):
    _, sessions, f, _, _ = scenario
    before = state(scenario)
    waiting = Barrier()
    original_wait = service.start.wait_key

    def observed_wait(db, key):
        waiting.set()
        original_wait(db, key)

    monkeypatch.setattr(service.start, "wait_key", observed_wait)
    with sessions.begin() as holder, ThreadPoolExecutor(max_workers=1) as pool:
        assert service.start.try_key(holder, service._key(f.actor, "start-1"))
        contender = pool.submit(invoke, scenario)
        assert waiting.wait(5)
        if revoked:
            with sessions.begin() as writer:
                writer.execute(
                    update(User)
                    .where(User.id == f.actor.actor_id)
                    .values(deactivated_at=datetime.now(UTC))
                )
            with pytest.raises(AccessDeniedError):
                contender.result(6)
        else:
            assert contender.result(6).status == StartStatus.PENDING
    assert state(scenario) == before


@pytest.mark.parametrize("operation", ["create_definition", "distinct_key", "archive", "unarchive"])
def test_workspace_lock_and_existing_writer_interleavings(scenario, monkeypatch, operation):
    _, sessions, f, _, _ = scenario
    before = state(scenario)
    held, attempted, release = Barrier(), Barrier(), Barrier()
    original_assemble = service.assemble

    def pause(source):
        result = original_assemble(source)
        held.set()
        assert release.wait(5)
        return result

    # Archive holds the source first to reproduce the actual reversed wait order.
    def other_operation():
        if operation == "distinct_key":
            attempted.set()
            return invoke(scenario, "distinct").status
        with sessions.begin() as writer:
            if operation == "create_definition":
                attempted.set()
                create_agent_definition(writer, actor_context=f.actor)
            else:
                writer.execute(
                    text("SELECT id FROM enterprise_objects WHERE id=:id FOR UPDATE"),
                    {"id": f.source_id},
                )
                attempted.set()
                assert release.wait(5)
                mutate = getattr(EnterpriseObjectService, operation)
                mutate(
                    writer,
                    workspace_id=f.actor.workspace_id,
                    object_id=f.source_id,
                    actor_context=f.actor,
                )
        return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        if operation in {"archive", "unarchive"}:
            if operation == "unarchive":
                with sessions.begin() as writer:
                    EnterpriseObjectService.archive(
                        writer,
                        workspace_id=f.actor.workspace_id,
                        object_id=f.source_id,
                        actor_context=f.actor,
                    )
            other = pool.submit(other_operation)
            assert attempted.wait(5)
            original_lock = service.lock_for_runtime_configuration

            def marked_lock(db, workspace_id):
                result = original_lock(db, workspace_id)
                held.set()
                return result

            monkeypatch.setattr(service, "lock_for_runtime_configuration", marked_lock)
            first = pool.submit(invoke, scenario)
            try:
                assert held.wait(5)
            finally:
                release.set()
        else:
            monkeypatch.setattr(service, "assemble", pause)
            first = pool.submit(invoke, scenario)
            assert held.wait(5)
            other = pool.submit(other_operation)
            try:
                assert attempted.wait(5)
                assert not other.done()
            finally:
                release.set()
        assert first.result(6).status == StartStatus.STARTED
        assert other.result(6) == (StartStatus.REFUSED if operation == "distinct_key" else None)
    assert state(scenario) == [1, 1, 1, 1, 2, before[-1] + 1]


def test_synthetic_start_has_no_provider_and_only_admitted_event_dependency():
    import ast
    from pathlib import Path

    app = Path(service.__file__).resolve().parents[1]
    bounded = (
        "services/runtime_start_service.py",
        "services/context_package_service.py",
        "services/context_source_reader.py",
        "services/context_assembly.py",
        "repositories/context_source_repository.py",
        "repositories/context_package_repository.py",
        "repositories/runtime_start_repository.py",
        "repositories/synthetic_resolution_repository.py",
    )
    for module in bounded:
        tree = ast.parse((app / module).read_text())
        imported = {node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)} | {
            alias.name
            for node in ast.walk(tree)
            if isinstance(node, ast.Import)
            for alias in node.names
        }
        assert all(
            path.split(".")[0]
            in {
                "sqlalchemy",
                "json",
                "logging",
                "dataclasses",
                "datetime",
                "enum",
                "hashlib",
                "uuid",
                "app",
            }
            and not any(word in path for word in ("adapter", "execution"))
            and (
                path != "app.services.event_service"
                or module == "services/runtime_start_service.py"
            )
            for path in imported
            if path is not None
        )
