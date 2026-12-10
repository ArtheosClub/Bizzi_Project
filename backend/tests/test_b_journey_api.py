"""Bounded WP29/WP32 evidence at the HTTP boundary and persisted snapshot."""

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select, text, update

from app import main
from app.api.business_request_intake import get_token_verifier
from app.core.authorization import AuthorizationService
from app.core.preproduction_guard import ExecutionPolicy, ScopeViolationError, resolve_policy
from app.core.request_context import RequestIDMiddleware
from app.db import session as provider
from app.db.base import Base
from app.models import (
    Decision,
    EnterpriseObject,
    Event,
    Result,
    ResultReview,
    RuntimeStartIdempotency,
    Task,
    TaskOutcomeRecord,
    User,
    Workspace,
    WorkspaceMembership,
)
from app.repositories import context_source_repository, event_repository, runtime_start_repository
from app.services import decision_service, runtime_execution_service, runtime_start_service
from app.services.runtime_adapter import AdapterFailure
from tests.test_preproduction_guard import CI_NAMES, CI_VALUES, install_ci_environment
from tests.test_slice1_runtime_start import scenario  # noqa: F401
from tests.test_slice2a_execution import executable  # noqa: F401
from tests.test_slice3b_decision import reviewed  # noqa: F401

TOKEN = {"Authorization": "Bearer synthetic-test-token"}
APPROVE_EVENTS = [
    "task.created",
    "runtime_session.started",
    "runtime_session.completed",
    "result.produced",
    "result.review_passed",
    "decision.approved",
    "task.completed",
]


def _client(fixture):
    _, _, _, policy, verifier = fixture
    api = main.create_application(policy)
    api.dependency_overrides[get_token_verifier] = lambda: verifier
    return TestClient(RequestIDMiddleware(api), raise_server_exceptions=False)


@pytest.fixture
def journey(reviewed):  # noqa: F811
    with _client(reviewed) as client:
        intake = client.post(
            "/business-requests",
            headers=TOKEN | {"Idempotency-Key": "synthetic-v2-journey"},
            json={
                "problem_statement": "An inventory review takes too long",
                "desired_outcome": "Shorten the review window",
                "approval_required": True,
            },
        )
        assert intake.status_code == 201, intake.text
        yield client, UUID(intake.json()["task_id"]), reviewed


def _view(client, task):
    return client.get(f"/tasks/{task}", headers=TOKEN)


def _run(client, task, key="run-1"):
    return client.post(f"/tasks/{task}/runs", headers=TOKEN | {"Idempotency-Key": key})


def _decide(client, task, result, outcome="approve", key="decision-1"):
    value = {"basis_result_id": result, "outcome": outcome}
    if outcome != "approve":
        value["rationale"] = "  Synthetic rationale  "
    return client.post(
        f"/tasks/{task}/decisions",
        headers=TOKEN | {"Idempotency-Key": key},
        json=value,
    )


def _snapshot(fixture):
    _, sessions, _, _, _ = fixture
    with sessions() as db:
        all_tables = Base.metadata.sorted_tables
        assert len(all_tables) == 27
        assert {
            "spend_months", "spend_reservations", "provider_dispatch_fences",
            "business_request_idempotency",
        } <= {
            table.name for table in all_tables
        }
        return {
            table.name: db.execute(select(table).order_by(*table.primary_key)).all()
            for table in all_tables
        }


def _assert_code(reply, status, code):
    assert reply.status_code == status, reply.text
    assert reply.json()["error"]["code"] == code
    assert reply.headers["X-Request-Id"]
    assert "retry-after" not in reply.headers


