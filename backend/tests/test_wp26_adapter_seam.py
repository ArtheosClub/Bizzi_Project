"""WP26 rev3 synthetic adapter contract and guarded continuation evidence."""

import ast
from dataclasses import replace
from inspect import signature
from pathlib import Path
from unittest.mock import Mock

import pytest
from sqlalchemy import select

from app.core.errors import AccessDeniedError
from app.models import (
    AuditRecord,
    Event,
    Result,
    ResultReview,
    RuntimeConclusionIdempotency,
    RuntimeConclusionTransition,
    RuntimeOutputHandoff,
    RuntimeSession,
    RuntimeStartTransition,
)
from app.services import runtime_adapter as seam
from app.services import runtime_execution_service as runner
from app.services import synthetic_adapter
from app.services.runtime_contracts import TARGET, digest
from app.services.runtime_start_service import StartStatus
from tests.test_slice1_runtime_start import scenario  # noqa: F401
from tests.test_slice2a_execution import counts, executable, invoke  # noqa: F401
from tests.test_slice4a_events import REVIEWED, START, scoped_rows, timeline


def fail_on_call(*args, **kwargs):
    pytest.fail("unexpected invocation")


@pytest.mark.parametrize(
    ("case", "reason", "identity_class"),
    [
        ("typed_failure", "provider_error", "unobserved"),
        ("wrong_wrapper", "provider_error", "unobserved"),
        ("non_dict", "provider_error", "unobserved"),
        ("non_string_key", "provider_error", "unobserved"),
        ("short_identity", "provider_error", "unobserved"),
        ("non_string_identity", "provider_error", "unobserved"),
        ("empty_identity", "provider_error", "unobserved"),
        ("no_identity", "unobserved_identity", "unobserved"),
        ("foreign_identity", "reported_mismatch", "reported_mismatch"),
        ("reference_matching", "invalid_output", "matching"),
        ("reference_conflicting", "invalid_output", "matching"),
        ("missing_key", "invalid_output", "matching"),
        ("extra_key", "invalid_output", "matching"),
        ("long_text", "invalid_output", "matching"),
        ("long_list", "invalid_output", "matching"),
        ("wrong_text_type", "invalid_output", "matching"),
        ("wrong_list_type", "invalid_output", "matching"),
        ("wrong_item_type", "invalid_output", "matching"),
        ("nul_text", "invalid_output", "matching"),
        ("nul_item", "invalid_output", "matching"),
        ("bad_confidence", "invalid_output", "matching"),
        ("non_bool_approval", "invalid_output", "matching"),
    ],
)
def test_closed_adapter_reply_failures(
    executable,  # noqa: F811
    monkeypatch,
    caplog,
    case,
    reason,
    identity_class,
):
    _, sessions, data, _, _ = executable
    fields = {
        "extra_key": ("unapproved_field", "raw-test-marker"),
        "long_text": ("likely_root_cause", "a" * 2001),
        "long_list": ("observed_symptoms", ["a"] * 21),
        "wrong_text_type": ("likely_root_cause", True),
        "wrong_list_type": ("observed_symptoms", "text"),
        "wrong_item_type": ("observed_symptoms", [False]),
        "nul_text": ("likely_root_cause", "a\0b"),
        "nul_item": ("observed_symptoms", ["a\0b"]),
        "bad_confidence": ("confidence", "unknown"),
        "non_bool_approval": ("approval_required", "yes"),
    }

    def invalid(detached, selector):
        reply = synthetic_adapter.respond(detached, selector)
        output = dict(reply.output)
        identity = reply.observed_identity
        if case == "typed_failure":
            raise seam.AdapterFailure("raw-test-marker")
        if case == "wrong_wrapper":
            return "raw-test-marker"
        if case == "non_dict":
            return seam.AdapterReply(identity, [])
        if case == "non_string_key":
            output[1] = "raw-test-marker"
        if case == "short_identity":
            identity = ("different",)
        elif case == "non_string_identity":
            identity = (*selector[:3], 1)
        elif case == "empty_identity":
            identity = (*selector[:3], "")
        elif case == "no_identity":
            identity = None
        elif case == "foreign_identity":
            identity = (*selector[:3], "foreign")
        elif case == "reference_matching":
            output["task_id"] = str(data.task_id)
        elif case == "reference_conflicting":
            output["task_id"] = "foreign"
        elif case == "missing_key":
            del output["likely_root_cause"]
        elif case in fields:
            field, value = fields[case]
            output[field] = value
        return seam.AdapterReply(identity, output)

    mocked = Mock(side_effect=invalid)
    monkeypatch.setattr(runner, "_ADAPTER", mocked)
    reply = invoke(executable)
    assert mocked.call_count == 1
    assert reply.disposition == "failed" and reply.session_phase == "concluded"
    with sessions() as db:
        (transition,) = scoped_rows(db, RuntimeConclusionTransition, data)
        assert transition.reason == reason and transition.disposition == "failed"
        assert transition.observations == {
            "synthetic": True,
            "identity": identity_class,
            "adapter_contract": seam.ADAPTER_CONTRACT,
        }
        assert all(
            not scoped_rows(db, model, data)
            for model in (RuntimeOutputHandoff, Result, ResultReview)
        )
        (fact,) = scoped_rows(db, RuntimeConclusionIdempotency, data)
        assert fact.material_evidence["report_digest"] == digest(
            {
                "reason": reason,
                "observed_identity": identity_class,
                "result": None,
            }
        )
    assert timeline(executable) == (*START, "runtime_session.failed")
    assert "raw-test-marker" not in caplog.text


