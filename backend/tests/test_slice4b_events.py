"""Approved synthetic 4b timelines, exact trace and transactional evidence."""

import ast
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AuditRecord, Decision, Event, Result, ResultReview, Task, TaskOutcomeRecord
from app.repositories import event_repository
from app.services import runtime_execution_service as runner
from app.services import runtime_review_service as review_writer
from app.services.event_service import _ADMITTED_TYPES, EventService
from app.services.runtime_adapter import AdapterReply
from tests.test_slice1_runtime_start import scenario  # noqa: F401
from tests.test_slice2a_execution import executable, invoke  # noqa: F401
from tests.test_slice3a_review import _capture
from tests.test_slice3b_decision import decide, reviewed  # noqa: F401
from tests.test_slice4a_events import RESULT, REVIEWED, scoped_rows, timeline

REVIEW_TYPES = {"passed": "result.review_passed", "failed": "result.review_failed"}
DECISION_TYPES = {
    "approve": "decision.approved",
    "reject": "decision.rejected",
    "rework": "decision.rework_requested",
}
AMENDMENTS = {
    "ADW07_BLOCK5_G1_REVIEW_EVENT_TRACE_AMENDMENT_2026-12-03.md": (
        "2e6da6b42db0016139cc7da080d07957ecce869d7ffde3c879b06b486562534b"
    ),
    "ADW07_BLOCK5_G2_DECISION_EVENT_TASK_CORRELATION_AMENDMENT_2026-12-03.md": (
        "4fc7b03be41375802a910b281167fd312f3c90ff9ed56239a8aab42d052492d8"
    ),
}


def _facts_trace(db, event_row, workspace_id):
    """Test-side G1 Step 7 trace; failed joins expose only the bounded status."""
    if event_row.workspace_id != workspace_id or event_row.subject_kind != "Result":
        return "unresolved"
    result = db.scalar(
        select(Result).where(
            Result.id == event_row.subject_id,
            Result.workspace_id == workspace_id,
            Result.task_id == event_row.task_id,
        )
    )
    if result is None:
        return "unresolved"
    review = db.scalar(
        select(ResultReview).where(
            ResultReview.result_id == result.id,
            ResultReview.workspace_id == workspace_id,
            ResultReview.task_id == event_row.task_id,
        )
    )
    if (
        review is None
        or (review.result_id, review.workspace_id, review.task_id)
        != (result.id, workspace_id, event_row.task_id)
        or REVIEW_TYPES.get(review.outcome) != event_row.event_type
        or review.result_content_sha256 != result.content_sha256
    ):
        return "unresolved"
    candidates = db.scalars(
        select(AuditRecord).where(
            AuditRecord.workspace_id == workspace_id,
            AuditRecord.action == "result_review.recorded",
            AuditRecord.subject_result_review_id == review.id,
        )
    ).all()
    if len(candidates) != 1:
        return "unresolved"
    (audit,) = candidates
    if (audit.workspace_id, audit.action, audit.subject_result_review_id) != (
        workspace_id,
        "result_review.recorded",
        review.id,
    ):
        return "unresolved"
    if audit.content != {
        "review_id": [None, str(review.id)],
        "result_id": [None, str(result.id)],
        "outcome": [None, review.outcome],
        "result_content_sha256": [None, result.content_sha256],
    } or (audit.service_principal, audit.service_origin, audit.authority_basis) != (
        review.validator_principal,
        review.validator_origin,
        review.authority_basis,
    ):
        return "unresolved"
    return audit.id


def _review_fixture(fixture, monkeypatch, outcome):
    if outcome == "failed":
        respond = runner._ADAPTER

        def incomplete(envelope, selector):
            reply = respond(envelope, selector)
            return AdapterReply(
                reply.observed_identity, dict(reply.output) | {"observed_symptoms": []}
            )

        monkeypatch.setattr(runner, "_ADAPTER", incomplete)
    reply = invoke(fixture)
    assert reply.review_outcome == outcome
    return reply


