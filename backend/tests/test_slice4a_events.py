"""Approved synthetic 4a timelines, transaction boundaries and guarded emitters."""

from uuid import uuid4

import pytest
from sqlalchemy import event, select
from sqlalchemy.exc import IntegrityError

from app.models import (
    AuditRecord,
    ContextPackage,
    Decision,
    Event,
    Model,
    Result,
    ResultReview,
    RuntimeConclusionIdempotency,
    RuntimeConclusionTransition,
    RuntimeOutputHandoff,
    RuntimeSession,
    RuntimeStartIdempotency,
    RuntimeStartTransition,
    Task,
    TaskOutcomeRecord,
)
from app.repositories import event_repository
from app.services import runtime_execution_service as runner
from app.services.event_service import EventService
from app.services.runtime_adapter import AdapterReply
from tests.test_slice1_runtime_start import scenario  # noqa: F401
from tests.test_slice2a_execution import executable, invoke  # noqa: F401
from tests.test_slice3b_decision import decide, reviewed  # noqa: F401

START = ("task.created", "runtime_session.started")
COMPLETED = (*START, "runtime_session.completed")
RESULT = (*COMPLETED, "result.produced")
REVIEWED = (*RESULT, "result.review_passed")
TERMINAL = {
    "approve": ("complete", "task.completed"),
    "reject": ("cancel", "task.cancelled"),
}
START_ROWS = (ContextPackage, RuntimeSession, RuntimeStartTransition, RuntimeStartIdempotency)
CONCLUSION_ROWS = (
    RuntimeConclusionTransition,
    RuntimeConclusionIdempotency,
    RuntimeOutputHandoff,
)


def timeline(fixture):
    _, sessions, data, _, _ = fixture
    with sessions() as db:
        rows = event_repository.list_for_task(db, data.actor.workspace_id, data.task_id)
        keys = [(row.recorded_at, row.sequence) for row in rows]
        assert keys == sorted(keys)
        assert all(row.task_id == data.task_id for row in rows)
        assert all(row.workspace_id == data.actor.workspace_id for row in rows)
        return tuple(row.event_type for row in rows)


def scoped_rows(db, model, data):
    return db.scalars(select(model).where(model.workspace_id == data.actor.workspace_id)).all()


@pytest.mark.parametrize("run", ("approve", "reject", "failed", "rework", "no_call"))
def test_slice4a_facts_in_current_timelines(reviewed, monkeypatch, run):  # noqa: F811
    _, sessions, data, _, _ = reviewed
    if run == "failed":
        monkeypatch.setattr(runner, "_ADAPTER", lambda *_: AdapterReply(None, {}))
    if run == "no_call":
        with sessions.begin() as db:
            db.get(Model, data.model_id).release = "no-call"
    reply = invoke(reviewed)
    if run in TERMINAL:
        effect, terminal = TERMINAL[run]
        result = decide(reviewed, reply, outcome=run, effect=effect)
        assert result.decision_state == "recorded"
        assert timeline(reviewed) == (
            *REVIEWED,
            {"approve": "decision.approved", "reject": "decision.rejected"}[run],
            terminal,
        )
        assert decide(reviewed, reply, outcome=run, effect=effect) == result
        assert timeline(reviewed) == (
            *REVIEWED,
            {"approve": "decision.approved", "reject": "decision.rejected"}[run],
            terminal,
        )
        with sessions() as db:
            facts = scoped_rows(db, AuditRecord, data)
            audits = {a.action: a for a in facts}
            assert audits["decision.recorded"].subject_decision_id == result.decision_id
            assert audits["task.outcome_recorded"].subject_task_id == data.task_id
            assert not event_repository.list_for_task(db, uuid4(), data.task_id)
            assert [
                e.event_type
                for e in event_repository.list_for_task(
                    db, data.actor.workspace_id, data.second_task_id
                )
            ] == ["task.created"]
    elif run == "failed":
        assert reply.disposition == "failed"
        assert timeline(reviewed) == (*START, "runtime_session.failed")
        with sessions() as db:
            assert all(
                not scoped_rows(db, model, data) for model in (Result, ResultReview, Decision)
            )
    elif run == "rework":
        result = decide(reviewed, reply, outcome="rework", effect="keep_active_rework")
        assert result.recorded_phase == "active"
        assert timeline(reviewed) == (*REVIEWED, "decision.rework_requested")
        fresh = invoke(reviewed, "after-rework")
        assert fresh.session_id != reply.session_id
        assert timeline(reviewed) == (*REVIEWED, "decision.rework_requested", *REVIEWED[1:])
    else:
        assert reply.dispatch_invocation_id is None and reply.disposition is None
        assert timeline(reviewed) == START
    before = timeline(reviewed)
    invoke(reviewed)
    assert timeline(reviewed) == before


