"""Operation-specific connection factory and destination check for closed V1."""

from typing import NoReturn

from sqlalchemy import URL, Connection, Engine, NullPool, create_engine, text
from sqlalchemy.exc import SQLAlchemyError

from app.core.errors import AppError
from app.v1_product_policy import DatabaseDestination, DatabaseRoles, V1ProductManifest

_CONNECTION_CHECK = text(
    "SELECT current_database(), current_user, pg_catalog.host(pg_catalog.inet_server_addr()), "
    "pg_catalog.inet_server_port(), pg_catalog.pg_is_in_recovery(), "
    "(SELECT system_identifier::text FROM pg_catalog.pg_control_system()), "
    "pg_catalog.current_setting('application_name'), pg_catalog.pg_backend_pid()"
)


class ProductConnectionError(AppError):
    def __init__(self) -> None:
        super().__init__("Unexpected server error.")


def _operation_role(roles: DatabaseRoles, operation: str) -> str:
    return {"task_list": roles.task_list, "bootstrap": roles.bootstrap,
            "recovery": roles.recovery}[operation]


def create_task_list_engine(manifest: V1ProductManifest, credential: bytes) -> Engine:
    return create_operation_engine(manifest, credential, "task_list")


_OPERATIONS = ("task_list", "bootstrap", "recovery")


def create_operation_engine(
    manifest: V1ProductManifest, credential: bytes, operation: str,
) -> Engine:
    if type(operation) is not str or operation not in _OPERATIONS:
        _refuse()
    if (
        type(manifest) is not V1ProductManifest
        or type(manifest.database) is not DatabaseDestination
        or type(manifest.database_roles) is not DatabaseRoles
        or type(credential) is not bytes
        or not 1 <= len(credential) <= 4096
        or any(byte < 0x21 or byte > 0x7E for byte in credential)
    ):
        _refuse()

    destination = manifest.database
    role = _operation_role(manifest.database_roles, operation)
    if (
        destination.driver != "postgresql+psycopg"
        or destination.address not in ("127.0.0.1", "::1")
        or type(destination.port) is not int
        or not 1 <= destination.port <= 65535
        or type(destination.name) is not str
        or not destination.name
        or destination.name == "bizzi_test"
        or type(role) is not str
        or not role
        or role == "bizzi"
    ):
        _refuse()

    try:
        return create_engine(
            URL.create(
                "postgresql+psycopg",
                username=role,
                password=credential.decode("ascii"),
                host=destination.address,
                port=destination.port,
                database=destination.name,
            ),
            hide_parameters=True,
            poolclass=NullPool,
            connect_args={"application_name": f"bizzi_v1_{operation}", "connect_timeout": 5},
        )
    except SQLAlchemyError:
        pass
    _refuse()


def _refuse() -> NoReturn:
    try:
        raise ProductConnectionError() from None
    except ProductConnectionError as refusal:
        refusal.__context__ = None
        raise


def check_connection(
    connection: Connection, manifest: object, operation: str = "task_list",
) -> None:
    """Check Q0 inside the caller's already-configured transaction."""
    if type(operation) is not str or operation not in _OPERATIONS:
        _refuse()
    if (
        type(manifest) is not V1ProductManifest
        or type(manifest.database) is not DatabaseDestination
        or type(manifest.database_roles) is not DatabaseRoles
        or manifest.database.name == "bizzi_test"
    ):
        _refuse()
    try:
        row = tuple(connection.execute(_CONNECTION_CHECK).one())
        if tuple(map(type, row)) != (str, str, str, int, bool, str, str, int):
            _refuse()
        driver = connection.connection.driver_connection
        if driver is None:
            _refuse()
        pid = driver.info.backend_pid
        app_name = f"bizzi_v1_{operation}"
        database = manifest.database
        expected = (
            database.name, _operation_role(manifest.database_roles, operation), database.address,
            database.port, False, database.server_id, app_name, pid,
        )
        if (
            type(pid) is int and pid > 0 and row == expected
            and driver.info.parameter_status("application_name") == app_name
            and _bound(connection, database, operation, pid)
        ):
            return
    except Exception:
        pass
    _refuse()


# Neither source is wired in repository builds. Only isolated doubles supply evidence.
# Instance includes postmaster start identity, not merely a reusable process number.
type _Binding = tuple[str, str, str, str, str, int]  # server, volume, instance, op, generation, PID


def _current_grant(connection: Connection) -> _Binding | None:
    return None


def _controller_observation(connection: Connection) -> _Binding | None:
    return None


def _bound(connection: Connection, db: DatabaseDestination, operation: str, pid: int) -> bool:
    grant = _current_grant(connection)
    observed = _controller_observation(connection)
    for proof in (grant, observed):
        if (
            type(proof) is not tuple or len(proof) != 6
            or any(type(s) is not str or not s for s in proof[:5])
            or type(proof[5]) is not int or proof[5] != pid
            or proof[:2] != (db.server_id, db.volume_id) or proof[3] != operation
        ):
            return False
    return grant == observed
