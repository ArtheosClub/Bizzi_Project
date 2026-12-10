"""Durable intake identity and recovery in a bounded synthetic database."""

# ruff: noqa: F811
import asyncio
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import pytest
from alembic.migration import MigrationContext
from fastapi import Request, Response
from sqlalchemy import event, inspect, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api import business_request_intake
from app.core.actor_context import ActorContext
from app.core.errors import AccessDeniedError
from app.models import BusinessRequestIdempotency, Task, User, WorkspaceMembership
from app.schemas.business_request_intake import BusinessRequestInput
from app.services import business_request_intake_service as service
from app.services.runtime_contracts import digest
from tests.slice1_migration import migrate_v2_intake
from tests.test_business_request_intake_persistence import (
    FULL,
    MINIMAL,
    counts,
    intake_client,  # noqa: F401
    isolated_intake,  # noqa: F401
    post,
)

KEY = "synthetic-request"


def invoke(fixture, policy, content=MINIMAL, key=KEY, *, actor=None):
    engine, _, trusted = fixture
    return service.create_and_record(
        engine, policy, actor or trusted, content=BusinessRequestInput.from_body(content.encode()),
        request_key=key,
    )


def pair_count(fixture, expected):
    with fixture[1]() as db:
        assert counts(db) == [expected, expected, 2 * expected, expected]
        rows = db.scalars(select(BusinessRequestIdempotency)).all()
        assert len(rows) == expected
        return [row.task_id for row in rows]


def test_http_replays_canonical_body_but_detects_material_change(intake_client, isolated_intake):
    created = post(intake_client, FULL)
    reordered = (
        '{"approval_required":false,"known_constraints":"Fixture only","desired_outcome":'
        '"Synthetic plan","urgency":"normal","business_area":"Synthetic operations",'
        '"problem_statement":" Synthetic workload "}'
    )
    reply = post(intake_client, reordered)
    assert (created.status_code, reply.status_code) == (201, 200)
    assert reply.json() == created.json()
    conflict = post(intake_client, MINIMAL)
    assert conflict.status_code == 409 and conflict.json()["error"]["code"] == "intake_conflict"
    assert "synthetic-key" not in conflict.text
    assert [str(task) for task in pair_count(isolated_intake, 1)] == [created.json()["task_id"]]


@pytest.mark.parametrize("same", [False, True])
def test_concurrent_requests_have_one_winner(isolated_intake, execution_policy, same):
    barrier = Barrier(2, timeout=5)

    def send(body):
        barrier.wait()
        return invoke(isolated_intake, execution_policy, body)

    with ThreadPoolExecutor(max_workers=2) as pool:
        a = pool.submit(send, MINIMAL)
        b = pool.submit(send, MINIMAL if same else FULL)
        replies = (a.result(timeout=10), b.result(timeout=10))
    assert {reply.state for reply in replies} == {
        service.IntakeState.CREATED,
        service.IntakeState.REPLAY if same else service.IntakeState.CONFLICT,
    }
    pair = pair_count(isolated_intake, 1)
    assert {reply.task_id for reply in replies if reply.task_id is not None} == set(pair)


@pytest.mark.parametrize("committed, revoke", [(True, False), (False, False), (True, True)])
def test_resolver_after_ack_loss(isolated_intake, execution_policy, monkeypatch, committed, revoke):
    original_commit = Session.commit
    attempts = []

    def interrupted(db):
        attempts.append(True)
        if committed:
            original_commit(db)
        if revoke:
            with isolated_intake[0].begin() as conn:
                conn.execute(update(User).values(deactivated_at=text("now()")))
        raise OSError("synthetic acknowledgement lost")

    monkeypatch.setattr(Session, "commit", interrupted)
    if revoke:
        with pytest.raises(AccessDeniedError):
            invoke(isolated_intake, execution_policy)
    else:
        reply = invoke(isolated_intake, execution_policy)
        expected = service.IntakeState.REPLAY if committed else service.IntakeState.UNKNOWN
        assert reply.state == expected
        if committed:
            assert pair_count(isolated_intake, 1) == [reply.task_id]
    assert attempts == [True]
    pair_count(isolated_intake, int(committed))


def test_changed_membership_cannot_replay_or_write(isolated_intake, execution_policy):
    _, sessions, actor = isolated_intake
    assert invoke(isolated_intake, execution_policy).state == service.IntakeState.CREATED
    new_id = uuid4()
    with sessions.begin() as db:
        db.execute(
            update(WorkspaceMembership).where(WorkspaceMembership.id == actor.membership_id)
            .values(id=new_id)
        )
    for context in (
        actor,
        ActorContext(actor.actor_id, actor.workspace_id, new_id, actor.request_id),
        ActorContext(actor.actor_id, uuid4(), new_id, actor.request_id),
    ):
        with pytest.raises(AccessDeniedError):
            invoke(isolated_intake, execution_policy, actor=context)
    pair_count(isolated_intake, 1)


def test_inconsistent_linkage_is_not_absence(isolated_intake, execution_policy):
    assert invoke(isolated_intake, execution_policy).state == service.IntakeState.CREATED
    with isolated_intake[1].begin() as db:
        db.execute(update(Task).values(source_object_id=None))
    assert invoke(isolated_intake, execution_policy).state == service.IntakeState.UNKNOWN
    pair_count(isolated_intake, 1)


