"""Closed Owner bootstrap adapter with an isolated synthetic fixture path."""

import json
from dataclasses import dataclass
from typing import Literal, NoReturn, Protocol, cast
from uuid import UUID, uuid4

from sqlalchemy import Connection, Engine, text
from sqlalchemy.exc import DBAPIError, IntegrityError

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
    "subject_workspace_id, subject_workspace_membership_id, content, created_at "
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
    if len({audit.created_at for audit in audits}) != 1:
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


_BEGIN = text("SET TRANSACTION ISOLATION LEVEL READ COMMITTED")
_PREVIOUS_TIMEOUT = text("SHOW lock_timeout")
_SET_TIMEOUT = text("SET LOCAL lock_timeout = '2s'")
_ACQUIRE = text("SELECT pg_catalog.pg_advisory_xact_lock(424242, 1)")
_RESTORE_TIMEOUT = text("SELECT pg_catalog.set_config('lock_timeout', :previous, true)")
_PRIOR_AUDIT = text(
    "SELECT id FROM audit_records "
    "WHERE action IN (:user_action, :workspace_action, :membership_action) LIMIT 1"
)
_PRIOR_IDENTITY = text(
    "SELECT id FROM users WHERE auth_issuer = :issuer AND auth_subject = :subject LIMIT 1"
)
_INSERT_USER = text(
    "INSERT INTO users (id, auth_issuer, auth_subject) VALUES (:id, :issuer, :subject)"
)
_INSERT_WORKSPACE = text("INSERT INTO workspaces (id, owner_id, name) VALUES (:id, :owner, :name)")
_INSERT_MEMBERSHIP = text(
    "INSERT INTO workspace_memberships (id, user_id, workspace_id, role) "
    "VALUES (:id, :user, :workspace, 'owner')"
)
_INSERT_AUDITS = text(
    "INSERT INTO audit_records (id, workspace_id, action, actor_id, membership_id, "
    "subject_user_id, subject_workspace_id, subject_workspace_membership_id, content) "
    "VALUES (:id, :workspace, :action, NULL, NULL, :user_subject, :workspace_subject, "
    ":membership_subject, CAST(:content AS jsonb))"
)

_Reason = Literal["already_exists", "identity_bound", "busy", "refused"]


@dataclass(frozen=True, slots=True)
class BootstrapOutcome:
    outcome: Literal["COMMITTED", "REFUSED", "UNKNOWN"]
    ids: _Ids | None = None
    reason: _Reason | None = None


_UNKNOWN = BootstrapOutcome("UNKNOWN")
_REFUSED = BootstrapOutcome("REFUSED", reason="refused")


class ProductBootstrapError(AppError):
    def __init__(self) -> None:
        super().__init__("V1 bootstrap refused")


def _refuse() -> NoReturn:
    try:
        raise ProductBootstrapError() from None
    except ProductBootstrapError as refusal:
        refusal.__context__ = None
        raise


def admit() -> NoReturn:
    _refuse()


class _Abort(Exception):
    def __init__(self, reason: _Reason) -> None:
        self.reason = reason


class _Diagnostic(Protocol):
    constraint_name: str | None


class _DatabaseError(Protocol):
    sqlstate: str | None
    diag: _Diagnostic


def _lock(connection: Connection) -> None:
    previous = connection.execute(_PREVIOUS_TIMEOUT).scalar_one()
    connection.execute(_SET_TIMEOUT)
    try:
        connection.execute(_ACQUIRE)
    except DBAPIError as error:
        origin = cast(_DatabaseError, error.orig)
        if hasattr(origin, "sqlstate") and origin.sqlstate == "55P03":
            raise _Abort("busy") from None
        raise
    connection.execute(_RESTORE_TIMEOUT, {"previous": previous})


def _constraint_reason(error: IntegrityError) -> _Reason:
    origin = cast(_DatabaseError, error.orig)
    if hasattr(origin, "diag"):
        constraint = origin.diag.constraint_name
        if constraint == "uq_audit_bootstrap_action":
            return "already_exists"
        if constraint == "uq_users_auth_issuer_auth_subject":
            return "identity_bound"
    return "refused"


def _write_graph(
    connection: Connection,
    issuer: str,
    subject: str,
    workspace_name: str,
) -> _Ids:
    user, workspace, membership = ids = (uuid4(), uuid4(), uuid4())
    connection.execute(_INSERT_USER, {"id": user, "issuer": issuer, "subject": subject})
    connection.execute(_INSERT_WORKSPACE, {"id": workspace, "owner": user, "name": workspace_name})
    connection.execute(
        _INSERT_MEMBERSHIP,
        {"id": membership, "user": user, "workspace": workspace},
    )
    connection.execute(
        _INSERT_AUDITS,
        [
            {
                "id": uuid4(),
                "workspace": workspace,
                "action": action,
                "user_subject": subjects[0],
                "workspace_subject": subjects[1],
                "membership_subject": subjects[2],
                "content": json.dumps(content),
            }
            for action, (subjects, content) in _audit_expectations(ids, workspace_name).items()
        ],
    )
    return ids


def _bootstrap_transaction(
    connection: Connection,
    manifest: object,
    schema: str,
    issuer: str,
    subject: str,
    workspace_name: str,
) -> BootstrapOutcome:
    transaction = connection.begin()
    try:
        connection.execute(_BEGIN)
        _pin_schema(connection, schema)
        check_connection(connection, manifest, operation="bootstrap")
        _lock(connection)
        if connection.execute(_PRIOR_AUDIT, _ACTIONS).scalar_one_or_none() is not None:
            raise _Abort("already_exists")
        if (
            connection.execute(
                _PRIOR_IDENTITY,
                {"issuer": issuer, "subject": subject},
            ).scalar_one_or_none()
            is not None
        ):
            raise _Abort("identity_bound")
        ids = _write_graph(connection, issuer, subject, workspace_name)
        if _read_graph(connection, issuer, subject, workspace_name) != ids:
            _refuse()
    except Exception as error:
        reason: _Reason = "refused"
        if isinstance(error, _Abort):
            reason = error.reason
        elif isinstance(error, IntegrityError):
            reason = _constraint_reason(error)
        transaction.rollback()
        return BootstrapOutcome("REFUSED", reason=reason)
    except BaseException:
        try:
            transaction.rollback()
        except BaseException:
            pass
        raise

    transaction.commit()
    return BootstrapOutcome("COMMITTED", ids=ids)


def _bootstrap_fixture(
    engine: Engine,
    manifest: object,
    verifier: TokenVerifier,
    *,
    schema: str,
    token: str | None,
    expected_issuer: str,
    expected_subject: str,
    workspace_name: str,
) -> BootstrapOutcome:
    try:
        identity = authenticate(token, verifier)
        if (
            not expected_issuer
            or not expected_subject
            or (identity.issuer, identity.subject) != (expected_issuer, expected_subject)
            or not isinstance(workspace_name, str)
            or not workspace_name.strip()
            or len(workspace_name) > 255
            or not _accept_fixture(engine, schema)
        ):
            return _REFUSED
    except Exception:
        return _REFUSED

    connection = None
    outcome = _UNKNOWN
    interrupted = False
    try:
        connection = engine.connect()
        outcome = _bootstrap_transaction(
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
