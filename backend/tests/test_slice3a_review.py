"""Approved synthetic Review contract, admission and persistence checks."""

from dataclasses import replace
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy import delete, inspect, select, text, update
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.core.actor_context import ActorContext, ServiceActorContext
from app.core.authorization import (
    REVIEW_BASIS,
    REVIEW_ORIGIN,
    REVIEW_PRINCIPAL,
    AuthorizationService,
    ReviewBinding,
)
from app.core.errors import AccessDeniedError
from app.core.review_witness import _FreshResult
from app.models import (
    AuditRecord,
    ContextPackage,
    Event,
    Result,
    ResultReview,
    RuntimeSession,
    RuntimeStartTransition,
    Task,
)
from app.services import runtime_execution_service as runner
from app.services import runtime_review_service as writer
from app.services.audit_service import AuditService
from app.services.runtime_adapter import AdapterReply
from app.services.runtime_contracts import digest
from tests.slice1_migration import migrate_slice3a, migrate_slice3b
from tests.test_slice1_runtime_start import scenario  # noqa: F401
from tests.test_slice2a_execution import executable, invoke  # noqa: F401


def _snapshot(db, workspace):
    return [
        db.scalars(select(model.id).where(model.workspace_id == workspace)).all()
        for model in (Task, Event)
    ]


def _capture(executable, monkeypatch):  # noqa: F811
    witnesses = []

    def capture(_, witness):
        witnesses.append(witness)
        return writer.ReviewReply(writer.ReviewState.ABSENT)

    with monkeypatch.context() as patch:
        patch.setattr(runner, "_review_result", capture)
        reply = invoke(executable)
    (witness,) = witnesses
    assert reply.result_state == "recorded"
    return witness, reply


def _audit_rows(db, workspace):
    return db.scalars(
        select(AuditRecord).where(
            AuditRecord.workspace_id == workspace,
            AuditRecord.action == "result_review.recorded",
        )
    ).all()


def test_default_review_and_read_only_start_replay(executable):  # noqa: F811
    _, sessions, data, _, _ = executable
    workspace = data.actor.workspace_id
    with sessions() as db:
        initial = _snapshot(db, workspace)
    reply = invoke(executable)
    with sessions() as db:
        review = db.get(ResultReview, reply.review_id)
        result = db.get(Result, reply.result_id)
        (audit,) = _audit_rows(db, workspace)
        tasks, _ = _snapshot(db, workspace)
        assert tasks == initial[0]
        events = db.scalars(
            select(Event)
            .where(Event.workspace_id == workspace, Event.id.not_in(initial[1]))
            .order_by(Event.sequence)
        ).all()
        assert [(row.event_type, row.subject_id) for row in events] == [
            ("runtime_session.started", reply.session_id),
            ("runtime_session.completed", reply.session_id),
            ("result.produced", reply.result_id),
            ("result.review_passed", reply.result_id),
        ]
        assert db.get(RuntimeSession, reply.session_id).disposition == "completed"
        assert review.result_id == result.id and review.task_id == result.task_id
        assert review.workspace_id == result.workspace_id == workspace
        assert review.result_content_sha256 == digest(result.content)
        assert review.reasons == [] and reply.review_outcome == review.outcome == "passed"
        assert (
            len(
                {
                    review.review_invocation_id,
                    result.recording_invocation_id,
                    reply.dispatch_invocation_id,
                }
            )
            == 3
        )
        assert (audit.service_principal, audit.service_origin, audit.authority_basis) == (
            REVIEW_PRINCIPAL,
            REVIEW_ORIGIN,
            REVIEW_BASIS,
        )
        assert audit.subject_result_review_id == review.id
        assert audit.actor_id is audit.membership_id is None
        assert audit.content == {
            "review_id": [None, str(review.id)],
            "result_id": [None, str(result.id)],
            "outcome": [None, "passed"],
            "result_content_sha256": [None, result.content_sha256],
        }
    replay = invoke(executable)
    assert replay.result_id == reply.result_id
    assert replay.review_state == "not_attempted" and replay.review_id is None