@pytest.mark.parametrize(
    ("family", "target"),
    [
        ("start", "runtime_session.started"),
        ("conclusion", "runtime_session.completed"),
        ("result", "result.produced"),
        ("terminal", "task.completed"),
    ],
)
@pytest.mark.parametrize("stage", ("validation", "flush", "after_insert"))
def test_failure_rolls_back_owning_transaction(reviewed, monkeypatch, family, target, stage):  # noqa: F811
    _, sessions, data, _, _ = reviewed
    reply = invoke(reviewed) if family == "terminal" else None
    record = EventService.record
    insert = event_repository.insert
    reached = []

    def record_fault(db, **kwargs):
        if kwargs["event_type"] != target:
            return record(db, **kwargs)
        reached.append(stage)
        if stage == "validation":
            # Use the actual guard after the mutation and audit have been staged.
            return record(db, **(kwargs | {"workspace_id": uuid4()}))
        record(db, **kwargs)
        if stage == "after_insert":
            assert (
                db.scalar(
                    select(Event.id).where(
                        Event.workspace_id == data.actor.workspace_id, Event.event_type == target
                    )
                )
                is not None
            )
            raise RuntimeError("synthetic post-insert failure")

    def insert_fault(db, row):
        if stage == "flush" and row.event_type == target:
            row.event_type = "invalid"
        insert(db, row)

    monkeypatch.setattr(EventService, "record", staticmethod(record_fault))
    monkeypatch.setattr(event_repository, "insert", insert_fault)
    exception = {"validation": ValueError, "flush": IntegrityError, "after_insert": RuntimeError}
    if family == "terminal":
        assert decide(reviewed, reply).decision_state == "absent"
    elif family == "result":
        assert invoke(reviewed).result_state == "absent"
    elif family == "start" and stage == "flush":
        assert invoke(reviewed).status == "refused"
    else:
        with pytest.raises(exception[stage]):
            invoke(reviewed)
    assert reached == [stage]
    assert (
        timeline(reviewed)
        == {
            "start": START[:1],
            "conclusion": START,
            "result": COMPLETED,
            "terminal": REVIEWED,
        }[family]
    )
    with sessions() as db:
        not_written = {
            "start": (*START_ROWS, *CONCLUSION_ROWS, Result, ResultReview, Decision),
            "conclusion": (*CONCLUSION_ROWS, Result, ResultReview, Decision),
            "result": (Result, ResultReview, Decision),
            "terminal": (Decision, TaskOutcomeRecord),
        }[family]
        assert all(not scoped_rows(db, model, data) for model in not_written)
        actions = {row.action for row in scoped_rows(db, AuditRecord, data)}
        stages = (
            {"runtime_session.started", "context_package.created"},
            {"runtime_session.concluded"},
            {"result.recorded", "result_review.recorded"},
            {"decision.recorded", "task.outcome_recorded"},
        )
        expected_index = ("start", "conclusion", "result", "terminal").index(family)
        for i, stage_actions in enumerate(stages):
            assert (actions & stage_actions) == (stage_actions if i < expected_index else set())
        assert db.get(Task, data.task_id).phase == "active"
        if family == "conclusion":
            assert scoped_rows(db, RuntimeSession, data)[0].phase == "running"


