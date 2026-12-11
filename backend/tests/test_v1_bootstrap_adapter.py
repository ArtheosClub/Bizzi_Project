"""Private Owner bootstrap fixtures, gated to an isolated synthetic schema."""

import os
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import UUID, uuid4

import pytest
from alembic.config import Config
from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext, MigrationStep
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import URL
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import sessionmaker

from app import v1_bootstrap_adapter as adapter
from app.cli.bootstrap_owner import bootstrap_owner
from app.core.preproduction_guard import POLICY_KEY, require_engine
from app.core.supabase_verifier import SupabaseTokenVerifier
from tests.test_bootstrap_owner import synthetic_credentials
from tests.test_supabase_verifier import ISSUER

SUBJECT = "synthetic-bootstrap-recovery"
WORKSPACE = " Synthetic Owner Workspace "
TABLES = ("users", "workspaces", "workspace_memberships", "audit_records")
APP_ARGS = {"expected_issuer": ISSUER, "expected_subject": SUBJECT, "workspace_name": WORKSPACE}


@contextmanager
def isolated_schema(policy):
    assert os.geteuid() > 0
    destination = os.environ["DATABASE_URL"]
    admin = create_engine(destination)
    schema = f"v1boot_{uuid4().hex}"
    engine = create_engine(destination, connect_args={"options": f"-c search_path={schema}"})
    try:
        require_engine(admin, policy)
        require_engine(engine, policy)
        with admin.begin() as conn:
            conn.execute(text(f'CREATE SCHEMA "{schema}"'))
        try:
            config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
            script = ScriptDirectory.from_config(config)
            revisions = reversed(list(script.walk_revisions()))
            steps = [
                MigrationStep.upgrade_from_script(script.revision_map, rev) for rev in revisions
            ]
            with engine.begin() as conn:
                ctx = MigrationContext.configure(
                    conn,
                    opts={"fn": lambda _heads, _context: steps, "version_table_schema": schema},
                )
                with Operations.context(ctx):
                    ctx.run_migrations()
            yield engine, schema
        finally:
            engine.dispose()
            with admin.begin() as conn:
                conn.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
    finally:
        admin.dispose()


def synthetic_identity(tmp_path):
    settings, sign = synthetic_credentials(tmp_path)
    return settings, SupabaseTokenVerifier(settings), APP_ARGS | {"token": sign(SUBJECT)}


@pytest.fixture
def identity_fixture(tmp_path):
    return synthetic_identity(tmp_path)


@pytest.fixture
def venue(execution_policy):
    with isolated_schema(execution_policy) as value:
        yield value


def fixture_probe(schema, expected):
    def probe(connection, manifest, *, operation: str):
        assert connection.in_transaction()
        assert operation == expected
        result = connection.execute(
            text(
                "SELECT current_database(), current_user, current_schema(), "
                "current_setting('transaction_isolation'), current_setting('transaction_read_only')"
            )
        ).one()
        isolation, readonly = (
            ("read committed", "off")
            if expected == "bootstrap"
            else (
                "repeatable read",
                "on",
            )
        )
        assert tuple(result) == ("bizzi_test", "bizzi", schema, isolation, readonly)

    return probe


@pytest.fixture
def invoke(venue, identity_fixture, monkeypatch):
    engine, schema = venue
    _, verifier, args = identity_fixture
    monkeypatch.setattr(adapter, "check_connection", fixture_probe(schema, "bootstrap"))

    def run(**overrides):
        return adapter._bootstrap_fixture(
            engine,
            object(),
            verifier,
            **({"schema": schema} | args | overrides),
        )

    return run


def table_snapshot(engine):
    with engine.connect() as conn:
        return {
            name: [
                dict(row)
                for row in conn.execute(
                    text(f"SELECT * FROM {name}"),
                ).mappings()
            ]
            for name in TABLES
        }


def row_counts(venue):
    engine, _ = venue
    return tuple(map(len, table_snapshot(engine).values()))