@pytest.mark.parametrize("outcome", ("passed", "failed"))
def test_g1_review_trace_in_fresh_timeline(reviewed, monkeypatch, outcome):  # noqa: F811
    reply = _review_fixture(reviewed, monkeypatch, outcome)
    _, sessions, data, _, _ = reviewed
    assert timeline(reviewed) == (*RESULT, REVIEW_TYPES[outcome])
    with sessions() as db:
        row = db.scalars(
            select(Event).where(
                Event.workspace_id == data.actor.workspace_id,
                Event.event_type == REVIEW_TYPES[outcome],
            )
        ).one()
        audit = db.scalars(
            select(AuditRecord).where(
                AuditRecord.workspace_id == data.actor.workspace_id,
                AuditRecord.subject_result_review_id == reply.review_id,
            )
        ).one()
        assert _facts_trace(db, row, data.actor.workspace_id) == audit.id
        assert _facts_trace(db, row, uuid4()) == "unresolved"
    if outcome == "failed":
        assert decide(reviewed, reply).decision_state == "refused"
        assert timeline(reviewed) == (*RESULT, "result.review_failed")


@pytest.mark.parametrize(
    "case",
    (
        "missing_result",
        "missing_review",
        "missing_audit",
        "ambiguous",
        "wrong_action",
        "wrong_subject",
        "wrong_audit_workspace",
        "wrong_review_workspace",
        "wrong_task",
        "attribution",
        "review_id",
        "result_id",
        "outcome",
        "result_content_sha256",
        "review_digest",
        "wrong_event_type",
    ),
)
def test_g1_trace_refuses_each_independent_mismatch(executable, case):  # noqa: F811
    reply = invoke(executable)
    _, sessions, data, _, _ = executable
    with sessions() as db:
        result = db.get(Result, reply.result_id)
        review = db.get(ResultReview, reply.review_id)
        (audit,) = [
            row
            for row in scoped_rows(db, AuditRecord, data)
            if row.action == "result_review.recorded"
        ]
        (event_row,) = [
            row for row in scoped_rows(db, Event, data) if row.event_type == "result.review_passed"
        ]
        if case == "missing_result":
            event_row.subject_id = uuid4()
        elif case == "missing_review":
            review.result_id = uuid4()
        elif case == "missing_audit":
            db.delete(audit)
            db.flush()
        elif case == "ambiguous":
            clone = {
                col.name: getattr(audit, col.name)
                for col in AuditRecord.__table__.columns
                if col.name not in {"id", "timestamp"}
            }
            db.add(AuditRecord(**clone))
            db.flush()
        elif case == "wrong_action":
            audit.action = "result.recorded"
        elif case == "wrong_subject":
            audit.subject_result_review_id = uuid4()
        elif case == "wrong_audit_workspace":
            audit.workspace_id = uuid4()
        elif case == "wrong_review_workspace":
            review.workspace_id = uuid4()
        elif case == "wrong_task":
            review.task_id = data.second_task_id
        elif case == "attribution":
            audit.service_origin = "different"
        elif case == "review_digest":
            # Make the AuditRecord agree with Review while breaking Review ↔ Result.
            altered = ("0" if result.content_sha256[0] != "0" else "1") * 64
            review.result_content_sha256 = altered
            audit.content = audit.content | {"result_content_sha256": [None, altered]}
        elif case == "wrong_event_type":
            event_row.event_type = "result.review_failed"
        else:
            audit.content = audit.content | {case: [None, "mismatch"]}
        # Some fixtures represent corruption which the database correctly refuses
        # to create. Filtered reads otherwise see the already selected identities.
        with db.no_autoflush:
            assert _facts_trace(db, event_row, data.actor.workspace_id) == "unresolved"