def test_timeout_and_uncommitted_evidence_are_unknown(isolated_intake, execution_policy):
    engine, sessions, actor = isolated_intake
    lock = digest(
        ["business-request-intake/key/v1", str(actor.workspace_id), str(actor.actor_id), KEY]
    )
    key = int.from_bytes(bytes.fromhex(lock)[:8], "big", signed=True)
    parsed = BusinessRequestInput.from_body(MINIMAL.encode())
    material = digest([
        "business-request-intake/body/v1", parsed.model_dump(mode="json", exclude_unset=True)
    ])
    with sessions() as held:
        held.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": key})
        task = service.BusinessRequestIntakeService.create(
            held, actor_context=actor, content=parsed
        )
        service._insert(
            held, actor, request_key=KEY, material_sha256=material,
            task_id=task, enterprise_object_id=held.get(Task, task).source_object_id,
        )
        assert service._resolve(engine, execution_policy, actor, KEY, material).state == (
            service.IntakeState.UNKNOWN
        )
        assert invoke(isolated_intake, execution_policy).state == service.IntakeState.UNKNOWN
        held.rollback()
    pair_count(isolated_intake, 0)


def test_key_insertion_failure_rolls_back_pair(isolated_intake, execution_policy):
    def break_digest(mapper, connection, target):
        target.material_sha256 = "synthetic invalid digest"

    event.listen(BusinessRequestIdempotency, "before_insert", break_digest)
    try:
        assert invoke(isolated_intake, execution_policy).state == service.IntakeState.ABSENT
    finally:
        event.remove(BusinessRequestIdempotency, "before_insert", break_digest)
    pair_count(isolated_intake, 0)


def test_migration_round_trip_and_legacy_pair_preservation(isolated_intake):
    engine, sessions, actor = isolated_intake
    with engine.begin() as conn:
        migrate_v2_intake(conn)
        assert not inspect(conn).has_table("business_request_idempotency")
    with sessions.begin() as db:
        task_id = service.BusinessRequestIntakeService.create(
            db, actor_context=actor, content=BusinessRequestInput.from_body(MINIMAL.encode())
        )
    with engine.begin() as conn:
        before = {
            table: conn.execute(text("SELECT * FROM " + table)).all()
            for table in ("enterprise_objects", "tasks", "audit_records", "events")
        }
        migrate_v2_intake(conn, upgrade=True)
        for table, rows in before.items():
            assert conn.execute(text("SELECT * FROM " + table)).all() == rows
        assert conn.scalar(text("SELECT count(*) FROM business_request_idempotency")) == 0
        assert conn.scalar(select(Task.id)) == task_id


def test_database_constraints_and_populated_downgrade(isolated_intake, execution_policy):
    engine, _, _ = isolated_intake
    created = invoke(isolated_intake, execution_policy)
    assert created.state == service.IntakeState.CREATED
    other = invoke(isolated_intake, execution_policy, key=KEY.upper())
    assert other.state == service.IntakeState.CREATED
    with engine.begin() as conn:
        for column, value, constraint in (
            ("request_key", "'invalid key'", "ck_business_request_idempotency_request_key"),
            ("material_sha256", "'A'", "ck_business_request_idempotency_material_sha256"),
            ("task_id", "gen_random_uuid()", "fk_business_request_idempotency_task_id_tasks"),
            ("request_key", ":same_key", "uq_business_request_idempotency_scope_key"),
        ):
            with pytest.raises(IntegrityError, match=constraint), conn.begin_nested():
                conn.execute(text(
                    f"UPDATE business_request_idempotency SET {column} = {value} "
                    "WHERE request_key = :upper"
                ), {"same_key": KEY, "upper": KEY.upper()})
        with pytest.raises(IntegrityError), conn.begin_nested():
            conn.execute(text("DELETE FROM tasks WHERE id = :id"), {"id": created.task_id})
        with pytest.raises(RuntimeError, match="downgrade would discard request-key facts"), (
            conn.begin_nested()
        ):
            migrate_v2_intake(conn)
        assert MigrationContext.configure(conn).get_current_heads() == ("wp23_02",)
    pair_count(isolated_intake, 2)


@pytest.mark.parametrize("authorized, withdraw", [(False, False), (True, False), (True, True)])
def test_persisted_authority_before_receive_and_write(
    isolated_intake, execution_policy, verifier, authorized, withdraw, monkeypatch,
):
    engine, _, _ = isolated_intake
    if not authorized:
        verifier.claims["sub"] = "synthetic-unbound"
    received = []

    async def receive():
        received.append(True)
        assert engine.pool.checkedout() == 0
        if withdraw:
            with engine.begin() as conn:
                conn.execute(update(User).values(deactivated_at=text("now()")))
        return {"type": "http.request", "body": MINIMAL.encode(), "more_body": False}

    monkeypatch.setattr(business_request_intake, "get_request_id", lambda: "synthetic-body-receive")

    async def call():
        request = Request(
            {"type": "http", "headers": [
                (b"authorization", b"Bearer synthetic-test-token"),
                (b"idempotency-key", b"synthetic-key"),
            ]},
            receive=receive,
        )
        return await business_request_intake.create_business_request(
            request, (engine, execution_policy), verifier, Response()
        )

    if authorized and not withdraw:
        reply = asyncio.run(call())
        assert pair_count(isolated_intake, 1) == [reply.task_id]
    else:
        with pytest.raises(AccessDeniedError):
            asyncio.run(call())
        pair_count(isolated_intake, 0)
    assert received == ([True] if authorized else [])
