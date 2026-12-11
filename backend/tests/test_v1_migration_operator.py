"""ADR-0043 closed operator, exercised only on a synthetic fixture schema."""

import os
import subprocess
import sys
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, event, text

from app import v1_migration_operator as operator
from app.core.preproduction_guard import require_engine
from app.v1_product_policy import DatabaseDestination
from tests.ci_compose_verification import EXPECTED_SCHEMA, QUERIES, canonical_schema

VERSIONS = Path(__file__).resolve().parents[1] / "alembic" / "versions"
SCHEMA = "v1mig_" + "0" * 32
IDENTITY = ("bizzi_test", "bizzi", "bizzi", "127.0.0.1", 5432, False, "42", SCHEMA, True)
EXPECTED = operator._Expected(
    DatabaseDestination("postgresql+psycopg", "127.0.0.1", 5432, "bizzi_test", "42", "fixture"),
    "bizzi",
    SCHEMA,
    True,
    operator.SCHEMA_SHA256,
)


def _assert_refusal(info, status="refused"):
    error = info.value
    assert (str(error), error.message, error.status) == (
        "V1 product migration refused",
        "V1 product migration refused",
        status,
    )
    assert error.__cause__ is error.__context__ is None


def _rewritten_projection(schema):
    return EXPECTED_SCHEMA | {
        "indexes": [
            [table, name, ddl.replace(" ON public.", f" ON {schema}.")]
            for table, name, ddl in EXPECTED_SCHEMA["indexes"]
        ],
    }


@pytest.fixture
def isolated(execution_policy, tmp_path):
    assert os.geteuid() > 0
    url = os.environ["DATABASE_URL"]
    admin = create_engine(url)
    schema = f"v1mig_{uuid4().hex}"
    engine = create_engine(url, connect_args={"options": f"-c search_path={schema}"})
    try:
        require_engine(admin, execution_policy)
        require_engine(engine, execution_policy)
        with admin.begin() as conn:
            conn.execute(text(f'CREATE SCHEMA "{schema}"'))
        try:
            with engine.connect() as conn:
                row = conn.execute(operator._IDENTITY).one()
                assert row[0:3] == ("bizzi_test", "bizzi", "bizzi")
                assert row[5] is False and row[7] == schema
            expected = operator._Expected(
                DatabaseDestination(
                    "postgresql+psycopg", row[3], row[4], row[0], row[6], "fixture"
                ),
                row[1],
                schema,
                row[8],
                canonical_schema(_rewritten_projection(schema)),
            )

            def snapshot():
                path = tmp_path / uuid4().hex
                path.mkdir(mode=0o700)
                return path

            yield engine, expected, snapshot
        finally:
            engine.dispose()
            with admin.begin() as conn:
                conn.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
    finally:
        admin.dispose()


@pytest.fixture
def revisions(tmp_path):
    folder = tmp_path / "sources"
    folder.mkdir()
    for path in VERSIONS.glob("*.py"):
        (folder / path.name).write_bytes(path.read_bytes())
    return folder


def _run(isolated, source=VERSIONS):
    engine, expected, snapshot = isolated
    return operator._migrate_fixture(engine, expected, source, snapshot())


def _empty(isolated):
    engine, expected, _ = isolated
    with engine.connect() as conn:
        return conn.execute(operator._EMPTY, {"schema": expected.schema}).scalar_one()


def test_admit_always_refuses_without_calling_the_fixture_path(monkeypatch):
    def unexpected(*_args):
        pytest.fail("public admission performed work")

    for name in ("_snapshot", "_check_fixture", "_migrate_fixture", "_apply"):
        monkeypatch.setattr(operator, name, unexpected)
    try:
        raise ValueError("private diagnostic")
    except ValueError:
        with pytest.raises(operator.ProductMigrationError) as info:
            operator.admit()
        _assert_refusal(info)


def test_import_and_revision_loading_bypass_repository_env_and_settings(tmp_path):
    snapshot = tmp_path / "snapshot"
    snapshot.mkdir(mode=0o700)
    code = """
import sys
from pathlib import Path

class Guard:
    def find_spec(self, fullname, path=None, target=None):
        assert fullname not in ('app.core.config', 'app.core.preproduction_guard', 'app.models')
        return None

sys.meta_path.insert(0, Guard())
repo_env = Path('alembic/env.py').resolve()

def audit(event, args):
    if event == 'exec' and Path(args[0].co_filename).resolve() == repo_env:
        raise AssertionError('repository env.py executed')
    if event == 'open' and isinstance(args[0], str) and Path(args[0]).name == 'alembic.ini':
        raise AssertionError('repository alembic.ini read')

sys.addaudithook(audit)
from app import v1_migration_operator as operator
operator._snapshot(Path(sys.argv[1]), Path(sys.argv[2]))
"""
    subprocess.run(
        [sys.executable, "-c", code, str(VERSIONS), str(snapshot)],
        check=True,
        cwd=VERSIONS.parent.parent,
    )


