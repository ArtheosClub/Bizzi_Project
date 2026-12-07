from uuid import uuid4

import pytest
from alembic.runtime.migration import MigrationContext
from sqlalchemy import inspect, text
from sqlalchemy.exc import DBAPIError, IntegrityError

from tests.slice1_migration import migrate_d2_1, migrate_d2_2


def _provider(connection, kind="synthetic_no_call"):
    value = uuid4()
    connection.execute(
        text("INSERT INTO providers (id, key, kind) VALUES (:id, :key, :kind)"),
        {"id": value, "key": str(value), "kind": kind},
    )
    return value


def _model(connection, provider, release="r1"):
    connection.execute(
        text(
            "INSERT INTO models (id, provider_id, key, release) "
            "VALUES (:id, :provider, 'm', :release)"
        ),
        {"id": uuid4(), "provider": provider, "release": release},
    )


def _configure(connection, workspace, provider, kind, reference=None):
    connection.execute(
        text(
            "INSERT INTO workspace_provider_configurations "
            "(id, workspace_id, provider_id, provider_kind, enabled, credentials_reference) "
            "VALUES (:id, :workspace, :provider, :kind, true, :reference)"
        ),
        {
            "id": uuid4(),
            "workspace": workspace,
            "provider": provider,
            "kind": kind,
            "reference": reference,
        },
    )


def test_upgrade_preserves_legacy_rows_and_clean_downgrade(identity_db, owner_graph):
    connection = identity_db.connection()
    migrate_d2_2(connection)
    _, workspace, _ = owner_graph
    migrate_d2_1(connection)
    provider = _provider(connection)
    _model(connection, provider)
    id_ = uuid4()
    connection.execute(
        text(
            "INSERT INTO workspace_provider_configurations (id, workspace_id, provider_id, enabled)"
            " VALUES (:id, :workspace, :provider, true)"
        ),
        {"id": id_, "workspace": workspace.id, "provider": provider},
    )
    previous = (
        connection.execute(
            text("SELECT * FROM workspace_provider_configurations WHERE id=:id"), {"id": id_}
        )
        .mappings()
        .one()
    )
    migrate_d2_1(connection, upgrade=True)
    observed = (
        connection.execute(
            text("SELECT * FROM workspace_provider_configurations WHERE id=:id"), {"id": id_}
        )
        .mappings()
        .one()
    )
    assert dict(observed) == dict(previous) | {"provider_kind": "synthetic_no_call"}
    assert {"spend_months", "spend_reservations"} <= set(inspect(connection).get_table_names())
    migrate_d2_1(connection)
    assert (
        connection.execute(
            text("SELECT * FROM workspace_provider_configurations WHERE id=:id"), {"id": id_}
        )
        .mappings()
        .one()
        == previous
    )


@pytest.mark.parametrize("release", ["r1", " \t"])
def test_upgrade_refuses_legacy_conflict_without_ddl(identity_db, release):
    connection = identity_db.connection()
    migrate_d2_2(connection)
    migrate_d2_1(connection)
    provider = _provider(connection)
    _model(connection, provider)
    _model(connection, provider, release)
    with pytest.raises(DBAPIError, match="catalog upgrade preflight refused"):
        with connection.begin_nested():
            migrate_d2_1(connection, upgrade=True)
    assert MigrationContext.configure(connection).get_current_heads() == ("wp29_01",)
    assert connection.execute(text("SELECT count(*) FROM models")).scalar_one() == 2
    assert "spend_months" not in inspect(connection).get_table_names()


def test_catalog_compound_identity_and_reference_rules(identity_db, owner_graph):
    connection = identity_db.connection()
    migrate_d2_2(connection)
    _, workspace, _ = owner_graph
    synthetic = _provider(connection)
    real = _provider(connection, "openai_responses")
    _model(connection, synthetic)
    _model(connection, synthetic, "r2")
    _model(connection, real)
    _configure(connection, workspace.id, synthetic, "synthetic_no_call")
    _configure(connection, workspace.id, real, "openai_responses", "secretref:fixture_1")
    for provider, kind, ref in [
        (synthetic, "synthetic_deterministic", None),
        (synthetic, "synthetic_no_call", "secretref:fixture"),
        (real, "openai_responses", "secretref:INVALID"),
        (real, "openai_responses", "secretref:fixture\n"),
    ]:
        with pytest.raises(IntegrityError), connection.begin_nested():
            _configure(connection, workspace.id, provider, kind, ref)
    with pytest.raises(IntegrityError), connection.begin_nested():
        connection.execute(
            text("UPDATE providers SET kind='synthetic_deterministic' WHERE id=:id"),
            {"id": synthetic},
        )
    with pytest.raises(IntegrityError), connection.begin_nested():
        _model(connection, synthetic)
    with pytest.raises(IntegrityError), connection.begin_nested():
        _model(connection, synthetic, " \t")
    before = connection.execute(text("SELECT * FROM providers ORDER BY id")).all()
    with pytest.raises(DBAPIError, match="downgrade would discard"):
        with connection.begin_nested():
            migrate_d2_1(connection)
    assert MigrationContext.configure(connection).get_current_heads() == ("wp30_01",)
    assert connection.execute(text("SELECT * FROM providers ORDER BY id")).all() == before


def test_catalog_downgrade_refuses_ledger_before_ddl(identity_db):
    connection = identity_db.connection()
    migrate_d2_2(connection)
    connection.execute(
        text(
            "INSERT INTO spend_months (scope_key, month_utc, cap_micro_usd) "
            "VALUES ('mvp_p1', DATE '2030-01-01', 20000000)"
        )
    )
    with pytest.raises(DBAPIError, match="downgrade would discard"):
        with connection.begin_nested():
            migrate_d2_1(connection)
    assert MigrationContext.configure(connection).get_current_heads() == ("wp30_01",)
    assert connection.execute(text("SELECT count(*) FROM spend_months")).scalar_one() == 1