def test_bad_input_refused_before_invocation(executable, monkeypatch):  # noqa: F811
    project = runner.project

    def bad_projection(*args):
        return project(*args) | {"problem_statement": 7}

    monkeypatch.setattr(runner, "project", bad_projection)
    monkeypatch.setattr(runner, "_ADAPTER", fail_on_call)
    reply = invoke(executable)
    assert reply.session_phase == "running" and reply.disposition is None
    assert counts(executable) == (1, 1, 1, 0, 0, 1)
    assert timeline(executable) == START
    _, sessions, data, _, _ = executable
    with sessions() as db:
        assert all(
            not scoped_rows(db, model, data)
            for model in (RuntimeConclusionIdempotency, RuntimeOutputHandoff, Result, ResultReview)
        )


def test_detached_input_and_durable_handoff(executable, monkeypatch):  # noqa: F811
    _, sessions, data, _, _ = executable
    project = runner.project
    seen = []
    projected = []

    def capture(*args):
        envelope = project(*args)
        projected.append(envelope)
        return envelope

    def observe(detached, selector):
        envelope = projected[-1]
        assert detached is not envelope
        assert detached == {k: envelope[k] for k in seam.ADAPTER_INPUT_KEYS if k in envelope}
        assert {"task_id", "source_id", *runner.SELECTOR_KEYS}.isdisjoint(detached)
        original_digest = digest(envelope)
        reply = synthetic_adapter.respond(detached, selector)
        seen.append((reply, selector))
        detached["problem_statement"] = "changed in adapter input"
        assert digest(envelope) == original_digest
        return reply

    monkeypatch.setattr(runner, "project", capture)
    monkeypatch.setattr(runner, "_ADAPTER", observe)
    reply = invoke(executable)
    assert reply.disposition == "completed" and reply.review_outcome == "passed"
    with sessions() as db:
        (start,) = scoped_rows(db, RuntimeStartTransition, data)
        (output,) = scoped_rows(db, RuntimeOutputHandoff, data)
        (conclusion,) = scoped_rows(db, RuntimeConclusionTransition, data)
        (result,) = scoped_rows(db, Result, data)
        (review,) = scoped_rows(db, ResultReview, data)
        observed, selector = seen[0]
        assert observed.observed_identity == TARGET == selector
        assert selector == tuple(start.e1_pin[key] for key in runner.SELECTOR_KEYS)
        expected = dict(observed.output) | {
            "task_id": str(data.task_id),
            "package_id": str(reply.package_id),
            "session_id": str(reply.session_id),
        }
        assert output.content == result.content == expected
        assert result.source_session_id == reply.session_id
        assert result.recorder_principal == conclusion.effective_principal
        assert result.recorder_principal == "platform_runtime_alpha"
        assert result.recording_invocation_id != reply.dispatch_invocation_id
        assert review.result_id == result.id
        assert conclusion.observations == {
            "synthetic": True,
            "identity": "matching",
            "adapter_contract": seam.ADAPTER_CONTRACT,
        }
        actions = {row.action for row in scoped_rows(db, AuditRecord, data)}
        assert {"runtime_session.concluded", "result.recorded", "result_review.recorded"} <= actions
    assert timeline(executable) == REVIEWED
    assert invoke(executable).result_id == reply.result_id and len(seen) == 1