@pytest.mark.parametrize(
    ("fields", "expected"),
    [
        ({"observed_symptoms"}, ["symptoms_missing"]),
        ({"assumptions"}, ["assumptions_missing"]),
        ({"risks_and_dependencies"}, ["risks_missing"]),
        ({"assumptions", "observed_symptoms"}, ["assumptions_missing", "symptoms_missing"]),
    ],
)
def test_empty_lists_record_canonical_failed_review(executable, monkeypatch, fields, expected):  # noqa: F811
    respond = runner._ADAPTER

    def incomplete(envelope, selector):
        reply = respond(envelope, selector)
        return AdapterReply(reply.observed_identity, dict(reply.output) | dict.fromkeys(fields, []))

    monkeypatch.setattr(runner, "_ADAPTER", incomplete)
    reply = invoke(executable)
    with executable[1]() as db:
        assert reply.review_state == "recorded" and reply.review_outcome == "failed"
        assert db.get(ResultReview, reply.review_id).reasons == expected


@pytest.mark.parametrize("requested", [None, True, False])
@pytest.mark.parametrize("output", [True, False])
def test_approval_flag_matrix(executable, monkeypatch, requested, output):  # noqa: F811
    witness, reply = _capture(executable, monkeypatch)
    sessions = executable[1]
    with sessions.begin() as db:
        package = db.get(ContextPackage, reply.package_id)
        source = package.content["source"]
        request = dict(source["request"])
        if requested is None:
            request.pop("approval_required", None)
        else:
            request["approval_required"] = requested
        package.content = package.content | {"source": source | {"request": request}}
        result = db.get(Result, reply.result_id)
        result.content = result.content | {"approval_required": output}
        result.content_sha256 = digest(result.content)
    reviewed = writer._review_result(sessions, witness)
    with sessions() as db:
        row = db.get(ResultReview, reviewed.id)
        expected = ["approval_flag_mismatch"] if requested is True and not output else []
        assert row.reasons == expected
        assert row.outcome == ("failed" if expected else "passed")


@pytest.mark.parametrize(
    "case",
    [
        "digest",
        "missing_ref",
        "wrong_ref",
        "package_format",
        "source",
        "bad_flag",
        "null_flag",
        "bad_constraint",
        "request",
        "statement",
        "selector",
        "selector_type",
        "workspace",
    ],
)
def test_refuse_tampered_persisted_evidence(executable, monkeypatch, case):  # noqa: F811
    witness, reply = _capture(executable, monkeypatch)
    sessions = executable[1]
    with sessions.begin() as db:
        result = db.get(Result, reply.result_id)
        package = db.get(ContextPackage, reply.package_id)
        source = package.content["source"]
        request = source["request"]
        if case == "digest":
            result.content_sha256 = "0" * 64
        elif case in {"missing_ref", "wrong_ref"}:
            content = dict(result.content)
            content.pop("package_id")
            if case == "wrong_ref":
                content["package_id"] = str(uuid4())
            result.content, result.content_sha256 = content, digest(content)
        elif case == "package_format":
            package.format_version = "other"
        elif case == "source":
            package.content = package.content | {"source": source | {"id": str(uuid4())}}
        elif case in {"bad_flag", "null_flag", "bad_constraint", "statement", "request"}:
            bad = {
                "bad_flag": request | {"approval_required": "true"},
                "null_flag": request | {"approval_required": None},
                "bad_constraint": request | {"known_constraints": []},
                "statement": {},
                "request": [],
            }[case]
            package.content = package.content | {"source": source | {"request": bad}}
        elif case in {"selector", "selector_type"}:
            from app.models import RuntimeStartTransition

            transition = db.scalar(
                select(RuntimeStartTransition).where(
                    RuntimeStartTransition.session_id == reply.session_id
                )
            )
            transition.e1_pin = {} if case == "selector" else []
        else:
            original = writer.store.source

            def foreign(db, workspace, ident, *, lock):
                return original(db, uuid4(), ident, lock=lock)

            monkeypatch.setattr(writer.store, "source", foreign)
    assert writer._review_result(sessions, witness).state == "refused"
    with sessions() as db:
        assert not _audit_rows(db, witness.workspace_id)
        assert (
            db.scalar(select(ResultReview.id).where(ResultReview.result_id == witness.result_id))
            is None
        )