@pytest.mark.parametrize("index", range(len(IDENTITY)))
@pytest.mark.parametrize("fault", ["null", "mismatch", "read_error"])
def test_each_q0m_observation_refuses(index, fault):
    conn = Mock()
    row = list(IDENTITY)
    if fault == "null":
        row[index] = None
    elif fault == "mismatch":
        value = row[index]
        row[index] = not value if type(value) is bool else (42 if type(value) is int else "wrong")
    else:
        conn.execute.return_value.one.side_effect = RuntimeError(f"unavailable observation {index}")
    conn.execute.return_value.one.return_value = row
    if fault == "read_error":
        engine = Mock()
        engine.connect.return_value = conn
        with pytest.MonkeyPatch.context() as monkeypatch:
            monkeypatch.setattr(operator, "_check_fixture", Mock())
            monkeypatch.setattr(operator, "_snapshot", Mock())
            with pytest.raises(operator.ProductMigrationError) as info:
                operator._migrate_fixture(engine, EXPECTED, VERSIONS, VERSIONS)
        conn.begin.return_value.rollback.assert_called_once_with()
    else:
        with pytest.raises(operator.ProductMigrationError) as info:
            operator._verify_identity(conn, EXPECTED)
    _assert_refusal(info)


def test_q0m_requires_exact_types_not_python_equality():
    conn = Mock()
    for index, value in ((4, 5432.0), (5, 0), (8, 1)):
        row = list(IDENTITY)
        row[index] = value
        assert tuple(row) == IDENTITY
        conn.execute.return_value.one.return_value = row
        with pytest.raises(operator.ProductMigrationError) as info:
            operator._verify_identity(conn, EXPECTED)
        _assert_refusal(info)


@pytest.mark.parametrize("fault", ["missing", "extra", "modified", "symlink", "stale_bytecode"])
def test_revision_inventory_is_checked_before_any_loader_call(
    tmp_path, revisions, monkeypatch, fault
):
    snapshot = tmp_path / "snapshot"
    snapshot.mkdir(mode=0o700)
    path = revisions / "wp23_02_business_request_idempotency.py"
    if fault == "missing":
        path.unlink()
    elif fault == "extra":
        (revisions / "extra.py").write_text("raise AssertionError('loaded extra revision')\n")
    elif fault == "modified":
        path.write_text("raise AssertionError('loaded changed revision')\n")
    elif fault == "symlink":
        path.unlink()
        path.symlink_to(VERSIONS / path.name)
    else:
        (snapshot / "__pycache__").mkdir()
    loader = Mock()
    monkeypatch.setattr(operator, "ScriptDirectory", loader)
    with pytest.raises(operator.ProductMigrationError) as info:
        operator._snapshot(revisions, snapshot)
    _assert_refusal(info)
    loader.assert_not_called()


def test_snapshot_lookup_failure_is_sanitized(tmp_path):
    fresh = tmp_path / "fresh"
    fresh.mkdir(mode=0o700)
    engine = Mock()
    engine.url = create_engine("postgresql+psycopg://bizzi@localhost:5432/bizzi_test").url
    with pytest.raises(operator.ProductMigrationError) as info:
        operator._migrate_fixture(engine, EXPECTED, tmp_path / "unavailable", fresh)
    engine.connect.assert_not_called()
    _assert_refusal(info)


def test_empty_to_head_and_noop_match_pinned_r15(isolated, revisions):
    engine, expected, _ = isolated
    assert operator.SCHEMA_SHA256 == canonical_schema(EXPECTED_SCHEMA)
    assert _empty(isolated)
    assert _run(isolated) == "committed"
    with engine.connect() as conn:
        payload = operator._projection(conn, expected.schema)
        assert payload == _rewritten_projection(expected.schema)
        observed = {}
        for key in ("tables", "revisions", "columns", "indexes", "foreign_keys"):
            sql = QUERIES[key].replace("'public'", f"'{expected.schema}'")
            if key == "revisions":
                sql = sql.replace(
                    "FROM alembic_version", f'FROM "{expected.schema}".alembic_version'
                )
            rows = conn.execute(text(sql))
            observed[key] = (
                [row[0] for row in rows]
                if key in {"tables", "revisions"}
                else [list(row) for row in rows]
            )
        assert observed == payload
        assert operator._digest(conn, expected.schema) == expected.schema_sha256

    statements = []

    def observe(_conn, _cursor, statement, _params, _context, _executemany):
        statements.append(statement.strip().split()[0].upper())

    event.listen(engine, "before_cursor_execute", observe)
    try:
        assert _run(isolated) == "committed"
        assert set(statements) <= {"SET", "SELECT"}
        path = revisions / "wp23_02_business_request_idempotency.py"
        path.write_bytes(path.read_bytes() + b"\n")
        with pytest.raises(operator.ProductMigrationError) as info:
            _run(isolated, revisions)
        _assert_refusal(info)
    finally:
        event.remove(engine, "before_cursor_execute", observe)


