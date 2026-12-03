"""A-15 verification on the admitted PostgreSQL test destination."""

from datetime import datetime
from pathlib import Path
from uuid import uuid4

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import event, func, insert, inspect, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.preproduction_guard import POLICY_KEY
from app.models import AuditRecord, Event, Task, User, Workspace
from app.repositories import event_repository
from app.services.audit_actions import TASK_CREATED
from app.services.audit_service import AuditService
from app.services.event_service import EventService
from app.services.identity_service import IdentityService

# Independent expectations from ADW-07 Block 5 §3 E1.
TYPES_BY_KIND = {
    "Task": ("task.created", "task.completed", "task.cancelled"),
    "RuntimeSession": (
        "runtime_session.started",
        "runtime_session.completed",
        "runtime_session.failed",
    ),
    "Result": ("result.produced", "result.review_passed", "result.review_failed"),
    "Decision": ("decision.approved", "decision.rejected", "decision.rework_requested"),
}


def _new_task(db, workspace_id):
    task = Task(workspace_id=workspace_id)
    db.add(task)
    db.flush()
    return task


def _record(db, task, *, event_type="task.created"):
    return EventService.record(
        db, event_type=event_type, subject=task, task=task, workspace_id=task.workspace_id
    )


@pytest.fixture
def task_pair(identity_db, owner_graph):
    user, workspace, _ = owner_graph
    other = Workspace(name="Other synthetic workspace", owner_id=user.id)
    identity_db.add(other)
    identity_db.flush()
    return _new_task(identity_db, workspace.id), _new_task(identity_db, other.id)


def _values(task, event_type="task.created", kind="Task"):
    return {
        "id": uuid4(),
        "workspace_id": task.workspace_id,
        "task_id": task.id,
        "event_type": event_type,
        "subject_kind": kind,
        "subject_id": task.id,
    }


def test_event_migration_precedes_runtime_session_foundation():
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    script = ScriptDirectory.from_config(config)
    assert script.get_revision("wp18_01").down_revision == "adw02_02"
    assert script.get_revision("wp21_01").down_revision == "wp18_01"
    assert script.get_revision("wp19_02").down_revision == "wp21_01"
    assert script.get_revision("wp23_01").down_revision == "wp19_02"
    assert script.get_revision("wp25_01").down_revision == "wp23_01"
    assert script.get_revision("wp27_01").down_revision == "wp25_01"
    assert script.get_revision("wp28_01").down_revision == "wp27_01"
    assert script.get_revision("wp28_02").down_revision == "wp28_01"
    assert script.get_revision("wp29_01").down_revision == "wp28_02"
    assert script.get_heads() == ["wp29_01"]


def test_event_schema_is_exact(identity_db):
    metadata = inspect(identity_db.connection())
    columns = {column["name"]: column for column in metadata.get_columns("events")}
    assert set(columns) == {
        "id",
        "sequence",
        "workspace_id",
        "event_type",
        "task_id",
        "subject_kind",
        "subject_id",
        "recorded_at",
    }
    assert all(not column["nullable"] for column in columns.values())
    assert columns["sequence"]["identity"]["always"] is True
    assert columns["recorded_at"]["type"].timezone is True
    assert {c["name"] for c in metadata.get_check_constraints("events")} == {
        "ck_events_event_type_is_known",
        "ck_events_subject_kind_is_known",
        "ck_events_event_type_matches_subject_kind",
    }
    assert {c["referred_table"] for c in metadata.get_foreign_keys("events")} == {
        "tasks",
        "workspaces",
    }


@pytest.mark.parametrize("kind,event_types", TYPES_BY_KIND.items())
def test_database_accepts_all_catalog_pairs(identity_db, task_pair, kind, event_types):
    for event_type in event_types:
        identity_db.execute(insert(Event).values(**_values(task_pair[0], event_type, kind)))