@pytest.mark.parametrize("profile", ["ci_compose", "destination"])
def test_profile_checks_precede_any_sql_in_writer_and_resolver(executable, monkeypatch, profile):  # noqa: F811
    from app.core.preproduction_guard import LOCAL_TEST_POLICY, POLICY_KEY, ExecutionPolicy

    witness, _ = _capture(executable, monkeypatch)
    if profile == "ci_compose":
        sessions = sessionmaker(
            bind=executable[0],
            info={
                POLICY_KEY: ExecutionPolicy("ci_compose"),
            },
        )
    else:
        from sqlalchemy import create_engine

        engine = create_engine(executable[0].url.set(database="wrong_test_destination"))
        sessions = sessionmaker(bind=engine, info={POLICY_KEY: LOCAL_TEST_POLICY})

    def sql(*args, **kwargs):
        pytest.fail("unexpected SQL before P5")

    monkeypatch.setattr(Session, "execute", sql)
    monkeypatch.setattr(writer.store, "source", sql)
    assert writer._review_result(sessions, witness).state == "refused"
    binding = ReviewBinding(
        witness.result_id, witness.workspace_id, witness.recording_invocation_id, uuid4()
    )
    assert writer._resolve(sessions, binding).state == "unknown"


@pytest.mark.parametrize(
    "mutation",
    [
        "principal",
        "origin",
        "authority_basis",
        "workspace_id",
        "invocation_id",
        "result_id",
        "recording_invocation_id",
        "selector",
        "human",
    ],
)
def test_exact_grant_negatives(mutation):
    binding = ReviewBinding(*(uuid4() for _ in range(4)))
    actor = ServiceActorContext(
        REVIEW_PRINCIPAL,
        REVIEW_ORIGIN,
        REVIEW_BASIS,
        binding.workspace_id,
        binding.review_invocation_id,
    )
    args = {
        "result_id": binding.result_id,
        "workspace_id": binding.workspace_id,
        "recording_invocation_id": binding.recording_invocation_id,
        "synthetic_target": True,
    }
    if mutation == "human":
        actor = ActorContext(uuid4(), actor.workspace_id, uuid4(), "synthetic")
    elif mutation in {"principal", "origin", "authority_basis"}:
        actor = replace(actor, **{mutation: "platform_runtime_alpha"})
    elif mutation in {"workspace_id", "invocation_id"}:
        actor = replace(actor, **{mutation: uuid4()})
    elif mutation == "selector":
        args["synthetic_target"] = False
    else:
        args[mutation] = uuid4()
    with pytest.raises(AccessDeniedError):
        AuthorizationService().assert_result_review(actor, binding, **args)


def test_forged_and_reused_witness(executable, monkeypatch):  # noqa: F811
    witness, _ = _capture(executable, monkeypatch)
    forged = _FreshResult(witness.result_id, witness.workspace_id, witness.recording_invocation_id)
    sessions = executable[1]
    assert writer._review_result(sessions, forged).state == "refused"
    assert writer._review_result(sessions, witness).state == "recorded"
    assert writer._review_result(sessions, witness).state == "refused"


@pytest.mark.parametrize(
    "case",
    [
        "match",
        "conflict",
        "named_unique",
        "other_integrity",
        "miss",
        "resolver_error",
        "lost_ack",
        "rollback",
    ],
)
def test_internal_state_paths(executable, monkeypatch, case):  # noqa: F811
    witness, reply = _capture(executable, monkeypatch)
    sessions = executable[1]
    evidence = writer._evidence
    find = writer.store.find
    original_commit = Session.commit

    if case in {"match", "conflict", "named_unique"}:
        binding = ReviewBinding(
            witness.result_id, witness.workspace_id, witness.recording_invocation_id, uuid4()
        )

        def insert_other():
            with sessions.begin() as db:
                writer._insert(db, binding, evidence(db, binding, lock=False))
                if case == "conflict":
                    db.execute(
                        update(ResultReview)
                        .where(ResultReview.result_id == witness.result_id)
                        .values(outcome="failed", reasons=["risks_missing"])
                    )

        if case == "named_unique":
            first = True

            def concurrent_inserter(*args):
                nonlocal first
                found = find(*args)
                if first:
                    first = False
                    assert found is None
                    insert_other()
                return found

            monkeypatch.setattr(writer.store, "find", concurrent_inserter)
        else:
            insert_other()
    elif case in {"miss", "resolver_error", "lost_ack"}:
        calls = 0

        def commit(db):
            nonlocal calls
            calls += 1
            if calls == 1:
                if case == "lost_ack":
                    original_commit(db)
                raise OSError("fixture: commit outcome unavailable")
            return original_commit(db)

        monkeypatch.setattr(Session, "commit", commit)
        if case == "resolver_error":

            def bad_evidence(db, binding, *, lock):
                if not lock:
                    raise OSError("fixture: unavailable read")
                return evidence(db, binding, lock=lock)

            monkeypatch.setattr(writer, "_evidence", bad_evidence)
    elif case == "rollback":
        record = AuditService.record

        def fail_after_audit(db, **kwargs):
            record(db, **kwargs)
            raise ValueError("fixture: after Review audit flush, before commit")

        monkeypatch.setattr(AuditService, "record", fail_after_audit)
    else:

        def fail(db, row):
            error = SimpleNamespace(diag=SimpleNamespace(constraint_name="other"))
            raise IntegrityError(None, None, error)

        monkeypatch.setattr(writer.store, "add", fail)

    reviewed = writer._review_result(sessions, witness)
    expected = {
        "match": "recorded",
        "named_unique": "recorded",
        "lost_ack": "recorded",
        "conflict": "refused",
        "other_integrity": "absent",
        "rollback": "absent",
        "miss": "unknown",
        "resolver_error": "unknown",
    }[case]
    assert reviewed.state == expected
    assert (reviewed.id is not None) == (expected == "recorded")
    with sessions() as db:
        assert db.get(Result, reply.result_id) is not None
        assert db.get(RuntimeSession, reply.session_id).disposition == "completed"
        assert len(_audit_rows(db, witness.workspace_id)) == int(
            case in {"match", "conflict", "named_unique", "lost_ack"}
        )


