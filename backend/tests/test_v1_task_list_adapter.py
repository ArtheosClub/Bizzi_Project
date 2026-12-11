import base64
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock
from uuid import UUID, uuid4

import pytest
from sqlalchemy import delete, event, insert, text
from sqlalchemy.exc import DBAPIError, SQLAlchemyError

from app import v1_task_list_adapter as adapter
from app.core.errors import AccessDeniedError, UnauthenticatedError
from app.models import Task, User, Workspace, WorkspaceMembership
from app.schemas.task_journey import InvalidTaskPageToken
from app.services import task_view_service as synthetic
from tests.test_v1_product_connection import assert_refusal, fixture_manifest

STAMP = datetime(2026, 12, 11, 8, 0, 0, 601, tzinfo=UTC)


def _list(engine, verifier, **options):
    return adapter.list_tasks(
        engine, fixture_manifest(), verifier,
        **({"token": "synthetic-test-token", "request_id": "fixture",
            "page_size": 20, "page_token": None} | options),
    )


@pytest.fixture
def synthetic_pg_graph(identity_db, verifier):
    engine = identity_db.get_bind().engine
    issuer, subject = "synthetic-issuer", f"task-fixture-{uuid4()}"
    verifier.claims["sub"] = subject
    owner, other, workspace, foreign, membership = (uuid4() for _ in range(5))
    with engine.begin() as conn:
        conn.execute(insert(User), [
            {"id": owner, "auth_issuer": issuer, "auth_subject": subject},
            {"id": other, "auth_issuer": issuer, "auth_subject": f"foreign-{subject}"},
        ])
        conn.execute(insert(Workspace), [
            {"id": workspace, "owner_id": owner, "name": "Task fixture"},
            {"id": foreign, "owner_id": other, "name": "Foreign fixture"},
        ])
        conn.execute(insert(WorkspaceMembership), {
            "id": membership, "workspace_id": workspace, "user_id": owner, "role": "owner",
        })
    try:
        yield engine, owner, other, workspace, foreign, membership
    finally:
        with engine.begin() as conn:
            conn.execute(delete(Task).where(Task.workspace_id.in_([workspace, foreign])))
            conn.execute(delete(WorkspaceMembership).where(
                WorkspaceMembership.workspace_id.in_([workspace, foreign]),
            ))
            conn.execute(delete(Workspace).where(Workspace.id.in_([workspace, foreign])))
            conn.execute(delete(User).where(User.id.in_([owner, other])))