@pytest.mark.parametrize(
    "event_type,kind,constraint",
    [
        (event_type, wrong, "ck_events_event_type_matches_subject_kind")
        for correct, event_types in TYPES_BY_KIND.items()
        for event_type in event_types
        for wrong in TYPES_BY_KIND
        if wrong != correct
    ]
    + [
        ("task.unknown", "Task", "ck_events_event_type_is_known"),
        ("task.created", "Unknown", "ck_events_subject_kind_is_known"),
    ],
)
def test_database_rejects_unknown_or_wrong_pairs(
    identity_db, task_pair, event_type, kind, constraint
):
    with pytest.raises(IntegrityError) as exc, identity_db.begin_nested():
        identity_db.execute(insert(Event).values(**_values(task_pair[0], event_type, kind)))
    assert exc.value.orig.sqlstate == "23514"
    allowed = {constraint}
    if kind == "Unknown":
        # The compound check also rejects unknown kinds. PG may report it first.
        allowed.add("ck_events_event_type_matches_subject_kind")
    assert exc.value.orig.diag.constraint_name in allowed


@pytest.mark.parametrize(
    "event_type",
    [value for kind, values in TYPES_BY_KIND.items() if kind != "Task" for value in values],
)
def test_service_refuses_each_valid_but_disabled_type(identity_db, task_pair, event_type):
    with pytest.raises(ValueError, match="not enabled"):
        _record(identity_db, task_pair[0], event_type=event_type)


def test_service_accepts_exactly_the_three_task_types(identity_db, task_pair):
    task, _ = task_pair
    for event_type in TYPES_BY_KIND["Task"]:
        _record(identity_db, task, event_type=event_type)
    assert set(identity_db.scalars(select(Event.event_type))) == set(TYPES_BY_KIND["Task"])


def test_service_checks_workspace_linkage_and_kind(identity_db, task_pair):
    task, other_tenant = task_pair
    same_tenant = _new_task(identity_db, task.workspace_id)
    for subject, scope, reason in (
        (task, None, "trusted workspace"),
        (task, other_tenant.workspace_id, "workspace or identity"),
        (other_tenant, task.workspace_id, "workspace or identity"),
        (same_tenant, task.workspace_id, "does not belong"),
        (User(), task.workspace_id, "exact Task"),
    ):
        with pytest.raises(ValueError, match=reason):
            EventService.record(
                identity_db,
                event_type="task.created",
                subject=subject,
                task=task,
                workspace_id=scope,
            )
    with pytest.raises(ValueError, match="Unknown"):
        _record(identity_db, task, event_type="task.unknown")
    with pytest.raises(TypeError):
        EventService.record(identity_db, event_type="task.created", subject=task, task=task)
    assert event_repository.list_for_task(identity_db, task.workspace_id, task.id) == []


@pytest.mark.parametrize(
    "state",
    ["transient", "pending", "detached", "other_session", "scheduled_for_deletion", "deleted"],
)
def test_service_refuses_ineligible_task_instances(identity_db, task_pair, state):
    task, _ = task_pair
    workspace_id = task.workspace_id
    with Session(identity_db.connection()) as other_session:
        if state == "transient":
            task = Task(id=uuid4(), workspace_id=workspace_id)
        elif state == "pending":
            task = Task(id=uuid4(), workspace_id=workspace_id)
            identity_db.add(task)
        elif state == "detached":
            identity_db.expunge(task)
        elif state == "other_session":
            task = other_session.get(Task, task.id)
        else:
            identity_db.delete(task)
            if state == "deleted":
                identity_db.flush()
        with pytest.raises(ValueError, match="caller.s current transaction"):
            EventService.record(
                identity_db,
                event_type="task.created",
                subject=task,
                task=task,
                workspace_id=workspace_id,
            )


def test_service_rejects_cached_task_until_loaded_in_current_transaction(identity_db, task_pair):
    task, _ = task_pair
    with Session(
        identity_db.connection(),
        expire_on_commit=False,
        join_transaction_mode="create_savepoint",
        info=identity_db.info,
    ) as caller:
        with caller.begin():
            cached = caller.get(Task, task.id)
            assert cached is not None
        with caller.begin():
            with pytest.raises(ValueError, match="current transaction"):
                _record(caller, cached)
            caller.refresh(cached)
            assert _record(caller, cached) is None