def test_approve_http_reads_exact_stored_provenance_and_replay(journey, monkeypatch):
    client, task, fixture = journey
    _, sessions, data, _, _ = fixture
    adapter = runtime_execution_service._ADAPTER
    calls = []

    def observe(*args):
        calls.append(True)
        return adapter(*args)

    monkeypatch.setattr(runtime_execution_service, "_ADAPTER", observe)
    started = _run(client, task)
    assert started.status_code == 200, started.text
    reply = started.json()
    assert set(reply) == {"session_id", "status", "session_phase", "disposition", "result_id"}
    assert reply["status"] == "started" and reply["disposition"] == "completed"
    before = _snapshot(fixture)
    replay = _run(client, task)
    assert replay.status_code == 200
    assert replay.json() == reply | {"status": "replay"}
    observed = _view(client, task)
    assert observed.status_code == 200, observed.text
    assert observed.json()["task"] == {
        "id": str(task),
        "phase": "active",
        "problem_statement": "An inventory review takes too long",
        "desired_outcome": "Shorten the review window",
        "approval_required": True,
        "business_area": None,
        "urgency": None,
        "known_constraints": None,
    }
    (attempt,) = observed.json()["attempts"]
    assert attempt["agent_definition_id"] == str(data.definition_id)
    assert attempt["review"]["outcome"] == "passed"
    assert len(calls) == 1 and _snapshot(fixture) == before
    accepted = _decide(client, task, reply["result_id"])
    assert accepted.status_code == 200, accepted.text
    final_before = _snapshot(fixture)
    repeated = _decide(client, task, reply["result_id"])
    assert repeated.json() == accepted.json()
    assert accepted.headers["X-Request-Id"] != repeated.headers["X-Request-Id"]
    final = _view(client, task).json()
    assert final["task"]["phase"] == "completed"
    assert final["attempts"] == [attempt]
    assert [row["event_type"] for row in final["timeline"]] == APPROVE_EVENTS
    result_id = UUID(reply["result_id"])
    decision_id = UUID(accepted.json()["decision_id"])
    with sessions() as db:
        result = db.get(Result, result_id)
        review = db.scalar(select(ResultReview).where(ResultReview.result_id == result_id))
        decision = db.get(Decision, decision_id)
        outcome = db.scalar(select(TaskOutcomeRecord).where(TaskOutcomeRecord.task_id == task))
        timeline = db.scalars(
            select(Event)
            .where(Event.task_id == task)
            .order_by(
                Event.recorded_at,
                Event.sequence,
            )
        ).all()
        assert result.task_id == task and str(result.source_session_id) == attempt["session_id"]
        assert (
            str(review.id) == attempt["review"]["id"]
            and review.result_content_sha256 == result.content_sha256
        )
        assert decision.basis_review_id == review.id and decision.basis_result_id == result.id
        assert decision.approver_is_run_requester and outcome.basis_decision_id == decision.id
        assert final["decisions"][0]["task_outcome"] == {
            "kind": "completed",
            "basis_attempt_seq": 1,
        }
        assert [(row["subject_kind"], row["subject_id"]) for row in final["timeline"]] == [
            (row.subject_kind, str(row.subject_id)) for row in timeline
        ]
        assert datetime.fromisoformat(attempt["concluded_at"]) == timeline[2].recorded_at
    assert _snapshot(fixture) == final_before


@pytest.mark.parametrize("outcome", ["reject", "rework"])
def test_reject_or_rework_with_linked_second_attempt(journey, outcome):
    client, task, fixture = journey
    first = _run(client, task).json()
    decision = _decide(client, task, first["result_id"], outcome)
    assert decision.status_code == 200, decision.text
    current = _view(client, task).json()
    if outcome == "reject":
        assert current["task"]["phase"] == "cancelled"
        assert [row["event_type"] for row in current["timeline"]][-2:] == [
            "decision.rejected",
            "task.cancelled",
        ]
        return
    assert current["task"]["phase"] == "active"
    second = _run(client, task, "run-2")
    assert second.status_code == 200, second.text
    baseline = _snapshot(fixture)
    _assert_code(_decide(client, task, first["result_id"], key="stale"), 404, "not_found")
    assert _snapshot(fixture) == baseline
    accepted = _decide(client, task, second.json()["result_id"], key="decision-2")
    assert accepted.status_code == 200, accepted.text
    final = _view(client, task).json()
    assert final["task"]["phase"] == "completed"
    assert [a["session_id"] for a in final["attempts"]] == [
        first["session_id"],
        second.json()["session_id"],
    ]
    assert [d["basis_result_id"] for d in final["decisions"]] == [
        first["result_id"],
        second.json()["result_id"],
    ]
    assert [d["task_outcome"]["basis_attempt_seq"] for d in final["decisions"]] == [1, 2]
    events = [row["event_type"] for row in final["timeline"]]
    assert events.index("decision.rework_requested") < len(events) - 1 - events[::-1].index(
        "runtime_session.started"
    )
    assert events[-2:] == ["decision.approved", "task.completed"]


