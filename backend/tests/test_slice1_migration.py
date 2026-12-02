"""Exercise the actual guarded revision with prior state and refusal."""

from uuid import uuid4

import pytest
from alembic.runtime.migration import MigrationContext
from sqlalchemy import inspect, text
from sqlalchemy.exc import DBAPIError

from tests.slice1_migration import migrate_slice1


def test_empty_round_trip_preserves_prior_audit_row(identity_db, owner_graph):
    user, workspace, _ = owner_graph
    connection = identity_db.connection()
    migrate_slice1(connection)
    audit_id = uuid4()
    connection.execute(
        text(
            "INSERT INTO audit_records (id, workspace_id, action, content, subject_user_id)"
            " VALUES (:id, :workspace, 'fixture.old', '{}', :user)"
        ),
        {"id": audit_id, "workspace": workspace.id, "user": user.id},
    )
    query = text("SELECT * FROM audit_records WHERE id=:id")
    old = dict(connection.execute(query, {"id": audit_id}).mappings().one())
    migrate_slice1(connection, upgrade=True)
    assert dict(connection.execute(query, {"id": audit_id}).mappings().one()) == (
        old | {"subject_context_package_id": None}
    )
    migrate_slice1(connection)
    assert dict(connection.execute(query, {"id": audit_id}).mappings().one()) == old
    migrate_slice1(connection, upgrade=True)


def test_upgrade_refuses_nonempty_foundation(identity_db, owner_graph):
    _, workspace, _ = owner_graph
    connection = identity_db.connection()
    migrate_slice1(connection)
    rid = uuid4()
    connection.execute(
        text("INSERT INTO runtime_sessions (id, workspace_id) VALUES (:id, :workspace)"),
        {"id": rid, "workspace": workspace.id},
    )
    with pytest.raises(DBAPIError, match="requires empty RuntimeSession"):
        with connection.begin_nested():
            migrate_slice1(connection, upgrade=True)
    assert MigrationContext.configure(connection).get_current_heads() == ("wp23_01",)
    assert connection.execute(text("SELECT id FROM runtime_sessions")).scalar_one() == rid
    assert "phase" not in {
        col["name"] for col in inspect(connection).get_columns("runtime_sessions")
    }


@pytest.mark.parametrize("occupied", ["catalog", "package_path"])
def test_downgrade_refuses_nonempty_slice(identity_db, owner_graph, occupied):
    user, workspace, _ = owner_graph
    connection = identity_db.connection()
    row = uuid4()
    if occupied == "catalog":
        connection.execute(
            text(
                "INSERT INTO providers (id, key, kind) VALUES (:id, 'fixture', 'synthetic_no_call')"
            ),
            {"id": row},
        )
        table = "providers"
    else:
        connection.execute(
            text(
                "INSERT INTO audit_records (id, workspace_id, action, content,"
                " subject_context_package_id)"
                " VALUES (:id, :ws, 'context_package.created', '{}', :pkg)"
            ),
            {"id": row, "ws": workspace.id, "pkg": user.id},
        )
        table = "audit_records"
    with pytest.raises(DBAPIError, match="would discard slice state"):
        with connection.begin_nested():
            migrate_slice1(connection)
    assert MigrationContext.configure(connection).get_current_heads() == ("wp25_01",)
    assert (
        connection.execute(text(f"SELECT id FROM {table} WHERE id=:id"), {"id": row}).scalar_one()
        == row
    )
