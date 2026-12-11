"""Closed read-only Owner bootstrap recovery for one synthetic snapshot."""

from dataclasses import dataclass
from typing import Literal, NoReturn
from uuid import UUID

from sqlalchemy import Connection, Engine, text

from app.core.authentication import TokenVerifier, authenticate
from app.core.errors import AppError
from app.services.audit_actions import (
    BOOTSTRAP_ACTIONS,
    MEMBERSHIP_BOOTSTRAP_CREATED,
    USER_BOOTSTRAP_CREATED,
    WORKSPACE_BOOTSTRAP_CREATED,
)
from app.v1_product_connection import check_connection

PRODUCT_SCHEMA = "public"

_SET_PATH = text(
    "SELECT pg_catalog.set_config('search_path', "
    "pg_catalog.format('%I, pg_temp', CAST(:schema AS text)), true)"
)
_SCOPE_STATE = text(
    "SELECT pg_catalog.current_schema(), pg_catalog.current_schemas(true), "
    "pg_catalog.pg_my_temp_schema()::bigint, pg_catalog.current_database(), current_user"
)
_READ_USERS = text("SELECT id, auth_issuer, auth_subject, deactivated_at FROM users LIMIT 2")
_READ_WORKSPACES = text("SELECT id, name, owner_id FROM workspaces LIMIT 2")
_READ_MEMBERSHIPS = text(
    "SELECT id, user_id, workspace_id, role FROM workspace_memberships LIMIT 2"
)
_READ_AUDITS = text(
    "SELECT action, workspace_id, actor_id, membership_id, subject_user_id, "
    "subject_workspace_id, subject_workspace_membership_id, content "
    "FROM audit_records WHERE action IN (:user_action, :workspace_action, :membership_action) "
    "LIMIT 4"
)
_ACTIONS = {
    "user_action": USER_BOOTSTRAP_CREATED,
    "workspace_action": WORKSPACE_BOOTSTRAP_CREATED,
    "membership_action": MEMBERSHIP_BOOTSTRAP_CREATED,
}
_Ids = tuple[UUID, UUID, UUID]


def _accept_fixture(engine: Engine, schema: str) -> bool:
    url = engine.url
    prefix = "v1boot_"
    suffix = schema.removeprefix(prefix)
    return (
        schema != PRODUCT_SCHEMA
        and schema.startswith(prefix)
        and len(suffix) == 32
        and all(char in "0123456789abcdef" for char in suffix)
        and url.drivername == "postgresql+psycopg"
        and url.host == "localhost"
        and url.port in (5432, 5433)
        and url.database == "bizzi_test"
        and url.username == "bizzi"
        and not url.query
    )


def _pin_schema(connection: Connection, schema: str) -> None:
    connection.execute(_SET_PATH, {"schema": schema})
    state = tuple(connection.execute(_SCOPE_STATE).one())
    if state != (schema, ["pg_catalog", schema], 0, "bizzi_test", "bizzi"):
        _refuse()


def _audit_expectations(
    ids: _Ids, workspace_name: str
) -> dict[str, tuple[tuple[UUID | None, UUID | None, UUID | None], dict[str, list[str | None]]]]:
    user, workspace, membership = ids
    return {
        USER_BOOTSTRAP_CREATED: ((user, None, None), {"id": [None, str(user)]}),
        WORKSPACE_BOOTSTRAP_CREATED: (
            (None, workspace, None),
            {"owner_id": [None, str(user)], "name": [None, workspace_name]},
        ),
        MEMBERSHIP_BOOTSTRAP_CREATED: (
            (None, None, membership),
            {
                "user_id": [None, str(user)],
                "workspace_id": [None, str(workspace)],
                "role": [None, "owner"],
            },
        ),
    }


def _read_graph(
    connection: Connection,
    issuer: str,
    subject: str,
    workspace_name: str,
) -> _Ids | None:
    users = connection.execute(_READ_USERS).all()
    workspaces = connection.execute(_READ_WORKSPACES).all()
    memberships = connection.execute(_READ_MEMBERSHIPS).all()
    if (len(users), len(workspaces), len(memberships)) != (1, 1, 1):
        return None

    user, workspace, membership = users[0], workspaces[0], memberships[0]
    if (
        (user.auth_issuer, user.auth_subject) != (issuer, subject)
        or user.deactivated_at is not None
        or workspace.name != workspace_name
        or workspace.owner_id != user.id
        or (membership.user_id, membership.workspace_id, membership.role)
        != (user.id, workspace.id, "owner")
    ):
        return None
    ids: _Ids = (user.id, workspace.id, membership.id)
    audits = connection.execute(_READ_AUDITS, _ACTIONS).all()
    if len(audits) != 3 or {audit.action for audit in audits} != BOOTSTRAP_ACTIONS:
        return None
    expected = _audit_expectations(ids, workspace_name)
    for audit in audits:
        subjects, content = expected[audit.action]
        if (
            audit.workspace_id != workspace.id
            or audit.actor_id is not None
            or audit.membership_id is not None
            or (
                audit.subject_user_id,
                audit.subject_workspace_id,
                audit.subject_workspace_membership_id,
            )
            != subjects
            or audit.content != content
        ):
            return None
    return ids


_BEGIN = text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")


@dataclass(frozen=True, slots=True)
class RecoveryResult:
    outcome: Literal["COMMITTED", "UNKNOWN"]
    subject_ids: _Ids | None = None


_UNKNOWN = RecoveryResult("UNKNOWN")


class ProductRecoveryError(AppError):
    def __init__(self) -> None:
        super().__init__("V1 recovery refused")


def _refuse() -> NoReturn:
    try:
        raise ProductRecoveryError() from None
    except ProductRecoveryError as refusal:
        refusal.__context__ = None
        raise


def admit() -> NoReturn:
    _refuse()


def _read_snapshot(
    connection: Connection,
    manifest: object,
    schema: str,
    issuer: str,
    subject: str,
    workspace_name: str,
) -> RecoveryResult:
    transaction = connection.begin()
    try:
        connection.execute(_BEGIN)
        _pin_schema(connection, schema)
        check_connection(connection, manifest, operation="recovery")
        ids = _read_graph(connection, issuer, subject, workspace_name)
    except Exception:
        transaction.rollback()
        raise
    except BaseException:
        try:
            transaction.rollback()
        except BaseException:
            pass
        raise
    transaction.rollback()
    return RecoveryResult("COMMITTED", ids) if ids is not None else _UNKNOWN


def _recover_fixture(
    engine: Engine,
    manifest: object,
    verifier: TokenVerifier,
    *,
    schema: str,
    token: str | None,
    expected_issuer: str,
    expected_subject: str,
    workspace_name: str,
) -> RecoveryResult:
    connection = None
    outcome = _UNKNOWN
    interrupted = False
    try:
        identity = authenticate(token, verifier)
        if (
            not expected_issuer
            or not expected_subject
            or (identity.issuer, identity.subject) != (expected_issuer, expected_subject)
            or not _accept_fixture(engine, schema)
        ):
            return _UNKNOWN
        connection = engine.connect()
        outcome = _read_snapshot(
            connection,
            manifest,
            schema,
            identity.issuer,
            identity.subject,
            workspace_name,
        )
    except Exception:
        pass
    except BaseException:
        interrupted = True
        raise
    finally:
        if connection is not None:
            try:
                connection.close()
            except Exception:
                outcome = _UNKNOWN
            except BaseException:
                if not interrupted:
                    raise
    return outcome