@pytest.mark.parametrize("change", ["revoke", "role"])
def test_writer_refuses_binding_changed_after_identity(journey, monkeypatch, change):
    client, task, fixture = journey
    _, sessions, data, _, _ = fixture
    result = _run(client, task).json()["result_id"]
    writer = decision_service.decide_and_close
    snapshots = []

    def before_writer(*args, **kwargs):
        if change == "revoke":
            with sessions.begin() as db:
                db.delete(db.get(WorkspaceMembership, data.actor.membership_id))
        else:
            # The current schema only allows owner. Inject the changed fact at
            # the writer policy boundary, keeping its actual check in place.
            assert_decision = AuthorizationService.assert_decision_record

            def changed_role(self, context, **facts):
                return assert_decision(self, context, **(facts | {"role": "member"}))

            monkeypatch.setattr(AuthorizationService, "assert_decision_record", changed_role)
        snapshots.append(_snapshot(fixture))
        return writer(*args, **kwargs)

    monkeypatch.setattr(decision_service, "decide_and_close", before_writer)
    _assert_code(_decide(client, task, result), 404, "not_found")
    assert len(snapshots) == 1 and snapshots[0] == _snapshot(fixture)


def test_read_snapshot_stays_coherent_and_releases_locks(journey, monkeypatch):
    client, task, fixture = journey
    _, sessions, data, _, _ = fixture
    read_task = context_source_repository.read_task

    def commit_between_steps(*args):
        with sessions.begin() as db:
            db.execute(text("SET LOCAL lock_timeout = '1s'"))
            db.execute(
                update(User)
                .where(User.id == data.actor.actor_id)
                .values(deactivated_at=datetime.now(UTC))
            )
            source_id = db.get(Task, task).source_object_id
            db.execute(
                update(EnterpriseObject)
                .where(EnterpriseObject.id == source_id)
                .values(
                    request_desired_outcome="concurrent change",
                )
            )
        return read_task(*args)

    monkeypatch.setattr(context_source_repository, "read_task", commit_between_steps)
    view = _view(client, task)
    assert view.status_code == 200, view.text
    assert view.json()["task"]["desired_outcome"] == "Shorten the review window"
    _assert_code(_view(client, task), 404, "not_found")
    with sessions.begin() as db:
        db.execute(text("SET LOCAL lock_timeout = '1s'"))
        db.scalar(select(Task.id).where(Task.id == task).with_for_update())


@pytest.mark.parametrize(
    ("count", "limit"), [(50, "attempt"), (51, "attempt"), (200, "event"), (201, "event")]
)
def test_complete_response_caps(journey, monkeypatch, count, limit):
    client, task, fixture = journey
    if limit == "attempt":
        assert _run(client, task).status_code == 200
        list_rows = runtime_start_repository.list_for_task
        monkeypatch.setattr(
            runtime_start_repository, "list_for_task", lambda *a: list_rows(*a) * count
        )
    else:
        list_rows = event_repository.list_for_task
        monkeypatch.setattr(event_repository, "list_for_task", lambda *a: list_rows(*a) * count)
    before = _snapshot(fixture)
    response = _view(client, task)
    if count in (51, 201):
        _assert_code(response, 503, "task_view_limit")
    else:
        assert response.status_code == 200, response.text
        assert len(response.json()["attempts" if limit == "attempt" else "timeline"]) == count
    assert _snapshot(fixture) == before


