"""Read-only, same-snapshot comparison with the admitted synthetic recovery oracle."""

from unittest.mock import Mock
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.engine import URL
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import sessionmaker

from app import v1_recovery_adapter as adapter
from app.cli.bootstrap_owner import bootstrap_owner
from app.cli.bootstrap_recover import recover_bootstrap
from app.core.preproduction_guard import POLICY_KEY
from tests.test_v1_bootstrap_adapter import (
    fixture_probe,
    isolated_schema,
    synthetic_identity,
    table_snapshot,
)


@pytest.fixture
def identity_fixture(tmp_path):
    return synthetic_identity(tmp_path)


@pytest.fixture
def venue(execution_policy):
    with isolated_schema(execution_policy) as value:
        yield value


@pytest.fixture
def ceremony(venue, identity_fixture, execution_policy, monkeypatch):
    engine, schema = venue
    settings, verifier, args = identity_fixture
    sessions = sessionmaker(bind=engine, info={POLICY_KEY: execution_policy})
    monkeypatch.setattr(adapter, "check_connection", fixture_probe(schema, "recovery"))

    def seed():
        with sessions() as session:
            result = bootstrap_owner(session, settings=settings, **args)
        return (result.user_id, result.workspace_id, result.membership_id)

    def actual(**overrides):
        return adapter._recover_fixture(
            engine,
            object(),
            verifier,
            **({"schema": schema} | args | overrides),
        )

    def oracle(**overrides):
        return recover_bootstrap(engine, execution_policy, settings=settings, **(args | overrides))

    return seed, actual, oracle


def assert_matches(actual, oracle, outcome):
    assert (actual.outcome, actual.subject_ids) == (oracle.outcome, oracle.subject_ids)
    assert actual.outcome == outcome


@pytest.mark.parametrize("withhold", [False, True])
def test_committed_parity(ceremony, withhold):
    seed, actual, oracle = ceremony
    ids = seed()
    if withhold:
        del ids
    result = actual()
    assert_matches(result, oracle(), "COMMITTED")
    if not withhold:
        assert result.subject_ids == ids


@pytest.mark.parametrize(
    "disturbance",
    [
        "missing_user",
        "missing_workspace",
        "missing_membership",
        "missing_audit",
        "extra_user",
        "extra_workspace",
        "extra_membership",
        "wrong_content",
        "wrong_subject",
        "wrong_owner",
        "deactivated",
        "wrong_identity",
        "wrong_workspace",
    ],
)
def test_disturbed_graph_matches_unknown_oracle(venue, ceremony, disturbance):
    engine, _ = venue
    seed, actual, oracle = ceremony
    owner, workspace, _ = seed()
    other = uuid4()
    with engine.begin() as conn:
        if disturbance in {"missing_user", "missing_workspace", "missing_membership"}:
            conn.execute(text("DELETE FROM workspace_memberships"))
            if disturbance != "missing_membership":
                conn.execute(text("DELETE FROM audit_records"))
                conn.execute(text("DELETE FROM workspaces"))
            if disturbance == "missing_user":
                conn.execute(text("DELETE FROM users"))
        elif disturbance == "missing_audit":
            conn.execute(text("DELETE FROM audit_records WHERE subject_user_id IS NOT NULL"))
        elif disturbance == "extra_user":
            conn.execute(text("INSERT INTO users (id) VALUES (:id)"), {"id": other})
        elif disturbance == "extra_workspace":
            conn.execute(
                text("INSERT INTO workspaces (id, owner_id, name) VALUES (:id,:owner,'other')"),
                {"id": other, "owner": owner},
            )
        elif disturbance == "extra_membership":
            conn.execute(text("INSERT INTO users (id) VALUES (:id)"), {"id": other})
            conn.execute(
                text(
                    "INSERT INTO workspace_memberships (id, user_id, workspace_id, role) "
                    "VALUES (:id,:user,:workspace,'owner')"
                ),
                {"id": uuid4(), "user": other, "workspace": workspace},
            )
        elif disturbance == "wrong_content":
            conn.execute(
                text(
                    "UPDATE audit_records SET content='{}'::jsonb WHERE subject_user_id IS NOT NULL"
                )
            )
        elif disturbance == "wrong_subject":
            conn.execute(
                text(
                    "UPDATE audit_records SET subject_user_id=:id WHERE subject_user_id IS NOT NULL"
                ),
                {"id": other},
            )
        elif disturbance == "wrong_owner":
            conn.execute(text("INSERT INTO users (id) VALUES (:id)"), {"id": other})
            conn.execute(text("UPDATE workspaces SET owner_id=:id"), {"id": other})
        elif disturbance == "deactivated":
            conn.execute(text("UPDATE users SET deactivated_at=now()"))
    overrides = {
        "wrong_identity": {"expected_subject": "wrong"},
        "wrong_workspace": {"workspace_name": "wrong"},
    }.get(disturbance, {})
    result = actual(**overrides)
    assert_matches(result, oracle(**overrides), "UNKNOWN")
    assert result.subject_ids is None