def test_activation_creates_only_new_facts(reviewed, monkeypatch):  # noqa: F811
    # Model pre-enablement using the same real writers with their newly added
    # Event calls disabled, without manufacturing or replaying historical rows.
    record = EventService.record

    def before_enablement(db, **kwargs):
        if kwargs["event_type"] == "task.created":
            record(db, **kwargs)

    with monkeypatch.context() as before:
        before.setattr(EventService, "record", staticmethod(before_enablement))
        historical = invoke(reviewed)
        assert historical.review_outcome == "passed"
    assert timeline(reviewed) == ("task.created",)
    replay = invoke(reviewed)
    assert replay.result_id == historical.result_id
    assert timeline(reviewed) == ("task.created",)
    assert decide(reviewed, historical).decision_state == "recorded"
    assert timeline(reviewed) == ("task.created", "decision.approved", "task.completed")


def test_task_acquisition_sql_and_identity(reviewed, monkeypatch):  # noqa: F811
    engine, _, _, _, _ = reviewed
    seen = []
    calls = []
    record = EventService.record

    def statements(conn, cursor, statement, params, ctx, many):
        sql = " ".join(statement.lower().split())
        if sql.startswith("select") and (" from tasks " in sql or " from results " in sql):
            seen.append(sql)

    def capture(db, **kwargs):
        task = kwargs["task"]
        assert db.identity_map.get(db.identity_key(Task, task.id)) is task
        calls.append((kwargs["event_type"], list(seen), task))
        seen.clear()
        record(db, **kwargs)

    monkeypatch.setattr(EventService, "record", staticmethod(capture))
    event.listen(engine, "before_cursor_execute", statements)
    try:
        reply = invoke(reviewed)
        assert decide(reviewed, reply).decision_state == "recorded"
    finally:
        event.remove(engine, "before_cursor_execute", statements)
    assert [name for name, _, _ in calls] == [
        *REVIEWED[1:],
        "decision.approved",
        "task.completed",
    ]
    assert calls[4][2] is calls[5][2]
    review_sql = calls[3][1]
    result_locks = [sql for sql in review_sql if " from results " in sql and " for share" in sql]
    assert len(result_locks) == 1
    for i, (_, sql, _) in enumerate(calls):
        reads = [statement for statement in sql if statement.startswith("select tasks.id")]
        if i in (0, 4):
            assert sum(" for update" in statement for statement in reads) == 1
        elif i == 5:
            # The existing Task audit can read the row; it adds no lock.
            assert all(" for update" not in statement for statement in reads)
        else:
            assert len(reads) == 1 and " for update" not in reads[0]
            assert "tasks.workspace_id =" in reads[0] and "tasks.id =" in reads[0]


@pytest.mark.parametrize("kind", ("session", "result"))
def test_w1_load_refresh_and_stale_subject(executable, kind):  # noqa: F811
    reply = invoke(executable)
    _, sessions, data, _, _ = executable
    if kind == "session":
        model, subject_id, event_type, unrelated = (
            RuntimeSession,
            reply.session_id,
            "runtime_session.completed",
            "phase",
        )
    else:
        model, subject_id, event_type, unrelated = (
            Result,
            reply.result_id,
            "result.produced",
            "content",
        )
    with sessions(expire_on_commit=False) as db:
        with db.begin():
            cached = db.get(model, subject_id)
        with db.begin():
            task = db.get(Task, data.task_id)
            args = dict(
                event_type=event_type,
                subject=cached,
                task=task,
                workspace_id=data.actor.workspace_id,
            )
            for stale_operation in (db.flush, lambda: db.refresh(cached, [unrelated])):
                stale_operation()
                with pytest.raises(ValueError, match="current transaction"):
                    EventService.record(db, **args)
            setattr(cached, unrelated, getattr(cached, unrelated))
            db.flush()
            with pytest.raises(ValueError, match="current transaction"):
                EventService.record(db, **args)
            fields = ["id", "workspace_id", "task_id"]
            if kind == "result":
                fields.append("content_sha256")
            db.refresh(cached, fields)
            # This positive service-only assertion is rolled back; the real
            # application emitters never replay an existing fact.
            assert EventService.record(db, **args) is None
            db.rollback()