@pytest.mark.parametrize("family", ("review", "decision"))
@pytest.mark.parametrize("stage", ("validation", "flush", "after_insert"))
def test_4b_rollback_at_each_stage(reviewed, monkeypatch, family, stage):  # noqa: F811
    _, sessions, data, _, _ = reviewed
    reply = invoke(reviewed) if family == "decision" else None
    target = "decision.approved" if family == "decision" else "result.review_passed"
    record = EventService.record
    insert = event_repository.insert
    reached = []

    def injection(db, **kwargs):
        if kwargs["event_type"] != target:
            return record(db, **kwargs)
        reached.append(stage)
        if stage == "validation":
            key = "basis" if family == "decision" else "review"
            return record(db, **(kwargs | {key: None}))
        record(db, **kwargs)
        if stage == "after_insert":
            assert db.scalars(
                select(Event.id).where(
                    Event.workspace_id == data.actor.workspace_id, Event.event_type == target
                )
            ).one()
            raise RuntimeError("synthetic 4b post-insert failure")

    def fail_flush(db, row):
        if stage == "flush" and row.event_type == target:
            row.event_type = "wrong"
        insert(db, row)

    monkeypatch.setattr(EventService, "record", staticmethod(injection))
    monkeypatch.setattr(event_repository, "insert", fail_flush)
    if family == "decision":
        assert decide(reviewed, reply).decision_state == "absent"
    else:
        assert invoke(reviewed).review_state == "absent"
    assert reached == [stage]
    assert timeline(reviewed) == (REVIEWED if family == "decision" else RESULT)
    with sessions() as db:
        assert not scoped_rows(db, Decision, data)
        assert not scoped_rows(db, TaskOutcomeRecord, data)
        assert db.get(Task, data.task_id).phase == "active"
        actions = {row.action for row in scoped_rows(db, AuditRecord, data)}
        assert "result.recorded" in actions
        assert ("result_review.recorded" in actions) == (family == "decision")
        assert actions.isdisjoint({"decision.recorded", "task.outcome_recorded"})
        assert len(scoped_rows(db, ResultReview, data)) == (family == "decision")


def test_terminal_failure_rolls_back_already_inserted_decision_event(reviewed, monkeypatch):  # noqa: F811
    reply = invoke(reviewed)
    _, sessions, data, _, _ = reviewed
    record = EventService.record

    def fail_terminal(db, **kwargs):
        record(db, **kwargs)
        if kwargs["event_type"] == "task.completed":
            last = [
                e.event_type
                for e in event_repository.list_for_task(db, data.actor.workspace_id, data.task_id)
            ]
            assert last[-2:] == ["decision.approved", "task.completed"]
            raise RuntimeError("terminal failure after both events")

    monkeypatch.setattr(EventService, "record", staticmethod(fail_terminal))
    assert decide(reviewed, reply).decision_state == "absent"
    assert timeline(reviewed) == REVIEWED
    with sessions() as db:
        assert not scoped_rows(db, Decision, data)
        assert not scoped_rows(db, TaskOutcomeRecord, data)
        assert db.get(Task, data.task_id).phase == "active"
        assert {a.action for a in scoped_rows(db, AuditRecord, data)}.isdisjoint(
            {"decision.recorded", "task.outcome_recorded"}
        )


@pytest.mark.parametrize("family", ("review", "decision"))
def test_lost_ack_leaves_exactly_committed_events(reviewed, monkeypatch, family):  # noqa: F811
    reply = invoke(reviewed) if family == "decision" else None
    commit = Session.commit
    target = "decision.approved" if family == "decision" else "result.review_passed"
    fired = []

    def lost_ack(db):
        has_target = any(
            isinstance(row, Event) and row.event_type == target for row in db.identity_map.values()
        )
        commit(db)
        if has_target and not fired:
            fired.append(True)
            raise RuntimeError("synthetic lost acknowledgement")

    # Retain the Event instance through commit so it is in the identity map.
    keep = []
    insert = event_repository.insert

    def retain(db, row):
        insert(db, row)
        keep.append(row)

    monkeypatch.setattr(event_repository, "insert", retain)
    monkeypatch.setattr(Session, "commit", lost_ack)
    if family == "decision":
        assert decide(reviewed, reply).decision_state == "recorded"
        assert decide(reviewed, reply).decision_state == "recorded"
        assert timeline(reviewed) == (*REVIEWED, "decision.approved", "task.completed")
    else:
        assert invoke(reviewed).review_state == "recorded"
        assert timeline(reviewed) == REVIEWED
    assert fired == [True]