@pytest.mark.parametrize("late_event_failure", [False, True])
def test_failure_cannot_begin_wp28(executable, monkeypatch, late_event_failure):  # noqa: F811
    _, sessions, data, _, _ = executable
    if late_event_failure:
        record = runner.EventService.record

        def fail_after_event(db, **kwargs):
            record(db, **kwargs)
            if kwargs["event_type"] == "runtime_session.completed":
                assert scoped_rows(db, RuntimeOutputHandoff, data)
                assert any(
                    row.event_type == "runtime_session.completed"
                    for row in scoped_rows(db, Event, data)
                )
                assert any(
                    row.action == "runtime_session.concluded"
                    for row in scoped_rows(db, AuditRecord, data)
                )
                raise RuntimeError("synthetic post-insert failure")

        monkeypatch.setattr(runner.EventService, "record", staticmethod(fail_after_event))
    else:

        def fail_inside_adapter(*args):
            raise RuntimeError("unexpected adapter defect")

        monkeypatch.setattr(runner, "_ADAPTER", fail_inside_adapter)

    monkeypatch.setattr(runner, "_continue_after_commit", fail_on_call)
    with pytest.raises(
        RuntimeError, match="synthetic post-insert failure|unexpected adapter defect"
    ):
        invoke(executable)
    assert timeline(executable) == START
    assert counts(executable) == (1, 1, 1, 0, 0, 1)
    with sessions() as db:
        assert all(
            not scoped_rows(db, model, data)
            for model in (RuntimeConclusionIdempotency, RuntimeOutputHandoff, Result, ResultReview)
        )


@pytest.mark.parametrize("rollback", [False, True])
def test_no_call_retains_p1_without_adapter_or_capability(
    scenario,  # noqa: F811
    monkeypatch,
    rollback,
):
    _, sessions, data, _, _ = scenario
    for name in ("adapter_input", "_ADAPTER", "_DispatchCapability"):
        monkeypatch.setattr(runner, name, fail_on_call)
    if rollback:
        record = runner.AuditService.record

        def fail_start(db, **kwargs):
            record(db, **kwargs)
            if kwargs["action"] == "runtime_session.started":
                raise RuntimeError("late no-call start failure")

        monkeypatch.setattr(runner.AuditService, "record", staticmethod(fail_start))
        with pytest.raises(RuntimeError, match="late no-call start failure"):
            invoke(scenario)
        assert counts(scenario) == (0, 0, 0, 0, 0, 0)
        assert timeline(scenario) == START[:1]
    else:
        reply = invoke(scenario)
        assert reply.status == StartStatus.STARTED and reply.dispatch_invocation_id is None
        assert reply.session_phase == "running"
        assert invoke(scenario, "second-attempt").status == StartStatus.REFUSED
        assert counts(scenario) == (0, 1, 1, 0, 0, 1)
        assert timeline(scenario) == START
        with sessions() as db:
            (start,) = scoped_rows(db, RuntimeStartTransition, data)
            assert start.package_id == reply.package_id and start.dispatch_invocation_id is None
    with sessions() as db:
        assert all(
            not scoped_rows(db, model, data)
            for model in (RuntimeConclusionIdempotency, RuntimeOutputHandoff, Result, ResultReview)
        )