@pytest.mark.parametrize(("size", "count"), [(20, 0), (20, 1), (1, 3), (20, 22), (50, 52)])
def test_synthetic_pg_pages_and_single_snapshot(
    synthetic_pg_graph, verifier, execution_policy, monkeypatch, size, count,
):
    engine, _, _, workspace, foreign, _ = synthetic_pg_graph
    tasks = [
        {"id": uuid4(), "workspace_id": workspace,
         "created_at": STAMP - timedelta(microseconds=index // 2)}
        for index in range(count)
    ]
    outsiders = [{"id": uuid4(), "workspace_id": foreign, "created_at": STAMP}]
    with engine.begin() as conn:
        conn.execute(insert(Task), tasks + outsiders)

    def verify_snapshot(connection, _manifest):
        assert connection.in_transaction()
        assert connection.scalar(text("SHOW transaction_isolation")) == "repeatable read"
        assert connection.scalar(text("SHOW transaction_read_only")) == "on"

    monkeypatch.setattr(adapter, "check_connection", verify_snapshot)
    seen = []
    cursor = None
    statements = []

    def observe(connection, cursor_object, sql, parameters, context, many):
        statements.append((connection, sql))

    while True:
        statements.clear()
        with _listen(engine, observe):
            product_page = _list(engine, verifier, page_size=size, page_token=cursor)
        reference = synthetic.TaskViewService.list(
            engine, execution_policy, verifier, token="synthetic-test-token",
            request_id="fixture", page_size=size, page_token=cursor,
        )
        assert product_page == reference
        assert statements[0][1] == "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"
        assert all(conn is statements[0][0] for conn, _ in statements)
        assert "FROM public.users" in statements[-3][1]
        assert "FROM public.workspace_memberships" in statements[-2][1]
        assert "FROM public.tasks" in statements[-1][1]
        seen.extend(item.id for item in product_page.items)
        cursor = product_page.next_page_token
        if cursor is None:
            break
        assert len(seen) <= count
    assert seen == [
        item["id"] for item in sorted(tasks, key=lambda row: (STAMP - row["created_at"], row["id"]))
    ]


@contextmanager
def _listen(engine, handler):
    event.listen(engine, "before_cursor_execute", handler)
    try:
        yield
    finally:
        event.remove(engine, "before_cursor_execute", handler)


@pytest.mark.parametrize("case", ["missing", "deactivated", "zero", "two", "owner_mismatch",
                                 "invalid_cursor", "foreign_cursor", "probe_error"])
def test_synthetic_pg_refusal_never_reads_tasks(
    synthetic_pg_graph, verifier, monkeypatch, case,
):
    engine, owner, other, _, foreign, membership = synthetic_pg_graph
    options = {}
    expectation = AccessDeniedError
    with engine.begin() as conn:
        if case == "missing":
            verifier.claims["sub"] = "unbound-fixture"
        elif case == "deactivated":
            conn.execute(
                User.__table__.update().where(User.id == owner).values(deactivated_at=STAMP),
            )
        elif case == "zero":
            conn.execute(delete(WorkspaceMembership).where(WorkspaceMembership.id == membership))
        elif case == "two":
            conn.execute(insert(WorkspaceMembership), {
                "id": uuid4(), "workspace_id": foreign, "user_id": owner, "role": "owner",
            })
        elif case == "owner_mismatch":
            conn.execute(Workspace.__table__.update().where(Workspace.owner_id == owner)
                         .values(owner_id=other))
        elif case in {"invalid_cursor", "foreign_cursor"}:
            options["page_token"] = (
                "***" if case == "invalid_cursor" else adapter._page_token(foreign, STAMP, uuid4())
            )
            expectation = InvalidTaskPageToken
        else:
            expectation = adapter.ProductConnectionError
    failure = SQLAlchemyError("synthetic details") if case == "probe_error" else None
    probe = Mock(side_effect=failure)
    monkeypatch.setattr(adapter, "check_connection", probe)
    statements = []

    def observe(connection, cursor, sql, parameters, context, many):
        statements.append(sql)

    with _listen(engine, observe), pytest.raises(expectation) as caught:
        _list(engine, verifier, **options)
    probe.assert_called_once()
    assert not any("FROM public.tasks" in sql for sql in statements)
    if case == "probe_error":
        assert_refusal(caught.value)
        assert statements == ["SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"]


def test_synthetic_pg_write_is_rejected(synthetic_pg_graph, verifier, monkeypatch):
    engine, owner, *_ = synthetic_pg_graph

    def write_in_snapshot(connection, _manifest):
        with pytest.raises(DBAPIError) as error:
            connection.execute(text("UPDATE public.users SET updated_at = now() WHERE id = :id"),
                               {"id": owner})
        assert error.value.orig.sqlstate == "25006"
        raise error.value

    monkeypatch.setattr(adapter, "check_connection", write_in_snapshot)
    with pytest.raises(adapter.ProductConnectionError) as error:
        _list(engine, verifier)
    assert_refusal(error.value)


@pytest.mark.parametrize(
    "location", ["checkout", "begin", "set", "probe", "read", "transaction_close"],
)
def test_sql_failure_is_sanitized_without_retry(verifier, monkeypatch, location):
    engine = MagicMock()
    connection = engine.connect.return_value.__enter__.return_value
    txn = connection.begin.return_value
    fault = SQLAlchemyError("sensitive synthetic driver text")
    probe = Mock()
    monkeypatch.setattr(adapter, "check_connection", probe)
    if location == "checkout":
        engine.connect.side_effect = fault
    elif location == "begin":
        connection.begin.side_effect = fault
    elif location == "set":
        connection.execute.side_effect = fault
    elif location == "probe":
        probe.side_effect = fault
    elif location == "read":
        connection.execute.side_effect = [None, fault]
    else:
        txn.__exit__.side_effect = fault
        user, workspace, membership = uuid4(), uuid4(), uuid4()
        connection.execute.side_effect = [
            None, Mock(all=Mock(return_value=[SimpleNamespace(id=user, deactivated_at=None)])),
            Mock(all=Mock(return_value=[SimpleNamespace(
                membership_id=membership, member_id=user, workspace_id=workspace,
                workspace_owner_id=user, role="owner",
            )])),
            Mock(all=Mock(return_value=[])),
        ]
    with pytest.raises(adapter.ProductConnectionError) as error:
        _list(engine, verifier)
    assert_refusal(error.value)
    engine.connect.assert_called_once()
    if location != "checkout":
        engine.connect.return_value.__exit__.assert_called_once()


def test_non_owner_stub_refuses_without_reading_tasks(verifier, monkeypatch):
    user, workspace, membership = uuid4(), uuid4(), uuid4()
    engine = MagicMock()
    connection = engine.connect.return_value.__enter__.return_value
    connection.execute.side_effect = [
        None, Mock(all=Mock(return_value=[SimpleNamespace(id=user, deactivated_at=None)])),
        Mock(all=Mock(return_value=[SimpleNamespace(
            membership_id=membership, member_id=user, workspace_id=workspace,
            workspace_owner_id=user, role="viewer",
        )])),
    ]
    monkeypatch.setattr(adapter, "check_connection", Mock())
    with pytest.raises(AccessDeniedError):
        _list(engine, verifier)
    assert connection.execute.call_count == 3


@pytest.mark.parametrize("token", [None, "", "wrong"])
def test_authentication_precedes_checkout(verifier, token):
    engine = Mock()
    with pytest.raises(UnauthenticatedError):
        _list(engine, verifier, token=token)
    engine.connect.assert_not_called()


@pytest.mark.parametrize("options", [{"request_id": ""}, {"page_size": 0}, {"page_size": 51},
                                     {"page_size": True}])
def test_bad_internal_request_never_checks_out(verifier, options):
    engine = Mock()
    with pytest.raises(AccessDeniedError):
        _list(engine, verifier, **options)
    engine.connect.assert_not_called()


@pytest.mark.parametrize("offset", [-360, 0, 120])
def test_cursor_encoding_matches_the_existing_codec(offset):
    ids = [UUID(int=value) for value in (0, 1, 2**128 - 1)]
    for workspace in ids:
        for task in ids:
            stamp = STAMP.astimezone(timezone(timedelta(minutes=offset)))
            encoded = adapter._page_token(workspace, stamp, task)
            assert encoded == synthetic._page_token(workspace, stamp, task)
            assert adapter._page_position(encoded, workspace) == (STAMP, task)
            assert synthetic._page_position(encoded, workspace) == (STAMP, task)


@pytest.mark.parametrize(
    "case", ["duplicate", "nested", "padding", "foreign", "bad", "noncanonical"],
)
def test_cursor_refusal_parity(case):
    workspace, task = uuid4(), uuid4()
    good = synthetic._page_token(workspace, STAMP, task)
    payload = base64.urlsafe_b64decode(good + "=" * (-len(good) % 4))
    if case in {"duplicate", "nested", "noncanonical"}:
        bad = {
            "duplicate": payload[:-1] + b',"v":1}',
            "nested": payload[:-1] + b',"extra":{"k":1,"k":2}}',
            "noncanonical": b" " + payload,
        }[case]
        token = base64.urlsafe_b64encode(bad).decode().rstrip("=")
    else:
        token = {"padding": good + "=", "foreign": good, "bad": "!"}[case]
        if case == "foreign":
            workspace = uuid4()
    for codec in (adapter._page_position, synthetic._page_position):
        with pytest.raises(InvalidTaskPageToken):
            codec(token, workspace)