@pytest.mark.parametrize(
    "reasons",
    [
        ("risks_missing", "risks_missing"),
        ("risks_missing", "assumptions_missing"),
    ],
)
def test_writer_rejects_noncanonical_reasons(executable, monkeypatch, reasons):  # noqa: F811
    witness, _ = _capture(executable, monkeypatch)
    binding = ReviewBinding(
        witness.result_id, witness.workspace_id, witness.recording_invocation_id, uuid4()
    )
    with executable[1].begin() as db:
        evidence = writer._evidence(db, binding, lock=False)
        with pytest.raises(ValueError, match="Noncanonical"):
            writer._insert(db, binding, replace(evidence, reasons=reasons))


@pytest.mark.parametrize("mask", range(7))
def test_database_rejects_partial_or_missing_nu_triple(executable, mask):  # noqa: F811
    result = invoke(executable)
    workspace = executable[2].actor.workspace_id
    fields = [REVIEW_PRINCIPAL, REVIEW_ORIGIN, REVIEW_BASIS]
    with pytest.raises(IntegrityError), executable[1].begin() as db:
        db.add(
            AuditRecord(
                workspace_id=workspace,
                action="result_review.recorded",
                content={},
                subject_result_review_id=result.review_id,
                service_principal=fields[0] if mask & 1 else None,
                service_origin=fields[1] if mask & 2 else None,
                authority_basis=fields[2] if mask & 4 else None,
            )
        )
        db.flush()


@pytest.mark.parametrize(
    "case", ["legacy", "alpha_action", "alpha_actor", "human", "no_subject", "dual_subject"]
)
def test_database_rejects_wrong_audit_pair(executable, case):  # noqa: F811
    reply = invoke(executable)
    data = executable[2]
    attrs = {
        "workspace_id": data.actor.workspace_id,
        "action": "result_review.recorded",
        "content": {},
        "subject_result_review_id": reply.review_id,
        "service_principal": REVIEW_PRINCIPAL,
        "service_origin": REVIEW_ORIGIN,
        "authority_basis": REVIEW_BASIS,
    }
    changes = {
        "legacy": dict(
            action="task.updated", service_principal=None, service_origin=None, authority_basis=None
        ),
        "alpha_action": {"action": "result.recorded"},
        "alpha_actor": dict(
            service_principal="platform_runtime_alpha",
            service_origin="trusted_runtime_runner",
            authority_basis="adw05_b3_7",
        ),
        "human": {"actor_id": data.actor.actor_id},
        "no_subject": {"subject_result_review_id": None},
        "dual_subject": {"subject_result_id": reply.result_id},
    }
    with pytest.raises(IntegrityError), executable[1].begin() as db:
        db.add(AuditRecord(**(attrs | changes[case])))
        db.flush()