def test_concurrent_review_same_result_emits_once(executable, monkeypatch):  # noqa: F811
    from app.core.review_witness import _issue

    first, reply = _capture(executable, monkeypatch)
    second = _issue(first.result_id, first.workspace_id, first.recording_invocation_id)
    barrier = Barrier(2, timeout=8)
    find = review_writer.store.find

    def racing_find(db, workspace_id, result_id):
        row = find(db, workspace_id, result_id)
        if row is None:
            barrier.wait()
        return row

    monkeypatch.setattr(review_writer.store, "find", racing_find)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(
            pool.map(
                lambda witness: review_writer._review_result(executable[1], witness),
                (first, second),
            )
        )
    assert results[0] == results[1] and results[0].state == "recorded"
    assert results[0].id is not None and reply.result_id == first.result_id
    assert timeline(executable) == REVIEWED


def test_pre_4b_review_and_decision_gain_no_events_on_replay(reviewed, monkeypatch):  # noqa: F811
    record = EventService.record

    def before_4b(db, **kwargs):
        if kwargs["event_type"] not in {*REVIEW_TYPES.values(), *DECISION_TYPES.values()}:
            record(db, **kwargs)

    with monkeypatch.context() as before:
        before.setattr(EventService, "record", staticmethod(before_4b))
        reply = invoke(reviewed)
        prior = decide(reviewed, reply)
        assert prior.decision_state == "recorded"
    expected = (*RESULT, "task.completed")
    assert timeline(reviewed) == expected
    assert invoke(reviewed).result_id == reply.result_id
    assert decide(reviewed, reply) == prior
    assert timeline(reviewed) == expected


def _event_arguments(db, data, reply, decision=None):
    task = db.get(Task, data.task_id)
    result = db.get(Result, reply.result_id)
    review = db.get(ResultReview, reply.review_id)
    if decision is None:
        return dict(
            event_type="result.review_passed",
            subject=result,
            task=task,
            workspace_id=data.actor.workspace_id,
            review=review,
        )
    return dict(
        event_type="decision.approved",
        subject=decision,
        task=task,
        workspace_id=data.actor.workspace_id,
        basis=(result, review),
    )


@pytest.mark.parametrize("kind", ("review", "decision"))
def test_committed_facts_never_gain_insert_evidence(reviewed, kind):  # noqa: F811
    reply = invoke(reviewed)
    outcome = decide(reviewed, reply) if kind == "decision" else None
    _, sessions, data, _, _ = reviewed
    with sessions(expire_on_commit=False) as db:
        with db.begin():
            cached = (
                db.get(Decision, outcome.decision_id)
                if outcome
                else db.get(ResultReview, reply.review_id)
            )
        with db.begin():
            args = _event_arguments(db, data, reply, cached if outcome else None)
            for operation in (db.flush, lambda: db.refresh(cached, ["outcome"])):
                operation()
                with pytest.raises(ValueError, match="current transaction"):
                    EventService.record(db, **args)
            db.refresh(cached)
            with pytest.raises(ValueError, match="freshly inserted"):
                EventService.record(db, **args)
    with sessions() as db:
        loaded = db.get(Decision, outcome.decision_id) if outcome else None
        args = _event_arguments(db, data, reply, loaded)
        with pytest.raises(ValueError, match="freshly inserted"):
            EventService.record(db, **args)


