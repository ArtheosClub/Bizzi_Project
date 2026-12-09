"""WP23 synthetic in-process verification; endpoint commits savepoint only."""

from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

import pytest
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.runtime.migration import MigrationStep
from alembic.script import ScriptDirectory
from fastapi.testclient import TestClient
from sqlalchemy import event, func, inspect, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

from app.api.business_request_intake import get_token_verifier
from app.core.actor_context import ActorContext
from app.core.preproduction_guard import POLICY_KEY
from app.core.request_context import RequestIDMiddleware
from app.db.session import get_db
from app.main import create_application
from app.models import AuditRecord, EnterpriseObject, Event, Task, Workspace
from app.schemas.business_request_intake import MAX_BODY_BYTES, BusinessRequestInput
from app.services.enterprise_object_service import EnterpriseObjectService, FreshBusinessRequest
from app.services.task_service import TaskService

MINIMAL = '{"problem_statement":" Synthetic workload "}'
FULL = (
    '{"problem_statement":" Synthetic workload ","business_area":"Synthetic operations",'
    '"urgency":"normal","desired_outcome":"Synthetic plan","known_constraints":"Fixture only",'
    '"approval_required":false}'
)
CONTENT_FIELDS = (
    "request_problem_statement", "request_business_area", "request_urgency",
    "request_desired_outcome", "request_known_constraints", "request_approval_required",
)


@pytest.fixture
def intake_client(identity_db, owner_graph, verifier, execution_policy):
    connection = identity_db.connection()
    fastapi_app = create_application(execution_policy)
    app = RequestIDMiddleware(fastapi_app)

    @contextmanager
    def client_session():
        with Session(
            bind=connection,
            join_transaction_mode="create_savepoint",
            info={POLICY_KEY: execution_policy},
        ) as db:
            yield db

    def session_provider():
        with client_session() as db:
            yield db

    previous = dict(fastapi_app.dependency_overrides)
    fastapi_app.dependency_overrides[get_db] = session_provider
    fastapi_app.dependency_overrides[get_token_verifier] = lambda: verifier
    try:
        with TestClient(app, raise_server_exceptions=False) as client:
            yield client
    finally:
        fastapi_app.dependency_overrides.clear()
        fastapi_app.dependency_overrides.update(previous)


def counts(db):
    return [
        db.scalar(select(func.count()).select_from(model))
        for model in (EnterpriseObject, Task, AuditRecord, Event)
    ]


def post(client, body=MINIMAL, token="synthetic-test-token", *, headers=None):
    headers = dict(headers or {})
    if token:
        headers["Authorization"] = "Bearer " + token
    response = client.post("/business-requests", content=body, headers=headers)
    assert response.headers["X-Request-Id"]
    return response


@pytest.mark.parametrize("body", [MINIMAL, FULL])
def test_pair_created_and_attributed_after_savepoint_commit(
    intake_client, identity_db, owner_graph, body
):
    user, workspace, member = owner_graph
    response = post(intake_client, body)
    assert response.status_code == 201
    assert set(response.json()) == {"task_id"}
    assert counts(identity_db) == [1, 1, 2, 1]
    task = identity_db.scalar(select(Task))
    obj = identity_db.scalar(select(EnterpriseObject))
    assert str(task.id) == response.json()["task_id"]
    assert task.phase == obj.phase == "active"
    assert task.source_object_id == obj.id
    assert obj.type == "business_request" and obj.owner_id == user.id
    assert task.workspace_id == obj.workspace_id == workspace.id
    recorded = identity_db.scalars(select(Event)).one()
    assert recorded.event_type == "task.created" and recorded.subject_kind == "Task"
    assert recorded.subject_id == recorded.task_id == task.id
    assert recorded.workspace_id == workspace.id
    audits = list(identity_db.scalars(select(AuditRecord)))
    assert {a.action for a in audits} == {"task.created", "enterprise_object.created"}
    assert all(
        (a.actor_id, a.membership_id, a.workspace_id) == (user.id, member.id, workspace.id)
        for a in audits
    )
    task_audit = next(a for a in audits if a.subject_task_id == task.id)
    eo_audit = next(a for a in audits if a.subject_enterprise_object_id == obj.id)
    assert task_audit.content["source_object_id"] == [None, str(obj.id)]
    parsed = BusinessRequestInput.from_body(body.encode())
    for name in CONTENT_FIELDS:
        field = name.removeprefix("request_")
        assert getattr(obj, name) == getattr(parsed, field)
        if field in parsed.model_fields_set:
            assert eo_audit.content[name] == [None, {"recorded": True}]
        else:
            assert name not in eo_audit.content
    assert "Synthetic workload" not in repr([a.content for a in audits])
    assert not any(key.startswith("request_") for key in recorded.__table__.columns.keys())


