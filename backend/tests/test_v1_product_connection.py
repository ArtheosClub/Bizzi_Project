from dataclasses import replace
from unittest.mock import Mock

import pytest
from sqlalchemy import Engine, NullPool, text
from sqlalchemy.exc import SQLAlchemyError

from app import v1_product_connection as product
from tests.test_v1_product_policy import encode, fixture_data, parse_fixture


def fixture_manifest():
    return parse_fixture(encode(fixture_data()))


def assert_refusal(error):
    assert error.code == "internal_error"
    assert error.http_status == 500
    assert str(error) == "Unexpected server error."
    assert error.__cause__ is error.__context__ is None


def test_lazy_task_list_engine(monkeypatch):
    checkout = Mock(side_effect=AssertionError("unexpected checkout"))
    monkeypatch.setattr(Engine, "connect", checkout)
    manifest = fixture_manifest()
    credential = b"synthetic-only@+value"
    engine = product.create_task_list_engine(manifest, credential)
    try:
        assert engine.url.drivername == "postgresql+psycopg"
        assert engine.url.username == manifest.database_roles.task_list
        assert (engine.url.host, engine.url.port, engine.url.database) == (
            manifest.database.address, manifest.database.port, manifest.database.name,
        )
        assert engine.url.password == credential.decode()
        assert credential.decode() not in repr(engine.url)
        assert credential.decode() not in str(engine)
        assert not engine.echo
        assert engine.hide_parameters
        assert isinstance(engine.pool, NullPool)
        checkout.assert_not_called()
    finally:
        engine.dispose()


@pytest.mark.parametrize("credential", [b"", b"x" * 4097, b"x\n", b"a b", b"\xff", "fixture"])
def test_factory_refuses_inadmissible_custody_bytes(credential):
    with pytest.raises(product.ProductConnectionError) as error:
        product.create_task_list_engine(fixture_manifest(), credential)
    assert_refusal(error.value)


def test_refuse_synthetic_database_before_factory_or_probe():
    manifest = fixture_manifest()
    manifest = replace(manifest, database=replace(manifest.database, name="bizzi_test"))
    connection = Mock()
    for attempt in (lambda: product.create_task_list_engine(manifest, b"synthetic"),
                    lambda: product.check_connection(connection, manifest)):
        with pytest.raises(product.ProductConnectionError) as error:
            attempt()
        assert_refusal(error.value)
    connection.execute.assert_not_called()


def _probe_row(manifest):
    db = manifest.database
    return (db.name, manifest.database_roles.task_list, db.address, db.port, False, db.server_id,
            "bizzi_v1_task_list", 42)


def _observe(monkeypatch, manifest, operation="task_list"):
    connection = Mock()
    info = connection.connection.driver_connection.info
    info.backend_pid = 42
    info.parameter_status.return_value = f"bizzi_v1_{operation}"
    db = manifest.database
    proof = (db.server_id, db.volume_id, "instance", operation, "generation", 42)
    monkeypatch.setattr(product, "_current_grant", Mock(return_value=proof))
    monkeypatch.setattr(product, "_controller_observation", Mock(return_value=proof))
    return connection


def test_no_production_proof():
    manifest = fixture_manifest()
    connection = Mock()
    info = connection.connection.driver_connection.info
    info.backend_pid = 42
    info.parameter_status.return_value = "bizzi_v1_task_list"
    connection.execute.return_value.one.return_value = _probe_row(manifest)
    with pytest.raises(product.ProductConnectionError):
        product.check_connection(connection, manifest)


@pytest.mark.parametrize("index", range(6))
def test_controller_drift(monkeypatch, index):
    manifest = fixture_manifest()
    connection = _observe(monkeypatch, manifest)
    connection.execute.return_value.one.return_value = _probe_row(manifest)
    changed = list(product._current_grant.return_value)
    changed[index] = "changed" if index != 5 else 43
    product._controller_observation.return_value = tuple(changed)
    with pytest.raises(product.ProductConnectionError):
        product.check_connection(connection, manifest)


def test_probe_accepts_exact_typed_row(monkeypatch):
    manifest = fixture_manifest()
    connection = _observe(monkeypatch, manifest)
    connection.execute.return_value.one.return_value = _probe_row(manifest)
    product.check_connection(connection, manifest)
    connection.execute.assert_called_once_with(product._CONNECTION_CHECK)