def test_same_transaction_decision_reload_preserves_insert_evidence(reviewed, monkeypatch):  # noqa: F811
    reply = invoke(reviewed)
    record = EventService.record
    observed = []

    def reload(db, **kwargs):
        if kwargs["event_type"] == "decision.approved":
            subject = kwargs["subject"]
            db.refresh(subject)
            observed.append(subject.id)
        record(db, **kwargs)

    monkeypatch.setattr(EventService, "record", staticmethod(reload))
    answer = decide(reviewed, reply)
    assert observed == [answer.decision_id] and answer.decision_state == "recorded"


@pytest.mark.parametrize(
    ("family", "case"),
    (
        ("review", "extra_basis"),
        ("review", "wrong_class"),
        ("review", "opposite_type"),
        ("review", "review_task"),
        ("review", "dirty_digest"),
        ("review", "review_result"),
        ("review", "review_workspace"),
        ("review", "deleted"),
        ("review", "pending"),
        ("decision", "extra_review"),
        ("decision", "wrong_shape"),
        ("decision", "opposite_type"),
        ("decision", "review_task"),
        ("decision", "dirty_digest"),
        ("decision", "review_result"),
        ("decision", "task_workspace"),
        ("decision", "decision_workspace"),
        ("decision", "review_workspace"),
        ("decision", "result_workspace"),
        ("decision", "result_task"),
        ("decision", "basis_ids"),
        ("decision", "failed_review"),
        ("decision", "detached"),
    ),
)
def test_4b_admission_and_lineage_refuse_before_event_write(reviewed, monkeypatch, family, case):  # noqa: F811
    reply = invoke(reviewed) if family == "decision" else None
    _, _, data, _, _ = reviewed
    record = EventService.record
    target = "decision.approved" if family == "decision" else "result.review_passed"
    reached = []

    def check(db, **kwargs):
        if kwargs["event_type"] != target:
            return record(db, **kwargs)
        decision = kwargs["subject"] if family == "decision" else None
        result, review = (
            kwargs["basis"] if decision is not None else (kwargs["subject"], kwargs["review"])
        )
        task = kwargs["task"]
        if case == "extra_basis":
            kwargs["basis"] = (result, review)
        elif case == "extra_review":
            kwargs["review"] = review
        elif case == "wrong_class":
            kwargs["review"] = task
        elif case == "wrong_shape":
            kwargs["basis"] = (result,)
        elif case == "opposite_type":
            kwargs["event_type"] = "decision.rejected" if decision else "result.review_failed"
        elif case == "review_task":
            review.task_id = data.second_task_id
        elif case == "dirty_digest":
            result.content_sha256 = "0" * 64
        elif case == "review_result":
            review.result_id = uuid4()
        elif case == "review_workspace":
            review.workspace_id = uuid4()
        elif case == "task_workspace":
            task.workspace_id = uuid4()
        elif case == "decision_workspace":
            decision.workspace_id = uuid4()
        elif case == "result_workspace":
            result.workspace_id = uuid4()
        elif case == "result_task":
            result.task_id = data.second_task_id
        elif case == "basis_ids":
            decision.basis_result_id = uuid4()
        elif case == "failed_review":
            review.outcome = "failed"
        elif case == "deleted":
            db.delete(review)
        elif case == "pending":
            replacement = ResultReview()
            db.add(replacement)
            kwargs["review"] = replacement
        elif case == "detached":
            db.expunge(decision)
        with pytest.raises(ValueError) as refusal:
            record(db, **kwargs)
        reached.append(case)
        raise refusal.value

    monkeypatch.setattr(EventService, "record", staticmethod(check))
    if family == "decision":
        assert decide(reviewed, reply).decision_state == "absent"
    else:
        assert invoke(reviewed).review_state == "absent"
    assert reached == [case]
    assert timeline(reviewed) == (REVIEWED if family == "decision" else RESULT)