@pytest.mark.parametrize("case", ["id", "invocation", "content", "task", "workspace"])
def test_audit_rechecks_exact_review_facts(executable, case):  # noqa: F811
    reply = invoke(executable)
    with executable[1].begin() as db:
        row = db.get(ResultReview, reply.review_id)
        result = db.get(Result, reply.result_id)
        actor = ServiceActorContext(
            REVIEW_PRINCIPAL,
            REVIEW_ORIGIN,
            REVIEW_BASIS,
            row.workspace_id,
            row.review_invocation_id,
        )
        content = {
            "review_id": [None, str(row.id)],
            "result_id": [None, str(row.result_id)],
            "outcome": [None, row.outcome],
            "result_content_sha256": [None, row.result_content_sha256],
        }
        workspace = row.workspace_id
        binding = ReviewBinding(
            row.result_id, workspace, result.recording_invocation_id, row.review_invocation_id
        )
        if case == "id":
            content["review_id"] = [None, str(uuid4())]
        elif case == "invocation":
            actor = replace(actor, invocation_id=uuid4())
        elif case == "content":
            content["outcome"] = [None, "failed"]
        elif case == "workspace":
            workspace = uuid4()
        else:
            db.execute(
                update(ResultReview)
                .where(ResultReview.id == row.id)
                .values(task_id=executable[2].second_task_id)
            )
        with pytest.raises(ValueError):
            AuditService.record(
                db,
                subject=row,
                action="result_review.recorded",
                content=content,
                expected_workspace_id=workspace,
                service_context=actor,
                review_binding=binding,
            )
        db.rollback()


def test_empty_round_trip_preserves_legacy_audit(identity_db, owner_graph):
    _, workspace, _ = owner_graph
    connection = identity_db.connection()
    migrate_slice3a(connection)
    connection.execute(
        text(
            "INSERT INTO audit_records (id,workspace_id,action,content,subject_workspace_id) "
            "VALUES (:id,:ws,'fixture.prior','{}',:ws)"
        ),
        {"id": uuid4(), "ws": workspace.id},
    )
    query = text("SELECT * FROM audit_records WHERE action='fixture.prior'")
    before = dict(connection.execute(query).mappings().one())
    migrate_slice3a(connection, upgrade=True)
    assert dict(connection.execute(query).mappings().one()) == before | {
        "subject_result_review_id": None
    }
    schema = inspect(connection)
    assert all(not column["nullable"] for column in schema.get_columns("result_reviews"))
    assert {fk["referred_table"] for fk in schema.get_foreign_keys("result_reviews")} == {
        "results",
        "tasks",
        "workspaces",
    }
    migrate_slice3a(connection)
    assert dict(connection.execute(query).mappings().one()) == before
    migrate_slice3a(connection, upgrade=True)
    migrate_slice3b(connection, upgrade=True)


@pytest.mark.parametrize("occupied", ["review", "subject", "action"])
def test_guarded_downgrade_refuses_each_evidence_path(executable, occupied):  # noqa: F811
    reply = invoke(executable)
    with executable[1].begin() as db:
        connection = db.connection()
        db.execute(update(RuntimeStartTransition).where(
            RuntimeStartTransition.session_id == reply.session_id
        ).values(task_id=None, task_attempt_seq=None))
        migrate_slice3b(connection)
        if occupied == "review":
            db.execute(
                delete(AuditRecord).where(AuditRecord.subject_result_review_id == reply.review_id)
            )
        else:
            db.execute(delete(ResultReview).where(ResultReview.id == reply.review_id))
            if occupied == "subject":
                connection.execute(
                    text(
                        "ALTER TABLE audit_records DROP CONSTRAINT "
                        "ck_audit_records_service_attribution"
                    )
                )
                connection.execute(
                    text(
                        "UPDATE audit_records SET action='fixture.subject' "
                        "WHERE subject_result_review_id=:id"
                    ),
                    {"id": reply.review_id},
                )
            else:
                connection.execute(
                    text(
                        "ALTER TABLE audit_records DROP CONSTRAINT "
                        "ck_audit_records_service_attribution"
                    )
                )
                connection.execute(
                    text(
                        "UPDATE audit_records SET subject_result_review_id=NULL, "
                        "subject_result_id=:result "
                        "WHERE subject_result_review_id=:review"
                    ),
                    {"result": reply.result_id, "review": reply.review_id},
                )
        with (
            pytest.raises(DBAPIError, match="would discard slice 3a evidence"),
            connection.begin_nested(),
        ):
            migrate_slice3a(connection)
        assert inspect(connection).has_table("result_reviews")
        db.rollback()