def test_invalid_source_and_foreign_paths_are_uniform_and_read_only(journey, monkeypatch):
    client, task, fixture = journey
    real = context_source_repository.read_source

    def malformed(*args):
        source = real(*args)
        args[0].expunge(source)
        source.request_problem_statement = " "
        return source

    monkeypatch.setattr(context_source_repository, "read_source", malformed)
    before = _snapshot(fixture)
    unknown = _view(client, uuid4())
    _assert_code(unknown, 404, "not_found")
    assert _view(client, task).json() == unknown.json()
    assert _snapshot(fixture) == before


def test_validation_precedence_and_no_leak(journey):
    client, task, fixture = journey
    before = _snapshot(fixture)
    for path in ("runs", "decisions"):
        url = f"/tasks/SECRET-PATH/{path}"
        _assert_code(client.post(url, content=b"SECRET-BODY"), 401, "unauthenticated")
        malformed = client.post(url, headers=TOKEN, content=b"SECRET-BODY")
        _assert_code(malformed, 422, "validation_error")
        assert "SECRET" not in malformed.text
    url = f"/tasks/{task}/decisions"
    for body in (
        b'{"outcome":"approve","outcome":"reject"}',
        b'{"SECRET":"field"}',
        b'{"outcome":"approve","rationale":null}',
        b" " * (32 * 1024 + 1),
    ):
        _assert_code(
            client.post(url, headers=TOKEN | {"Idempotency-Key": "key"}, content=body),
            422,
            "validation_error",
        )
    _assert_code(
        client.post(
            f"/tasks/{task}/runs",
            headers=[*TOKEN.items(), ("Idempotency-Key", "one"), ("Idempotency-Key", "two")],
        ),
        422,
        "validation_error",
    )
    assert _snapshot(fixture) == before


def test_read_refuses_revoked_membership_before_snapshot(journey):
    client, task, fixture = journey
    _, sessions, data, _, _ = fixture
    with sessions.begin() as db:
        db.delete(db.get(WorkspaceMembership, data.actor.membership_id))
    before = _snapshot(fixture)
    _assert_code(_view(client, task), 404, "not_found")
    assert _snapshot(fixture) == before


def test_start_no_durable_result_and_unexpected_failure_are_static(journey, monkeypatch):
    from app.api import task_journey

    client, task, fixture = journey
    baseline = _snapshot(fixture)
    monkeypatch.setattr(
        task_journey,
        "start_and_execute",
        lambda *a, **k: runtime_start_service.StartReply(
            runtime_start_service.StartStatus.NO_DURABLE_RESULT
        ),
    )
    _assert_code(_run(client, task), 409, "start_no_durable_result")

    def fail(*args, **kwargs):
        raise ValueError("UNEXPECTED-INTERNAL-DETAIL")

    monkeypatch.setattr(task_journey, "start_and_execute", fail)
    response = _run(client, task)
    _assert_code(response, 500, "internal_error")
    assert "UNEXPECTED-INTERNAL-DETAIL" not in response.text
    assert "UNEXPECTED-INTERNAL-DETAIL" not in str(response.headers)
    assert _snapshot(fixture) == baseline


def test_start_rejects_body_without_writes(journey):
    client, task, fixture = journey
    before = _snapshot(fixture)
    reply = client.post(
        f"/tasks/{task}/runs",
        headers=TOKEN | {"Idempotency-Key": "run-1"},
        content=b"unexpected",
    )
    _assert_code(reply, 422, "validation_error")
    assert _snapshot(fixture) == before


@pytest.fixture
def foreign_task(journey):
    _, _, fixture = journey
    _, sessions, data, _, _ = fixture
    with sessions.begin() as db:
        owner = User(auth_issuer="synthetic-other", auth_subject=str(uuid4()))
        db.add(owner)
        db.flush()
        workspace = Workspace(owner_id=owner.id, name="Synthetic foreign")
        db.add(workspace)
        db.flush()
        foreign = Task(workspace_id=workspace.id, phase="active")
        db.add(foreign)
        db.flush()
        foreign_id, workspace_id, owner_id = foreign.id, workspace.id, owner.id
    try:
        yield foreign_id
    finally:
        with sessions.begin() as db:
            db.execute(delete(Task).where(Task.id == foreign_id))
            db.execute(delete(Workspace).where(Workspace.id == workspace_id))
            db.execute(delete(User).where(User.id == owner_id, User.id != data.actor.actor_id))