def test_certified_basis_rejects_mismatched_review_task_and_digest(reviewed):  # noqa: F811
    # Persist the corrupt Review in the transaction before loading it as basis.
    # Bypass the owning eligibility check solely to exercise the service guard
    # with certified, rather than merely dirty, non-matching fields.
    from sqlalchemy import update

    reply = invoke(reviewed)
    _, sessions, data, _, _ = reviewed
    with sessions() as db:
        task = db.get(Task, data.task_id)
        result = db.get(Result, reply.result_id)
        review = db.get(ResultReview, reply.review_id)
        for field, value in (("task_id", data.second_task_id), ("result_content_sha256", "0" * 64)):
            with db.begin_nested() as scoped:
                db.execute(
                    update(ResultReview).where(ResultReview.id == review.id).values({field: value})
                )
                db.refresh(review)
                db.refresh(result)
                db.refresh(task)
                decision = Decision(
                    workspace_id=data.actor.workspace_id,
                    outcome="approve",
                    concerns_enterprise_object_id=data.source_id,
                    basis_result_id=result.id,
                    basis_review_id=review.id,
                    decided_by_actor_id=data.actor.actor_id,
                    decided_by_membership_id=data.actor.membership_id,
                    attribution_role="approved_by",
                    approver_is_run_requester=True,
                    request_key="guard-test",
                    request_digest="0" * 64,
                )
                db.add(decision)
                db.flush()
                with pytest.raises(ValueError, match="Review does not match"):
                    EventService.record(
                        db,
                        event_type="decision.approved",
                        subject=decision,
                        task=task,
                        workspace_id=task.workspace_id,
                        basis=(result, review),
                    )
                scoped.rollback()


def _mapping(tree, name):
    (mapping,) = [
        node.value
        for node in tree.body
        if isinstance(node, ast.Assign)
        and [ast.unparse(target) for target in node.targets] == [name]
    ]
    return ast.literal_eval(mapping)


def test_block5_type_and_call_site_matrix():
    assert _ADMITTED_TYPES == {
        "task.created",
        "runtime_session.started",
        "runtime_session.completed",
        "runtime_session.failed",
        "result.produced",
        *REVIEW_TYPES.values(),
        *DECISION_TYPES.values(),
        "task.completed",
        "task.cancelled",
    }
    app = Path(__file__).resolve().parents[1] / "app"
    emitters = {}
    readers = set()
    for path in (app / "services").glob("*.py"):
        tree = ast.parse(path.read_text())
        read_names = {"read_task"}
        repo_names = {"context_source_repository"}
        for imported in ast.walk(tree):
            if isinstance(imported, ast.ImportFrom):
                for name in imported.names:
                    if (
                        imported.module == "app.repositories.context_source_repository"
                        and name.name == "read_task"
                    ):
                        read_names.add(name.asname or name.name)
                    if (
                        imported.module == "app.repositories"
                        and name.name == "context_source_repository"
                    ):
                        repo_names.add(name.asname or name.name)
            elif isinstance(imported, ast.Import):
                for name in imported.names:
                    if name.name == "app.repositories.context_source_repository":
                        repo_names.add(name.asname or name.name)
        repo_names.add("app.repositories.context_source_repository")
        qualified_readers = {f"{name}.read_task" for name in repo_names}
        for node in ast.walk(tree):
            if not isinstance(node, ast.FunctionDef):
                continue
            for call in ast.walk(node):
                if not isinstance(call, ast.Call):
                    continue
                target = ast.unparse(call.func)
                site = (path.stem, node.name)
                if target == "EventService.record":
                    assert site not in emitters
                    emitters[site] = next(
                        ast.unparse(k.value) for k in call.keywords if k.arg == "event_type"
                    )
                if target in read_names or target in qualified_readers:
                    readers.add(site)
        if path.stem == "task_outcome_service":
            assert _mapping(tree, "_TERMINAL_EVENTS") == {
                "completed": "task.completed",
                "cancelled": "task.cancelled",
            }
        if path.stem == "decision_service":
            assert _mapping(tree, "_DECISION_EVENTS") == DECISION_TYPES
    assert readers == {
        ("runtime_execution_service", "_conclude"),
        ("runtime_result_service", "_insert"),
        ("runtime_review_service", "_insert"),
        ("task_view_service", "read"),
    }
    assert emitters == {
        ("task_service", "_create"): "'task.created'",
        ("runtime_start_service", "_write_start"): "'runtime_session.started'",
        ("runtime_execution_service", "_conclude"): (
            "'runtime_session.completed' if runtime.disposition == 'completed' "
            "else 'runtime_session.failed'"
        ),
        ("runtime_result_service", "_insert"): "'result.produced'",
        (
            "runtime_review_service",
            "_insert",
        ): "'result.review_passed' if review.outcome == 'passed' else 'result.review_failed'",
        ("decision_service", "_act"): "_DECISION_EVENTS[decision.outcome]",
        ("task_outcome_service", "_record_task_outcome"): "event_type",
    }