def test_service_refuses_unflushed_workspace_override(identity_db, task_pair):
    task, other = task_pair
    task.workspace_id = other.workspace_id
    with pytest.raises(ValueError, match="must be persisted"):
        _record(identity_db, task)


def test_postgres_transaction_time_insertion_order_and_scoped_reads(identity_db, task_pair):
    task, other_tenant = task_pair
    different_task = _new_task(identity_db, task.workspace_id)
    transaction_start = identity_db.scalar(select(func.now()))
    assert isinstance(transaction_start, datetime)
    for event_type in TYPES_BY_KIND["Task"]:
        assert _record(identity_db, task, event_type=event_type) is None
        _record(identity_db, other_tenant, event_type=event_type)
        _record(identity_db, different_task, event_type=event_type)
    rows = event_repository.list_for_task(identity_db, task.workspace_id, task.id)
    assert tuple(row.event_type for row in rows) == TYPES_BY_KIND["Task"]
    assert len({row.sequence for row in rows}) == len(rows)
    assert [row.sequence for row in rows] == sorted(row.sequence for row in rows)
    assert all(row.recorded_at == transaction_start for row in rows)
    assert all(
        row.workspace_id == task.workspace_id
        and row.task_id == row.subject_id == task.id
        and row.subject_kind == "Task"
        for row in rows
    )
    assert not event_repository.list_for_task(identity_db, other_tenant.workspace_id, task.id)
    with pytest.raises(ValueError, match="workspace scope"):
        event_repository.list_for_task(identity_db, None, task.id)
    assert not hasattr(event_repository, "update") and not hasattr(event_repository, "delete")


@pytest.mark.parametrize("failure", [None, "guard", "event_flush", "after_event"])
def test_owning_transaction_commits_or_rolls_back_all_three(
    identity_db,
    owner_graph,
    verifier,
    failure,
):
    _, workspace, _ = owner_graph
    workspace_id = workspace.id

    def force_event_flush_failure(mapper, connection, target):
        target.event_type = "task.invalid"

    with Session(
        identity_db.connection(),
        join_transaction_mode="create_savepoint",
        info={POLICY_KEY: identity_db.info[POLICY_KEY]},
    ) as caller:
        if failure == "event_flush":
            event.listen(Event, "before_insert", force_event_flush_failure)
        try:
            # The controlling boundary allows every exception to escape.
            with caller.begin():
                ctx = IdentityService(caller, verifier).resolve_actor_context(
                    "synthetic-test-token", "wp18-test-mutation"
                )
                task = _new_task(caller, workspace_id)
                task_id = task.id
                AuditService.record(
                    caller,
                    subject=task,
                    action=TASK_CREATED,
                    content={
                        "workspace_id": [None, str(workspace_id)],
                        "phase": [None, task.phase],
                    },
                    expected_workspace_id=workspace_id,
                    actor_context=ctx,
                )
                EventService.record(
                    caller,
                    event_type="task.created",
                    subject=task,
                    task=task,
                    workspace_id=uuid4() if failure == "guard" else workspace_id,
                )
                if failure == "after_event":
                    raise RuntimeError("test failure after Event flush")
        except (ValueError, IntegrityError, RuntimeError) as exc:
            assert failure is not None
            if failure == "guard":
                assert type(exc) is ValueError and "workspace or identity mismatch" in str(exc)
            elif failure == "event_flush":
                assert isinstance(exc, IntegrityError)
                assert exc.orig.diag.constraint_name == "ck_events_event_type_is_known"
            else:
                assert str(exc) == "test failure after Event flush"
        else:
            assert failure is None
        finally:
            if failure == "event_flush":
                event.remove(Event, "before_insert", force_event_flush_failure)

    with Session(identity_db.connection(), info=identity_db.info) as observer:
        counts = [
            observer.scalar(select(func.count()).select_from(model).where(scope == task_id))
            for model, scope in (
                (Task, Task.id),
                (AuditRecord, AuditRecord.subject_task_id),
                (Event, Event.task_id),
            )
        ]
        assert counts == ([1, 1, 1] if failure is None else [0, 0, 0])