@pytest.mark.parametrize(
    "ddl",
    [
        "CREATE TABLE already_here (id integer)",
        "CREATE FUNCTION already_here() RETURNS integer LANGUAGE SQL AS 'SELECT 1'",
        "CREATE TYPE already_here AS ENUM ('a')",
        'CREATE COLLATION already_here FROM pg_catalog."C"',
        "CREATE VIEW alembic_version AS SELECT 'wp23_02'::text AS version_num",
        "CREATE TABLE alembic_version (version_num varchar(32))",
        "CREATE TABLE alembic_version AS SELECT 'wp31_01'::text AS version_num",
        "CREATE TABLE alembic_version AS SELECT 'unknown'::text AS version_num",
        "CREATE TABLE alembic_version AS SELECT unnest(ARRAY['wp23_02', 'wp31_01']) AS version_num",
    ],
)
def test_refuses_unrecognized_start_state(isolated, ddl):
    engine, expected, _ = isolated
    with engine.begin() as conn:
        conn.execute(text(ddl))
    with pytest.raises(operator.ProductMigrationError) as info:
        _run(isolated)
    _assert_refusal(info)
    with engine.connect() as conn:
        assert (
            conn.execute(
                text(
                    "SELECT count(*) FROM pg_catalog.pg_tables "
                    "WHERE schemaname=:schema AND tablename='enterprise_objects'"
                ),
                {"schema": expected.schema},
            ).scalar_one()
            == 0
        )


@pytest.mark.parametrize("state", ["wrong_schema", "other_version", "temporary_version"])
def test_refuses_wrong_effective_path_or_version_substitute(isolated, state):
    engine, expected, _ = isolated
    # Hold the only pooled connection so the alteration is definitely on the
    # same backend used by the operator.
    poison = {
        "wrong_schema": "SET search_path TO pg_catalog",
        "other_version": f'SET search_path TO "{expected.schema}", public',
        "temporary_version": "CREATE TEMP TABLE alembic_version(version_num varchar(32))",
    }
    with engine.begin() as conn:
        conn.execute(text(poison[state]))
    try:
        with pytest.raises(operator.ProductMigrationError) as info:
            _run(isolated)
        _assert_refusal(info)
        assert _empty(isolated)
    finally:
        engine.dispose()


def test_lock_held_refuses_without_waiting_or_ddl(isolated):
    engine, _, _ = isolated
    with engine.connect() as other, other.begin():
        other.execute(text("SELECT pg_catalog.pg_advisory_xact_lock(424242, 3)"))
        with pytest.raises(operator.ProductMigrationError) as info:
            _run(isolated)
        _assert_refusal(info)
        assert _empty(isolated)


def test_digest_failure_rolls_back_tables_and_version(isolated):
    engine, expected, snapshot = isolated
    with pytest.raises(operator.ProductMigrationError) as info:
        operator._migrate_fixture(
            engine,
            replace(expected, schema_sha256="0" * 64),
            VERSIONS,
            snapshot(),
        )
    _assert_refusal(info)
    assert _empty(isolated)
    assert _run(isolated) == "committed"


@pytest.mark.parametrize(
    ("check_fails", "commit_fails", "rollback_fails", "close_fails", "status"),
    [
        (False, True, False, False, "unknown"),
        (True, False, False, False, "refused"),
        (True, False, True, False, "unknown"),
        (True, False, False, True, "unknown"),
        (False, False, False, True, "unknown"),
    ],
)
def test_outcome_after_commit_or_cleanup_failure(
    monkeypatch,
    check_fails,
    commit_fails,
    rollback_fails,
    close_fails,
    status,
):
    engine = Mock()
    connection = engine.connect.return_value
    transaction = connection.begin.return_value
    connection.get_transaction.return_value = transaction
    monkeypatch.setattr(operator, "_check_fixture", Mock())
    monkeypatch.setattr(operator, "_snapshot", Mock())
    apply = Mock(side_effect=RuntimeError("private validation detail") if check_fails else None)
    monkeypatch.setattr(operator, "_apply", apply)
    if commit_fails:
        transaction.commit.side_effect = RuntimeError("private commit detail")
    if rollback_fails:
        transaction.rollback.side_effect = RuntimeError("private rollback detail")
    if close_fails:
        connection.close.side_effect = RuntimeError("private close detail")

    with pytest.raises(operator.ProductMigrationError) as info:
        operator._migrate_fixture(engine, EXPECTED, VERSIONS, VERSIONS)
    _assert_refusal(info, status)
    apply.assert_called_once()
    engine.connect.assert_called_once_with()
    connection.close.assert_called_once_with()
    if check_fails:
        transaction.commit.assert_not_called()
        transaction.rollback.assert_called_once_with()
    else:
        transaction.commit.assert_called_once_with()
        transaction.rollback.assert_not_called()


def test_cancellation_is_propagated_after_rollback_and_close(monkeypatch):
    engine = Mock()
    connection = engine.connect.return_value
    monkeypatch.setattr(operator, "_check_fixture", Mock())
    monkeypatch.setattr(operator, "_snapshot", Mock())
    monkeypatch.setattr(operator, "_apply", Mock(side_effect=KeyboardInterrupt))
    with pytest.raises(KeyboardInterrupt):
        operator._migrate_fixture(engine, EXPECTED, VERSIONS, VERSIONS)
    engine.connect.assert_called_once_with()
    connection.begin.return_value.rollback.assert_called_once_with()
    connection.close.assert_called_once_with()