def test_empty_and_rolled_back_graph(venue, ceremony):
    engine, _ = venue
    _, actual, oracle = ceremony
    assert_matches(actual(), oracle(), "UNKNOWN")
    with engine.connect() as conn:
        with conn.begin() as transaction:
            conn.execute(text("INSERT INTO users (id) VALUES (:id)"), {"id": uuid4()})
            transaction.rollback()
    assert_matches(actual(), oracle(), "UNKNOWN")


def test_read_only_snapshot_rejects_write_and_preserves_rows(venue, ceremony, monkeypatch):
    engine, _ = venue
    seed, actual, oracle = ceremony
    seed()
    before = table_snapshot(engine)

    def write(conn, *args):
        assert conn.execute(text("SHOW transaction_isolation")).scalar_one() == "repeatable read"
        assert conn.execute(text("SHOW transaction_read_only")).scalar_one() == "on"
        try:
            conn.execute(text("DELETE FROM users"))
        except DBAPIError as error:
            assert error.orig.sqlstate == "25006"
            raise
        pytest.fail("the read-only snapshot accepted a write")

    monkeypatch.setattr(adapter, "_read_graph", write)
    assert actual() == adapter.RecoveryResult("UNKNOWN")
    assert table_snapshot(engine) == before
    assert oracle().outcome == "COMMITTED"


def test_late_commit_does_not_change_open_snapshot(ceremony, monkeypatch):
    seed, actual, oracle = ceremony
    read = adapter._read_graph

    def read_then_commit(connection, *args):
        assert read(connection, *args) is None
        seed()
        return read(connection, *args)

    with monkeypatch.context() as patch:
        patch.setattr(adapter, "_read_graph", read_then_commit)
        assert actual() == adapter.RecoveryResult("UNKNOWN")
    assert_matches(actual(), oracle(), "COMMITTED")


@pytest.mark.parametrize(
    "problem", ["sql", "finalize", "close", "public", "destination", "auth", "temp", "schema"]
)
def test_unknown_without_reconnect_or_ids(identity_fixture, monkeypatch, problem):
    _, verifier, args = identity_fixture
    engine = Mock()
    engine.url = URL.create(
        "postgresql+psycopg",
        username="bizzi",
        host="localhost",
        port=5432,
        database="other" if problem == "destination" else "bizzi_test",
    )
    conn = engine.connect.return_value
    txn = conn.begin.return_value
    schema = "public" if problem == "public" else "v1boot_" + "0" * 32
    conn.execute.return_value.one.return_value = (
        schema if problem != "schema" else "wrong",
        ["pg_catalog", schema],
        100 if problem == "temp" else 0,
        "bizzi_test",
        "bizzi",
    )
    check = Mock()
    monkeypatch.setattr(adapter, "check_connection", check)
    read = Mock(return_value=tuple(uuid4() for _ in range(3)))
    monkeypatch.setattr(adapter, "_read_graph", read)
    if problem == "sql":
        read.side_effect = DBAPIError(None, None, RuntimeError("private diagnostic"), False)
    elif problem == "finalize":
        txn.rollback.side_effect = RuntimeError("private finalization")
    elif problem == "close":
        conn.close.side_effect = RuntimeError("private close")
    elif problem == "auth":
        args = args | {"expected_subject": "wrong"}
    result = adapter._recover_fixture(engine, object(), verifier, schema=schema, **args)
    assert result == adapter.RecoveryResult("UNKNOWN")
    if problem in {"public", "destination", "auth"}:
        engine.connect.assert_not_called()
    else:
        engine.connect.assert_called_once_with()
        conn.close.assert_called_once_with()
    if problem in {"temp", "schema"}:
        check.assert_not_called()
        read.assert_not_called()


def test_public_admit_always_refuses():
    with pytest.raises(adapter.ProductRecoveryError) as error:
        adapter.admit()
    assert str(error.value) == "V1 recovery refused"
    assert error.value.__cause__ is error.value.__context__ is None