@pytest.mark.parametrize(
    "case,status",
    [
        ("no_token", 401),
        ("invalid_token", 401),
        ("expired", 401),
        ("wrong_issuer", 401),
        ("wrong_audience", 401),
        ("unbound", 404),
        ("deactivated", 404),
        ("extra", 422),
        ("duplicate", 422),
        ("null", 422),
        ("malformed", 422),
        ("array", 422),
        ("empty", 422),
    ],
)
def test_denials_precede_validation_and_write_nothing(
    intake_client, identity_db, owner_graph, verifier, case, status
):
    token = "synthetic-test-token"
    body = "{"
    if case == "no_token":
        token = None
    if case == "invalid_token":
        token = "invalid"
    if case == "expired":
        verifier.claims["exp"] = 0
    if case == "wrong_issuer":
        verifier.claims["iss"] = "wrong-synthetic-issuer"
    if case == "wrong_audience":
        verifier.claims["aud"] = "wrong-synthetic-audience"
    if case == "unbound":
        verifier.claims["sub"] = "unbound-synthetic"
    if case == "deactivated":
        from datetime import UTC, datetime

        owner_graph[0].deactivated_at = datetime.now(UTC)
        identity_db.flush()
    if case == "extra":
        body = '{"problem_statement":"Synthetic","synthetic-private-key":"synthetic-private"}'
    if case == "duplicate":
        body = '{"problem_statement":"First","problem_statement":"Second"}'
    if case == "null":
        body = '{"problem_statement":"Synthetic","approval_required":null}'
    if case == "array":
        body = "[]"
    if case == "empty":
        body = ""
    response = post(intake_client, body, token)
    assert response.status_code == status
    assert "synthetic-private" not in response.text
    assert (
        response.json()["error"]["code"]
        == {401: "unauthenticated", 404: "not_found", 422: "validation_error"}[status]
    )
    assert counts(identity_db) == [0, 0, 0, 0]


@pytest.mark.parametrize(
    "point",
    [
        "eo",
        "task",
        "link",
        "eo_audit",
        "task_audit",
        "event_refused",
        "event_insert",
        "after_event",
        "commit",
    ],
)
def test_failure_rolls_back_pair_and_sanitizes_500(
    intake_client, identity_db, monkeypatch, caplog, point
):
    def fail(mapper, connection, target):
        if (
            point in {"eo", "task"}
            or (point == "eo_audit" and target.action == "enterprise_object.created")
            or (point == "task_audit" and target.action == "task.created")
        ):
            raise ValueError("synthetic-private SQL database-identifier credential-marker")

    def fail_event_insert(mapper, connection, target):
        observed.append(point)
        target.event_type = "synthetic-invalid-event-type"

    observed = []
    model = EnterpriseObject if point == "eo" else Task if point == "task" else AuditRecord
    if point == "link":
        def fail_link(self, session, context):
            if counts(session) == [1, 0, 1, 0]:
                observed.append(point)
            raise ValueError("Synthetic workload")

        monkeypatch.setattr(FreshBusinessRequest, "claim", fail_link)
    elif point == "event_refused":
        from app.services.event_service import EventService

        original_record = EventService.record

        def refuse(session, **kwargs):
            kwargs["subject"] = Task(workspace_id=kwargs["workspace_id"])
            try:
                return original_record(session, **kwargs)
            except ValueError as error:
                if "persistent in the caller's current transaction" in str(error):
                    observed.append(point)
                raise

        monkeypatch.setattr(EventService, "record", staticmethod(refuse))
    elif point == "event_insert":
        event.listen(Event, "before_insert", fail_event_insert)
    elif point == "after_event":
        from app.services.business_request_intake_service import BusinessRequestIntakeService

        original = BusinessRequestIntakeService.create

        def after(db, **kwargs):
            original(db, **kwargs)
            if counts(db) == [1, 1, 2, 1]:
                observed.append(point)
            raise ValueError("synthetic-private")

        monkeypatch.setattr(BusinessRequestIntakeService, "create", after)
    elif point == "commit":

        def before_commit(db):
            if counts(db) == [1, 1, 2, 1]:
                observed.append(point)
            raise ValueError("synthetic-private")

        event.listen(Session, "before_commit", before_commit)
    else:
        event.listen(model, "before_insert", fail)
    try:
        response = post(intake_client)
    finally:
        if point == "commit":
            event.remove(Session, "before_commit", before_commit)
        elif point == "event_insert":
            event.remove(Event, "before_insert", fail_event_insert)
        elif point not in {"after_event", "event_refused", "link"}:
            event.remove(model, "before_insert", fail)
    if point in {"after_event", "commit", "event_insert", "event_refused", "link"}:
        assert observed == [point]
    assert response.status_code == 500
    assert response.json() == {
        "error": {"code": "internal_error", "message": "Unexpected server error."}
    }
    assert counts(identity_db) == [0, 0, 0, 0]

    assert "Synthetic workload" not in caplog.text
    assert "synthetic-private" not in caplog.text
    messages = [r for r in caplog.records if r.message == "Business request intake failed"]
    assert len(messages) == 1 and not messages[0].exc_info
    assert messages[0].request_id == response.headers["X-Request-Id"]