@pytest.mark.parametrize("stored_version", [None, seam.ADAPTER_CONTRACT, "bizzi-adapter/other"])
def test_authorized_conclusion_replay_preserves_observations_and_evidence(
    executable,  # noqa: F811
    monkeypatch,
    stored_version,
):
    conclude = runner._conclude
    captured = []
    adapter = Mock(side_effect=synthetic_adapter.respond)

    def capture(db, runtime, start, report):
        captured.append(report)
        return conclude(db, runtime, start, report)

    monkeypatch.setattr(runner, "_conclude", capture)
    monkeypatch.setattr(runner, "_ADAPTER", adapter)
    reply = invoke(executable)
    _, sessions, data, _, _ = executable
    with sessions.begin() as db:
        (transition,) = scoped_rows(db, RuntimeConclusionTransition, data)
        expected = {"synthetic": True, "identity": "matching"}
        if stored_version is not None:
            expected["adapter_contract"] = stored_version
        transition.observations = expected
    with sessions.begin() as db:
        runtime = db.get(RuntimeSession, reply.session_id)
        (start,) = scoped_rows(db, RuntimeStartTransition, data)
        models = (
            RuntimeSession,
            RuntimeConclusionTransition,
            RuntimeConclusionIdempotency,
            RuntimeOutputHandoff,
            AuditRecord,
            Event,
            Result,
            ResultReview,
        )

        def snapshot():
            return [
                db.execute(
                    select(model.__table__)
                    .where(model.workspace_id == data.actor.workspace_id)
                    .order_by(model.__table__.primary_key.columns.values()[0])
                ).all()
                for model in models
            ]

        before = snapshot()
        assert conclude(db, runtime, start, captured[0]) == "completed"
        assert snapshot() == before and not (db.new or db.dirty or db.deleted)
        with pytest.raises(AccessDeniedError):
            conclude(db, runtime, start, replace(captured[0], reason="conflict"))
        assert snapshot() == before and not (db.new or db.dirty or db.deleted)
    assert len(captured) == adapter.call_count == 1


def test_adapter_import_boundary_and_signature():
    app = Path(seam.__file__).resolve().parents[1]
    services = app / "services"
    seam_name = "app.services.runtime_adapter"
    adapter_name = "app.services.synthetic_adapter"

    def imports(path):
        result = set()
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.Import):
                result.update(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                if node.level:
                    result.add("." * node.level + (node.module or ""))
                else:
                    result.add(node.module)
                result.update(
                    f"{node.module}.{alias.name}"
                    for alias in node.names
                    if node.module == "app.services"
                )
        return result

    # These are both local nodes in the adapter's dependency closure.
    assert imports(services / "runtime_adapter.py") <= {"dataclasses", "collections.abc", "typing"}
    assert imports(services / "synthetic_adapter.py") == {seam_name}
    importers = []
    for path in app.rglob("*.py"):
        names = imports(path)
        # Catch package-relative imports alongside absolute module imports.
        if adapter_name in names or (
            ".synthetic_adapter" in names
            or any(
                isinstance(node, ast.ImportFrom)
                and node.level
                and any(alias.name == "synthetic_adapter" for alias in node.names)
                for node in ast.walk(ast.parse(path.read_text()))
            )
        ):
            importers.append(path)
    assert importers == [services / "runtime_execution_service.py"]
    assert tuple(signature(synthetic_adapter.respond).parameters) == ("adapter_input", "selector")
    assert synthetic_adapter.FIXTURE_IDENTITY == TARGET
    assert (
        synthetic_adapter.respond(
            {"problem_statement": "synthetic"}, (*TARGET[:3], "foreign")
        ).observed_identity
        == TARGET
    )
    assert not hasattr(runner, "_respond")
    assert not hasattr(runner, "_SyntheticResponderError")