@pytest.mark.parametrize(("column", "unexpected"), [
    (0, "other_db"), (1, "other_role"), (2, "::1"), (3, 0), (4, True),
    (4, 0), (5, "other_instance"), (5, None), (6, "wrong"), (7, True), (7, 0), (7, 43),
])
def test_probe_refuses_mismatch(column, unexpected, monkeypatch):
    manifest = fixture_manifest()
    connection = _observe(monkeypatch, manifest)
    row = list(_probe_row(manifest))
    row[column] = unexpected
    connection.execute.return_value.one.return_value = row
    with pytest.raises(product.ProductConnectionError) as error:
        product.check_connection(connection, manifest)
    assert_refusal(error.value)


@pytest.mark.parametrize("failure", ["NoResultFound", "MultipleResultsFound", "SQLAlchemyError"])
def test_probe_refuses_cardinality_and_driver_errors(failure):
    from sqlalchemy import exc

    connection = Mock()
    connection.execute.return_value.one.side_effect = getattr(exc, failure)("synthetic diagnostic")
    with pytest.raises(product.ProductConnectionError) as error:
        product.check_connection(connection, fixture_manifest())
    assert_refusal(error.value)


def test_factory_discards_driver_diagnostics(monkeypatch):
    factory = Mock(side_effect=SQLAlchemyError("fixture value"))
    monkeypatch.setattr(product, "create_engine", factory)
    with pytest.raises(product.ProductConnectionError) as error:
        product.create_task_list_engine(fixture_manifest(), b"fixture")
    assert_refusal(error.value)


def test_synthetic_pg_probe_checks_real_shape_and_refuses_product_pin(identity_db):
    bind = identity_db.get_bind()
    manifest = fixture_manifest()
    observed = []

    class RecordingConnection:
        def execute(self, statement):
            result = connection.execute(statement).one()
            observed.append(tuple(result))
            return Mock(one=Mock(return_value=result))

    with bind.engine.connect() as connection, connection.begin():
        connection.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
        with pytest.raises(product.ProductConnectionError) as error:
            product.check_connection(RecordingConnection(), manifest)
        assert_refusal(error.value)
    (row,) = observed
    database, role, address, port, recovery, system_id, app_name, pid = row
    assert (database, role, recovery) == ("bizzi_test", "bizzi", False)
    assert address is not None and type(port) is int and system_id.isdecimal()


@pytest.mark.parametrize("operation", ["task_list", "bootstrap", "recovery"])
def test_operation_factory_and_q0_share_exact_role(operation, monkeypatch):
    manifest = fixture_manifest()
    checkout = Mock(side_effect=AssertionError("unexpected checkout"))
    monkeypatch.setattr(Engine, "connect", checkout)
    engine = product.create_operation_engine(manifest, b"synthetic-only", operation)
    try:
        role = {
            "task_list": manifest.database_roles.task_list,
            "bootstrap": manifest.database_roles.bootstrap,
            "recovery": manifest.database_roles.recovery,
        }[operation]
        assert engine.url.username == role
        assert engine.hide_parameters and isinstance(engine.pool, NullPool)
        fake = Mock()
        monkeypatch.setattr(product, "create_engine", fake)
        product.create_operation_engine(manifest, b"synthetic-only", operation)
        assert fake.call_args.kwargs["connect_args"] == {
            "application_name": f"bizzi_v1_{operation}",
            "connect_timeout": 5,
        }
        connection = _observe(monkeypatch, manifest, operation)
        row = list(_probe_row(manifest))
        row[1] = role
        row[6] = f"bizzi_v1_{operation}"
        connection.execute.return_value.one.return_value = row
        product.check_connection(connection, manifest, operation=operation)
        row[1] = "wrong_operation_role"
        with pytest.raises(product.ProductConnectionError) as error:
            product.check_connection(connection, manifest, operation=operation)
        assert_refusal(error.value)
        checkout.assert_not_called()
    finally:
        engine.dispose()


class _OperationString(str):
    pass


@pytest.mark.parametrize(
    "operation", ["unknown", "Bootstrap", None, False, [], _OperationString("task_list")]
)
def test_invalid_operation_refuses_before_factory_or_probe(operation, monkeypatch):
    manifest = fixture_manifest()
    factory = Mock()
    connection = Mock()
    monkeypatch.setattr(product, "create_engine", factory)
    with pytest.raises(product.ProductConnectionError) as error:
        product.create_operation_engine(manifest, b"synthetic-only", operation)
    assert_refusal(error.value)
    with pytest.raises(product.ProductConnectionError) as error:
        product.check_connection(connection, manifest, operation=operation)
    assert_refusal(error.value)
    factory.assert_not_called()
    connection.execute.assert_not_called()