def test_body_limit_uses_streamed_bytes_not_content_length(intake_client, identity_db):
    raw = MINIMAL.encode().ljust(MAX_BODY_BYTES, b" ")
    assert post(intake_client, raw, headers={"Content-Length": "1"}).status_code == 201
    oversized = post(intake_client, raw + b" ", headers={"Content-Length": "1"})
    assert oversized.status_code == 422
    assert post(intake_client, raw + b" ", token=None).status_code == 401
    assert counts(identity_db) == [1, 1, 2, 1]


@pytest.mark.parametrize("body", [MINIMAL, FULL])
def test_archive_unarchive_preserve_content(intake_client, identity_db, owner_graph, body):
    assert post(intake_client, body).status_code == 201
    user, workspace, member = owner_graph
    context = ActorContext(user.id, workspace.id, member.id, "synthetic-lifecycle")
    obj = identity_db.scalar(select(EnterpriseObject))
    object_id = obj.id
    snapshot = tuple(getattr(obj, name) for name in CONTENT_FIELDS)
    connection = identity_db.connection()
    info = identity_db.info.copy()
    for transition, phase in (
        (EnterpriseObjectService.archive, "archived"),
        (EnterpriseObjectService.unarchive, "active"),
    ):
        with Session(connection, join_transaction_mode="create_savepoint", info=info) as db:
            with db.begin():
                transition(
                    db, workspace_id=workspace.id, object_id=object_id, actor_context=context
                )
        with Session(connection, info=info) as reader:
            persisted = reader.get(EnterpriseObject, object_id)
            assert persisted.phase == phase
            assert tuple(getattr(persisted, name) for name in CONTENT_FIELDS) == snapshot


def test_ordinary_create_keeps_content_and_source_absent(identity_db, owner_graph):
    user, workspace, member = owner_graph
    context = ActorContext(user.id, workspace.id, member.id, "synthetic-legacy")
    object_id = EnterpriseObjectService.create(
        identity_db, workspace_id=workspace.id, type="business_request",
        owner_id=user.id, actor_context=context,
    )
    task_id = TaskService.create(identity_db, workspace_id=workspace.id, actor_context=context)
    assert all(getattr(identity_db.get(EnterpriseObject, object_id), n) is None
               for n in CONTENT_FIELDS)
    assert identity_db.get(Task, task_id).source_object_id is None
    with pytest.raises(ValueError, match="separately approved R9 authority"):
        TaskService.create(
            identity_db, workspace_id=workspace.id, actor_context=context,
            source_object_id=object_id,
        )


@pytest.mark.parametrize(
    "kind", ["missing", "foreign", "wrong_kind", "unproven", "reused", "stale"]
)
def test_r9_refuses_non_fresh_or_unscoped_source(identity_db, owner_graph, kind):
    user, workspace, member = owner_graph
    context = ActorContext(user.id, workspace.id, member.id, "synthetic-source")
    content = BusinessRequestInput(problem_statement="Synthetic")
    with identity_db.begin_nested():
        source = EnterpriseObjectService.create_for_intake(
            identity_db, actor_context=context, content=content
        )
        obj = identity_db.scalar(select(EnterpriseObject))
        if kind == "missing":
            identity_db.delete(obj)
        elif kind == "foreign":
            other = Workspace(name="Other synthetic workspace", owner_id=user.id)
            identity_db.add(other)
            identity_db.flush()
            obj.workspace_id = other.id
        elif kind == "wrong_kind":
            obj.type = "other"
            obj.request_problem_statement = None
        elif kind == "unproven":
            source = FreshBusinessRequest(
                obj.id, identity_db.get_nested_transaction(), context
            )
        elif kind == "reused":
            TaskService.create_for_intake(identity_db, actor_context=context, source=source)
        if kind != "stale":
            with pytest.raises(ValueError, match="fresh request|active business request"):
                TaskService.create_for_intake(identity_db, actor_context=context, source=source)
    if kind == "stale":
        with pytest.raises(ValueError, match="fresh request"):
            TaskService.create_for_intake(identity_db, actor_context=context, source=source)
    assert counts(identity_db)[1] == (1 if kind == "reused" else 0)