def normalized(data, ids):
    replacements = {str(value): f"ID{i}" for i, value in enumerate(ids)}
    time_columns = {"created_at", "updated_at"}
    audit_rows = sorted(data["audit_records"], key=lambda row: row["action"])
    assert len({row["created_at"] for row in audit_rows}) == 1
    for i, row in enumerate(audit_rows):
        replacements[str(row["id"])] = f"AUDIT{i}"

    def normalize(value):
        if isinstance(value, (str, UUID)):
            return replacements.get(str(value), value)
        if isinstance(value, list):
            return [normalize(item) for item in value]
        if isinstance(value, dict):
            return {key: normalize(item) for key, item in value.items() if key not in time_columns}
        return value

    return normalize(data | {"audit_records": audit_rows})


def test_bootstrap_full_graph_parity_and_committed_duplicate_refusal(
    venue,
    invoke,
    execution_policy,
    identity_fixture,
):
    engine, _ = venue
    settings, _, args = identity_fixture
    with isolated_schema(execution_policy) as (synthetic, _):
        sessions = sessionmaker(bind=synthetic, info={POLICY_KEY: execution_policy})
        with sessions() as session:
            oracle = bootstrap_owner(session, settings=settings, **args)
        expected_ids = (oracle.user_id, oracle.workspace_id, oracle.membership_id)
        result = invoke()
        assert result.outcome == "COMMITTED" and result.ids is not None
        assert normalized(table_snapshot(engine), result.ids) == normalized(
            table_snapshot(synthetic),
            expected_ids,
        )
    before = table_snapshot(engine)
    assert invoke() == adapter.BootstrapOutcome("REFUSED", reason="already_exists")
    assert table_snapshot(engine) == before


@pytest.mark.parametrize("kind", ["bound", "extra"])
def test_preexisting_graph_never_passes(venue, invoke, kind):
    engine, _ = venue
    with engine.begin() as conn:
        conn.execute(
            text("INSERT INTO users (id, auth_issuer, auth_subject) VALUES (:id,:iss,:sub)"),
            {"id": uuid4(), "iss": ISSUER, "sub": SUBJECT if kind == "bound" else "other"},
        )
    before = table_snapshot(engine)
    reason = "identity_bound" if kind == "bound" else "refused"
    assert invoke() == adapter.BootstrapOutcome("REFUSED", reason=reason)
    assert table_snapshot(engine) == before


def test_read_back_mismatch_rolls_back_all_six_rows(venue, invoke, monkeypatch):
    read = adapter._read_graph

    def corrupt(connection, *args):
        assert connection.in_transaction()
        ids = read(connection, *args)
        assert ids is not None
        return (uuid4(), ids[1], ids[2])

    monkeypatch.setattr(adapter, "_read_graph", corrupt)
    assert invoke() == adapter.BootstrapOutcome("REFUSED", reason="refused")
    assert row_counts(venue) == (0, 0, 0, 0)


@pytest.mark.parametrize(
    "statement",
    [
        "_BEGIN",
        "_SET_PATH",
        "_SCOPE_STATE",
        "_PREVIOUS_TIMEOUT",
        "_SET_TIMEOUT",
        "_ACQUIRE",
        "_RESTORE_TIMEOUT",
        "_PRIOR_AUDIT",
        "_PRIOR_IDENTITY",
        "_INSERT_USER",
        "_INSERT_WORKSPACE",
        "_INSERT_MEMBERSHIP",
        "_INSERT_AUDITS",
        "_READ_USERS",
        "_READ_WORKSPACES",
        "_READ_MEMBERSHIPS",
        "_READ_AUDITS",
    ],
)
def test_sql_error_rolls_back_without_original_diagnostics(venue, invoke, statement):
    engine, _ = venue
    target = getattr(adapter, statement)

    def intercept(_conn, clause, _multiparams, _params, _opts):
        if clause is target:
            raise DBAPIError(None, None, RuntimeError("private diagnostic"), False)

    event.listen(engine, "before_execute", intercept)
    try:
        assert invoke() == adapter.BootstrapOutcome("REFUSED", reason="refused")
    finally:
        event.remove(engine, "before_execute", intercept)
    assert row_counts(venue) == (0, 0, 0, 0)


def test_advisory_lock_timeout_is_bounded(venue, invoke):
    engine, _ = venue
    with engine.connect() as other, other.begin():
        other.execute(text("SELECT pg_catalog.pg_advisory_xact_lock(424242, 1)"))
        assert invoke() == adapter.BootstrapOutcome("REFUSED", reason="busy")
        assert row_counts(venue) == (0, 0, 0, 0)