def test_start_key_parity_conflict_expiry_and_pending(journey, foreign_task):
    client, task, fixture = journey
    _, sessions, data, _, _ = fixture
    unknown = uuid4()
    assert _view(client, unknown).json() == _view(client, foreign_task).json()
    baseline = _snapshot(fixture)
    for target in (unknown, foreign_task):
        _assert_code(_run(client, target, "unused"), 404, "not_found")
    assert _snapshot(fixture) == baseline
    first = _run(client, task)
    assert first.status_code == 200, first.text
    conflict = _run(client, unknown)
    _assert_code(conflict, 409, "start_conflict")
    assert (
        conflict.json()
        == _run(client, foreign_task).json()
        == _run(client, data.second_task_id).json()
    )
    with sessions.begin() as db:
        now = datetime.now(UTC)
        db.execute(
            update(RuntimeStartIdempotency)
            .where(RuntimeStartIdempotency.task_id == task)
            .values(
                created_at=now - timedelta(days=2),
                expires_at=now - timedelta(days=1),
            )
        )
    baseline = _snapshot(fixture)
    expired = _run(client, unknown)
    _assert_code(expired, 409, "start_key_expired")
    assert expired.json() == _run(client, foreign_task).json()
    with sessions.begin() as db:
        assert runtime_start_repository.try_key(
            db, runtime_start_service._key(data.actor, "contended")
        )
        pending = _run(client, unknown, "contended")
        _assert_code(pending, 409, "start_pending")
        assert pending.json() == _run(client, foreign_task, "contended").json()
    assert _snapshot(fixture) == baseline


def test_no_call_is_scoped_and_never_admits_decision(scenario, monkeypatch):  # noqa: F811
    _, _, data, _, _ = scenario

    def unexpected(*args):
        pytest.fail("No-call must not invoke the adapter")

    monkeypatch.setattr(runtime_execution_service, "_ADAPTER", unexpected)
    with _client(scenario) as client:
        started = _run(client, data.task_id)
        assert started.status_code == 200, started.text
        assert started.json()["result_id"] is None
        (attempt,) = _view(client, data.task_id).json()["attempts"]
        assert attempt["result"] is None and attempt["review"] is None
        baseline = _snapshot(scenario)
        _assert_code(_decide(client, data.task_id, str(uuid4())), 404, "not_found")
        assert _snapshot(scenario) == baseline


def test_failed_attempt_cannot_admit_decision(journey, monkeypatch):
    client, task, fixture = journey

    def fail(*args):
        raise AdapterFailure("adapter_failure")

    monkeypatch.setattr(runtime_execution_service, "_ADAPTER", fail)
    started = _run(client, task)
    assert started.status_code == 200, started.text
    (attempt,) = _view(client, task).json()["attempts"]
    assert attempt["disposition"] == "failed" and attempt["result"] is None
    baseline = _snapshot(fixture)
    _assert_code(_decide(client, task, str(uuid4())), 404, "not_found")
    assert _snapshot(fixture) == baseline


@pytest.mark.parametrize("review_case", ["missing", "failed", "mismatched", "different_task"])
def test_decision_refuses_invalid_lineage(journey, review_case):
    client, task, fixture = journey
    _, sessions, data, _, _ = fixture
    result = _run(client, task).json()["result_id"]
    result_id = UUID(result)
    with sessions.begin() as db:
        review = db.scalar(select(ResultReview).where(ResultReview.result_id == result_id))
        if review_case == "missing":
            db.delete(review)
        elif review_case == "failed":
            review.outcome, review.reasons = "failed", ["assumptions_missing"]
        elif review_case == "mismatched":
            review.result_content_sha256 = "f" * 64
    baseline = _snapshot(fixture)
    target = data.second_task_id if review_case == "different_task" else task
    _assert_code(_decide(client, target, result), 404, "not_found")
    response = _view(client, target)
    assert response.status_code == 200 and not response.json()["decisions"]
    assert _snapshot(fixture) == baseline