def test_r9_rechecks_workspace_owner_before_claim(identity_db, owner_graph):
    user, workspace, member = owner_graph
    context = ActorContext(user.id, workspace.id, member.id, "synthetic-source")
    source = EnterpriseObjectService.create_for_intake(
        identity_db, actor_context=context,
        content=BusinessRequestInput(problem_statement="Synthetic"),
    )
    deny = ActorContext(user.id, workspace.id, uuid4(), context.request_id)
    with pytest.raises(ValueError):
        TaskService.create_for_intake(identity_db, actor_context=deny, source=source)
    assert counts(identity_db)[1] == 0


def migrate_request_content(connection, *, upgrade):
    from tests.slice1_migration import migrate_slice1

    heads = MigrationContext.configure(connection).get_current_heads()
    successors = (
        "wp25_01", "wp27_01", "wp28_01", "wp28_02", "wp29_01", "wp30_01", "wp30_02", "wp31_01",
    )
    if not upgrade and any(heads == (rev,) for rev in successors):
        migrate_slice1(connection)
    backend = Path(__file__).resolve().parents[1]
    script = ScriptDirectory.from_config(Config(str(backend / "alembic.ini")))
    revision = script.get_revision("wp23_01")
    factory = MigrationStep.upgrade_from_script if upgrade else MigrationStep.downgrade_from_script
    step = factory(script.revision_map, revision)
    context = MigrationContext.configure(connection, opts={"fn": lambda heads, ctx: [step]})
    assert context.get_current_heads() == (("wp19_02" if upgrade else "wp23_01"),)
    with Operations.context(context):
        context.run_migrations()
    assert context.get_current_heads() == (("wp23_01" if upgrade else "wp19_02"),)


def read_objects(connection):
    return [dict(row) for row in connection.execute(
        text("SELECT * FROM enterprise_objects ORDER BY id")
    ).mappings()]


def test_upgrade_preserves_legacy_rows_and_existing_constraints(identity_db, owner_graph):
    user, workspace, _ = owner_graph
    connection = identity_db.connection()
    migrate_request_content(connection, upgrade=False)
    connection.execute(text(
        "INSERT INTO enterprise_objects (id, workspace_id, type, owner_id, phase)"
        " VALUES (:id, :workspace, :type, :owner, :phase)"
    ), [
        {"id": uuid4(), "workspace": workspace.id, "type": object_type,
         "owner": user.id, "phase": phase}
        for object_type, phase in [("business_request", "archived"), ("synthetic_other", "active")]
    ])
    old = read_objects(connection)
    foreign_keys = inspect(connection).get_foreign_keys("enterprise_objects")
    task_keys = inspect(connection).get_foreign_keys("tasks")
    migrate_request_content(connection, upgrade=True)
    assert read_objects(connection) == [row | dict.fromkeys(CONTENT_FIELDS) for row in old]
    schema = inspect(connection)
    assert schema.get_foreign_keys("enterprise_objects") == foreign_keys
    assert schema.get_foreign_keys("tasks") == task_keys
    columns = schema.get_columns("enterprise_objects")[-6:]
    assert tuple(col["name"] for col in columns) == CONTENT_FIELDS
    assert all(col["nullable"] for col in columns)
    assert [str(col["type"]) for col in columns] == [
        "VARCHAR(4096)", "VARCHAR(120)", "VARCHAR(32)", "VARCHAR(512)", "VARCHAR(1024)", "BOOLEAN"
    ]


def test_populated_content_refuses_downgrade_before_ddl(intake_client, identity_db):
    assert post(intake_client, FULL).status_code == 201
    connection = identity_db.connection()
    before = read_objects(connection)
    with pytest.raises(DBAPIError, match="WP23 downgrade would discard request content"):
        with connection.begin_nested():
            migrate_request_content(connection, upgrade=False)
    assert MigrationContext.configure(connection).get_current_heads() == ("wp31_01",)
    assert read_objects(connection) == before


@pytest.mark.parametrize(
    "object_type, statement, optional",
    [("synthetic_other", "Synthetic", None), ("business_request", None, False),
     ("business_request", " \t", None)],
)
def test_database_rejects_wrong_kind_or_incomplete_content(
    identity_db, owner_graph, object_type, statement, optional
):
    user, workspace, _ = owner_graph
    with pytest.raises(IntegrityError, match="ck_enterprise_objects_request_content_shape"):
        with identity_db.begin_nested():
            identity_db.add(EnterpriseObject(
                workspace_id=workspace.id, owner_id=user.id, type=object_type,
                request_problem_statement=statement, request_approval_required=optional,
            ))
            identity_db.flush()
