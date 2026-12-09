"""PostgreSQL proof of the reversible D2-2 schema before audited writes."""

from uuid import uuid4

import pytest
from alembic.runtime.migration import MigrationContext
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError

from tests.slice1_migration import migrate_d2_2, migrate_d2_4b


def _provider_and_config(connection, workspace_id):
    provider_id, config_id = uuid4(), uuid4()
    connection.execute(
        text("INSERT INTO providers (id,key,kind) VALUES (:id,:key,'synthetic_no_call')"),
        {"id": provider_id, "key": str(provider_id)},
    )
    _configure(connection, workspace_id, provider_id, config_id)
    return provider_id, config_id


def _configure(connection, workspace_id, provider_id, config_id):
    connection.execute(
        text(
            "INSERT INTO workspace_provider_configurations "
            "(id,workspace_id,provider_id,provider_kind,enabled) "
            "VALUES (:id,:workspace,:provider,'synthetic_no_call',true)"
        ),
        {"id": config_id, "workspace": workspace_id, "provider": provider_id},
    )


def _audit(connection, workspace_id, action, field, subject):
    connection.execute(
        text(
            f"INSERT INTO audit_records (id,workspace_id,action,content,{field}) "
            "VALUES (:id,:workspace,:action,'{}',:subject)"
        ),
        {"id": uuid4(), "workspace": workspace_id, "action": action, "subject": subject},
    )


def test_head_refuses_duplicate_workspace_provider_and_preserves_original(identity_db, owner_graph):
    connection = identity_db.connection()
    _, workspace, _ = owner_graph
    provider_id, config_id = _provider_and_config(connection, workspace.id)
    with (
        pytest.raises(
            IntegrityError, match="uq_workspace_provider_configurations_workspace_provider"
        ),
        connection.begin_nested(),
    ):
        _configure(connection, workspace.id, provider_id, uuid4())
    assert connection.execute(
        text(
            "SELECT id,enabled,credentials_reference FROM workspace_provider_configurations "
            "WHERE workspace_id=:workspace AND provider_id=:provider"
        ),
        {"workspace": workspace.id, "provider": provider_id},
    ).one() == (config_id, True, None)


def test_round_trip_preserves_previous_data(identity_db, owner_graph):
    connection = identity_db.connection()
    _, workspace, _ = owner_graph
    migrate_d2_4b(connection)
    migrate_d2_2(connection)
    _, config_id = _provider_and_config(connection, workspace.id)
    _audit(connection, workspace.id, "fixture.prior", "subject_workspace_id", workspace.id)
    old = (
        connection.execute(text("SELECT * FROM audit_records WHERE action='fixture.prior'"))
        .mappings()
        .one()
    )
    migrate_d2_2(connection, upgrade=True)
    migrate_d2_2(connection)
    assert (
        connection.execute(text("SELECT id FROM workspace_provider_configurations")).scalar_one()
        == config_id
    )
    assert (
        connection.execute(text("SELECT * FROM audit_records WHERE action='fixture.prior'"))
        .mappings()
        .one()
        == old
    )


@pytest.mark.parametrize("conflict", ["duplicate", "reserved_action"])
def test_upgrade_refuses_prior_conflict_before_schema_change(identity_db, owner_graph, conflict):
    connection = identity_db.connection()
    _, workspace, _ = owner_graph
    migrate_d2_4b(connection)
    migrate_d2_2(connection)
    provider_id, _ = _provider_and_config(connection, workspace.id)
    if conflict == "duplicate":
        _configure(connection, workspace.id, provider_id, uuid4())
    else:
        _audit(connection, workspace.id, "provider.created", "subject_workspace_id", workspace.id)
    with pytest.raises(RuntimeError, match="D2-2 upgrade refuses"), connection.begin_nested():
        migrate_d2_2(connection, upgrade=True)
    assert MigrationContext.configure(connection).get_current_heads() == ("wp30_01",)
    assert "subject_provider_id" not in {
        col["name"] for col in inspect(connection).get_columns("audit_records")
    }


def test_downgrade_refuses_audited_catalog_state(identity_db, owner_graph):
    connection = identity_db.connection()
    migrate_d2_4b(connection)
    _, workspace, _ = owner_graph
    provider_id, _ = _provider_and_config(connection, workspace.id)
    _audit(connection, workspace.id, "provider.created", "subject_provider_id", provider_id)
    with pytest.raises(RuntimeError, match="would discard"), connection.begin_nested():
        migrate_d2_2(connection)
    assert MigrationContext.configure(connection).get_current_heads() == ("wp30_02",)
    assert (
        connection.scalar(
            text("SELECT subject_provider_id FROM audit_records WHERE action='provider.created'")
        )
        == provider_id
    )


def test_head_refuses_duplicate_agent_binding(identity_db, owner_graph):
    from app.core.actor_context import ActorContext
    from app.services.agent_definition_service import create_agent_definition

    user, workspace, membership = owner_graph
    connection = identity_db.connection()
    provider_id, _ = _provider_and_config(connection, workspace.id)
    definition_id = create_agent_definition(
        identity_db,
        actor_context=ActorContext(user.id, workspace.id, membership.id, "catalog-test"),
    )
    model_id = uuid4()
    connection.execute(
        text("INSERT INTO models (id,provider_id,key,release) VALUES (:id,:p,'test','one')"),
        {"id": model_id, "p": provider_id},
    )
    statement = text(
        "INSERT INTO agent_configurations (id,workspace_id,agent_definition_id,model_id) "
        "VALUES (:id,:ws,:definition,:model)"
    )
    original_id = uuid4()
    params = {"id": original_id, "ws": workspace.id, "definition": definition_id, "model": model_id}
    connection.execute(statement, params)
    with (
        pytest.raises(IntegrityError, match="uq_agent_configurations_workspace_agent_definition"),
        connection.begin_nested(),
    ):
        connection.execute(statement, params | {"id": uuid4()})
    assert connection.scalar(text("SELECT id FROM agent_configurations")) == original_id