def test_changed_decision_payload_and_typed_uncertainty(journey, monkeypatch):
    client, task, fixture = journey
    result = _run(client, task).json()["result_id"]
    original = decision_service.decide_and_close
    for state in (decision_service.DecisionState.ABSENT, decision_service.DecisionState.UNKNOWN):
        monkeypatch.setattr(
            decision_service,
            "decide_and_close",
            lambda *a, state=state, **k: decision_service.DecisionReply(state),
        )
        baseline = _snapshot(fixture)
        _assert_code(_decide(client, task, result), 503, f"decision_{state}")
        assert _snapshot(fixture) == baseline
    monkeypatch.setattr(decision_service, "decide_and_close", original)
    assert _decide(client, task, result).status_code == 200
    baseline = _snapshot(fixture)
    _assert_code(_decide(client, task, result, "reject"), 404, "not_found")
    assert _snapshot(fixture) == baseline


def test_default_app_absence_health_and_rejecting_verifier(execution_policy):
    with TestClient(main.app) as default:
        task = uuid4()
        for method, path in [("GET", ""), ("POST", "/runs"), ("POST", "/decisions")]:
            _assert_code(default.request(method, f"/tasks/{task}{path}"), 404, "not_found")
        assert default.get("/health").status_code == 200
    with TestClient(RequestIDMiddleware(main.create_application(execution_policy))) as bounded:
        _assert_code(bounded.post("/tasks/bad/runs", headers=TOKEN), 401, "unauthenticated")


def test_journey_engine_disposed_on_success(journey, monkeypatch):
    client, task, fixture = journey
    real = provider.create_engine
    disposed = []

    def engine_with_disposal_probe(*args, **kwargs):
        engine = real(*args, **kwargs)
        dispose = engine.dispose

        def observe_dispose():
            disposed.append(True)
            dispose()

        monkeypatch.setattr(engine, "dispose", observe_dispose)
        return engine

    monkeypatch.setattr(provider, "create_engine", engine_with_disposal_probe)
    before = _snapshot(fixture)
    request = _view(client, task)
    assert request.status_code == 200 and disposed == [True]
    assert _snapshot(fixture) == before


@pytest.mark.parametrize(
    "case", ["compose", "production", "wrong_destination", "override", "wrong_engine"]
)
def test_engine_refusal_before_connection(execution_policy, monkeypatch, case):
    if case == "compose":
        env = dict(zip(CI_NAMES, CI_VALUES, strict=True))
        env["GITHUB_JOB"] = "compose-e2e"
        install_ci_environment(monkeypatch, env)
        policy = resolve_policy("ci_compose")
    elif case == "production":
        policy = ExecutionPolicy("production")
    else:
        policy = execution_policy
    database_url = provider.get_settings().database_url
    if case == "wrong_destination":
        monkeypatch.setenv("DATABASE_URL", database_url.replace("bizzi_test", "bizzi_prod"))
        provider.get_settings.cache_clear()
    if case == "override":
        monkeypatch.setenv("PGHOST", "outside")

    def fail_construct(*a, **k):
        pytest.fail("Must stop before creating an Engine")

    if case == "wrong_engine":
        from sqlalchemy import create_engine

        bad_engine = create_engine("sqlite://")
        disposed = []
        monkeypatch.setattr(bad_engine, "dispose", lambda: disposed.append(True))
        monkeypatch.setattr(bad_engine, "connect", fail_construct)
        monkeypatch.setattr(provider, "create_engine", lambda *a, **k: bad_engine)
    else:
        monkeypatch.setattr(provider, "create_engine", fail_construct)
    try:
        with pytest.raises(ScopeViolationError):
            next(provider.get_engine_for_policy(policy))
        if case == "wrong_engine":
            assert disposed == [True]
        if case == "compose":
            with pytest.raises(ScopeViolationError):
                main.create_application(policy)
    finally:
        provider.get_settings.cache_clear()