@pytest.mark.parametrize("kind", ("session", "result"))
@pytest.mark.parametrize(
    "case",
    (
        "dirty_id",
        "dirty_scope",
        "dirty_task",
        "wrong_task",
        "detached",
        "cross_session",
        "pending",
        "scheduled",
        "deleted",
    ),
)
def test_w1_invalid_subject(executable, kind, case):  # noqa: F811
    reply = invoke(executable)
    _, sessions, data, _, _ = executable
    model, subject_id, event_type = (
        (RuntimeSession, reply.session_id, "runtime_session.completed")
        if kind == "session"
        else (Result, reply.result_id, "result.produced")
    )
    with sessions() as db, sessions() as other:
        obj = db.get(model, subject_id)
        task = db.get(Task, data.second_task_id if case == "wrong_task" else data.task_id)
        if case.startswith("dirty_"):
            attr = {"dirty_id": "id", "dirty_scope": "workspace_id", "dirty_task": "task_id"}[case]
            setattr(obj, attr, None if case == "dirty_task" else uuid4())
        elif case == "detached":
            db.expunge(obj)
        elif case == "cross_session":
            obj = other.get(model, subject_id)
        elif case == "pending":
            obj = model(id=uuid4(), workspace_id=data.actor.workspace_id, task_id=data.task_id)
            db.add(obj)
        elif case in ("scheduled", "deleted"):
            if case == "deleted":
                # Use an unreferenced test row so the database permits deletion
                # inside this rolled-back transaction. Keep real facts intact.
                if model is RuntimeSession:
                    obj = RuntimeSession(workspace_id=task.workspace_id, task_id=task.id)
                else:
                    values = {
                        col.name: getattr(obj, col.name)
                        for col in Result.__table__.columns
                        if col.name not in {"id", "source_session_id", "recorded_at"}
                    }
                    obj = Result(**values, source_session_id=uuid4())
                db.add(obj)
                db.flush()
            db.delete(obj)
            if case == "deleted":
                db.flush()
        with pytest.raises(ValueError, match="Event subject"):
            EventService.record(
                db,
                event_type=event_type,
                task=task,
                subject=obj,
                workspace_id=data.actor.workspace_id,
            )


def test_stored_null_runtime_task_and_cross_workspace_are_refused(executable):  # noqa: F811
    _, sessions, data, _, _ = executable
    with sessions() as db:
        task = db.get(Task, data.task_id)
        orphan = RuntimeSession(workspace_id=task.workspace_id, task_id=None)
        db.add(orphan)
        db.flush()
        with pytest.raises(ValueError, match="Task mismatch"):
            EventService.record(
                db,
                event_type="runtime_session.started",
                task=task,
                subject=orphan,
                workspace_id=task.workspace_id,
            )
        with pytest.raises(ValueError, match="workspace or identity"):
            EventService.record(
                db,
                event_type="runtime_session.started",
                task=task,
                subject=orphan,
                workspace_id=uuid4(),
            )


@pytest.mark.parametrize("event_type", ("result.review_passed", "result.review_failed"))
def test_review_types_require_fresh_review_with_valid_result(executable, event_type):  # noqa: F811
    reply = invoke(executable)
    _, sessions, data, _, _ = executable
    with sessions() as db:
        task = db.get(Task, data.task_id)
        result = db.get(Result, reply.result_id)
        with pytest.raises(ValueError, match="requires only the exact fresh Review"):
            EventService.record(
                db,
                event_type=event_type,
                task=task,
                subject=result,
                workspace_id=data.actor.workspace_id,
            )