@pytest.mark.parametrize(
    ("constraint", "reason"),
    [
        ("uq_audit_bootstrap_action", "already_exists"),
        ("uq_users_auth_issuer_auth_subject", "identity_bound"),
        ("unrelated", "refused"),
    ],
)
def test_named_uniqueness_failure_comes_from_rollback(
    venue, invoke, monkeypatch, constraint, reason
):
    writer = adapter._write_graph

    class UniqueError(Exception):
        diag = SimpleNamespace(constraint_name=constraint)

    def write(*args):
        writer(*args)
        raise IntegrityError(None, None, UniqueError("private diagnostic"))

    monkeypatch.setattr(adapter, "_write_graph", write)
    assert invoke() == adapter.BootstrapOutcome("REFUSED", reason=reason)
    assert row_counts(venue) == (0, 0, 0, 0)


@pytest.mark.parametrize(
    "change",
    [
        {"expected_issuer": ""},
        {"expected_subject": "wrong"},
        {"token": "invalid"},
        {"workspace_name": "   "},
        {"workspace_name": "x" * 256},
        {"schema": "public"},
        {"schema": "v1boot_" + "A" * 32},
        {},
    ],
)
def test_invalid_input_never_checks_out(identity_fixture, change):
    _, verifier, args = identity_fixture
    engine = Mock()
    engine.url = URL.create(
        "postgresql+psycopg",
        username="bizzi",
        host="localhost",
        port=5432,
        database="bizzi_test" if change else "other",
    )
    result = adapter._bootstrap_fixture(
        engine,
        object(),
        verifier,
        **({"schema": "v1boot_" + "0" * 32} | args | change),
    )
    assert result == adapter.BootstrapOutcome("REFUSED", reason="refused")
    engine.connect.assert_not_called()


@pytest.mark.parametrize("failure", ["rollback", "commit", "close", "cancel"])
def test_uncertain_outcomes_and_cancellation(identity_fixture, monkeypatch, failure):
    _, verifier, args = identity_fixture
    engine = Mock()
    engine.url = URL.create(
        "postgresql+psycopg", username="bizzi", host="localhost", port=5432, database="bizzi_test"
    )
    conn = engine.connect.return_value
    txn = conn.begin.return_value
    ids = tuple(uuid4() for _ in range(3))
    monkeypatch.setattr(adapter, "_pin_schema", Mock())
    monkeypatch.setattr(adapter, "check_connection", Mock())
    monkeypatch.setattr(adapter, "_lock", Mock())
    monkeypatch.setattr(adapter, "_write_graph", Mock(return_value=ids))
    read = Mock(return_value=ids)
    monkeypatch.setattr(adapter, "_read_graph", read)
    conn.execute.return_value.scalar_one_or_none.return_value = None
    if failure == "rollback":
        read.side_effect = RuntimeError("private diagnostic")
        txn.rollback.side_effect = RuntimeError("private rollback")
    elif failure == "commit":
        txn.commit.side_effect = RuntimeError("private commit")
    elif failure == "close":
        conn.close.side_effect = RuntimeError("private close")
    else:
        read.side_effect = KeyboardInterrupt
        txn.rollback.side_effect = RuntimeError("private rollback")
        conn.close.side_effect = RuntimeError("private close")

    def run():
        return adapter._bootstrap_fixture(
            engine,
            object(),
            verifier,
            schema="v1boot_" + "0" * 32,
            **args,
        )

    if failure == "cancel":
        with pytest.raises(KeyboardInterrupt):
            run()
    else:
        assert run() == adapter.BootstrapOutcome("UNKNOWN")
    engine.connect.assert_called_once_with()
    conn.close.assert_called_once_with()
    if failure in {"rollback", "cancel"}:
        txn.commit.assert_not_called()
        txn.rollback.assert_called_once_with()
    else:
        txn.commit.assert_called_once_with()


def test_public_admit_always_refuses(monkeypatch):
    entry = Mock(side_effect=AssertionError("fixture path reached"))
    monkeypatch.setattr(adapter, "_bootstrap_fixture", entry)
    with pytest.raises(adapter.ProductBootstrapError) as error:
        adapter.admit()
    assert str(error.value) == "V1 bootstrap refused"
    assert error.value.__cause__ is error.value.__context__ is None
    entry.assert_not_called()