def test_exact_g1_g2_publication():
    from hashlib import sha256

    folder = Path(__file__).resolve().parents[2] / "00_ARCHITECTURE/07_AUDIT"
    for name, digest in AMENDMENTS.items():
        assert sha256((folder / name).read_bytes()).hexdigest() == digest
    block5 = folder / "ADW07_BLOCK5_MINIMAL_MVP_EVENT_RECORD_DECISION.md"
    assert sha256(block5.read_bytes()).hexdigest() == (
        "712eca74d6bad507f18cac554b4cd65436cddf941f1c72b9b7d2c8484d702123"
    )
    lines = (folder / "ADW07_DECISION_INDEX.md").read_text().splitlines(keepends=True)
    pointers = [row for row in lines if any(name in row for name in AMENDMENTS)]
    assert len(pointers) == 2 and all(row.startswith("| G") for row in pointers)
    assert all("BIZZI-OWNER-PACKET-AV-R128-R131-2026-12-03" in row for row in pointers)
    assert all(
        "deced6917cefd0bf310f116f28216ec863f31fb816210a2b9665eca4b202c969" in row
        for row in pointers
    )
    assert sha256("".join(row for row in lines if row not in pointers).encode()).hexdigest() == (
        "00fccf8b96e9ee0bbf898ddce84decdbab3c5d40d8e808d89d11d69d2038404d"
    )


@pytest.mark.parametrize("kind", ("review", "decision"))
def test_rolled_back_insert_evidence_cannot_be_reused(reviewed, monkeypatch, kind):  # noqa: F811
    record = EventService.record
    target = "decision.approved" if kind == "decision" else "result.review_passed"
    retained = []

    def refuse_after_flush(db, **kwargs):
        record(db, **kwargs)
        if kwargs["event_type"] == target:
            retained.append(kwargs["subject"] if kind == "decision" else kwargs["review"])
            raise RuntimeError("roll back the transaction owning this insert")

    if kind == "decision":
        reply = invoke(reviewed)
        monkeypatch.setattr(EventService, "record", staticmethod(refuse_after_flush))
        assert decide(reviewed, reply).decision_state == "absent"
    else:
        monkeypatch.setattr(EventService, "record", staticmethod(refuse_after_flush))
        reply = invoke(reviewed)
        assert reply.review_state == "absent"

    (rolled_back,) = retained
    _, sessions, data, _, _ = reviewed
    with sessions() as db:
        args = _event_arguments(db, data, reply, rolled_back if kind == "decision" else None)
        if kind == "review":
            args["review"] = rolled_back
        with pytest.raises(ValueError, match="Event subject"):
            record(db, **args)
    assert timeline(reviewed) == (REVIEWED if kind == "decision" else RESULT)
