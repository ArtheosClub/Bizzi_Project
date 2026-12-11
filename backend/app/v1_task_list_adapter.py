"""Read the Task list for the persisted Owner in one V1 snapshot."""

import base64
import json
import re
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import Connection, Engine, text
from sqlalchemy.exc import SQLAlchemyError

from app.core.actor_context import ActorContext
from app.core.authentication import TokenVerifier, authenticate
from app.core.authorization import AuthorizationService
from app.core.errors import AccessDeniedError
from app.schemas.task_journey import InvalidTaskPageToken, TaskListItem, TaskListPage
from app.v1_product_connection import ProductConnectionError, check_connection

_SET_TRANSACTION = text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
_READ_IDENTITY = text(
    "SELECT id, deactivated_at FROM public.users WHERE auth_issuer = :issuer "
    "AND auth_subject = :subject"
)
_READ_MEMBERSHIP = text(
    "SELECT m.id AS membership_id, m.user_id AS member_id, m.workspace_id, m.role, "
    "w.owner_id AS workspace_owner_id FROM public.workspace_memberships AS m "
    "JOIN public.workspaces AS w ON w.id = m.workspace_id WHERE m.user_id = :user_id LIMIT 2"
)
_FIRST_PAGE = text(
    "SELECT id, phase, created_at FROM public.tasks WHERE workspace_id = :workspace_id "
    "ORDER BY created_at DESC, id ASC LIMIT :limit_plus_one"
)
_NEXT_PAGE = text(
    "SELECT id, phase, created_at FROM public.tasks WHERE workspace_id = :workspace_id "
    "AND (created_at < :c OR (created_at = :c AND id > :i)) "
    "ORDER BY created_at DESC, id ASC LIMIT :limit_plus_one"
)


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError
        result[key] = value
    return result


def _page_token(workspace: UUID, created_at: datetime, task_id: UUID) -> str:
    stamp = created_at.astimezone(UTC).isoformat(timespec="microseconds").replace("+00:00", "Z")
    encoded = json.dumps(
        {"v": 1, "w": str(workspace), "c": stamp, "i": str(task_id)},
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return base64.urlsafe_b64encode(encoded).decode("ascii").rstrip("=")


def _page_position(token: str, workspace: UUID) -> tuple[datetime, UUID]:
    try:
        if len(token) > 512 or re.fullmatch(r"[A-Za-z0-9_-]+", token) is None:
            raise ValueError
        decoded = base64.b64decode(token + "=" * (-len(token) % 4), altchars=b"-_", validate=True)
        claims = json.loads(decoded.decode("utf-8"), object_pairs_hook=_unique_object)
        if (
            type(claims) is not dict or set(claims) != {"v", "w", "c", "i"}
            or type(claims["v"]) is not int or claims["v"] != 1
            or claims["w"] != str(workspace)
            or not isinstance(claims["c"], str) or not isinstance(claims["i"], str)
        ):
            raise ValueError
        stamp = datetime.fromisoformat(claims["c"])
        task_id = UUID(claims["i"])
        if stamp.tzinfo is None or token != _page_token(workspace, stamp, task_id):
            raise ValueError
        return stamp, task_id
    except (ValueError, RecursionError, OverflowError):
        raise InvalidTaskPageToken from None


def _authorize(
    connection: Connection, issuer: str, subject: str, request_id: str,
) -> ActorContext:
    users = connection.execute(_READ_IDENTITY, {"issuer": issuer, "subject": subject}).all()
    if len(users) != 1 or users[0].deactivated_at is not None:
        raise AccessDeniedError()
    user_id = users[0].id
    memberships = connection.execute(_READ_MEMBERSHIP, {"user_id": user_id}).all()
    if len(memberships) != 1:
        raise AccessDeniedError()
    membership = memberships[0]
    actor = ActorContext(user_id, membership.workspace_id, membership.membership_id, request_id)
    AuthorizationService().assert_task_list(
        actor,
        membership_id=membership.membership_id,
        member_id=membership.member_id,
        workspace_id=membership.workspace_id,
        workspace_owner_id=membership.workspace_owner_id,
        role=membership.role,
        resource_workspace_id=membership.workspace_id,
    )
    return actor


def _read_page(
    connection: Connection, workspace: UUID, page_size: int, page_token: str | None,
) -> TaskListPage:
    parameters: dict[str, object] = {"workspace_id": workspace, "limit_plus_one": page_size + 1}
    statement = _FIRST_PAGE
    if page_token is not None:
        created_at, task_id = _page_position(page_token, workspace)
        parameters.update(c=created_at, i=task_id)
        statement = _NEXT_PAGE
    rows = connection.execute(statement, parameters).all()
    items = [
        TaskListItem(id=row.id, phase=row.phase, created_at=row.created_at)
        for row in rows[:page_size]
    ]
    continuation = None
    if len(rows) > page_size:
        last = items[-1]
        continuation = _page_token(workspace, last.created_at, last.id)
    return TaskListPage(items=items, next_page_token=continuation)


def list_tasks(
    engine: Engine,
    manifest: object,
    verifier: TokenVerifier,
    *,
    token: str | None,
    request_id: str,
    page_size: int,
    page_token: str | None,
) -> TaskListPage:
    identity = authenticate(token, verifier)
    if not request_id or type(page_size) is not int or not 1 <= page_size <= 50:
        raise AccessDeniedError()
    try:
        with engine.connect() as connection, connection.begin():
            connection.execute(_SET_TRANSACTION)
            check_connection(connection, manifest)
            actor = _authorize(connection, identity.issuer, identity.subject, request_id)
            return _read_page(connection, actor.workspace_id, page_size, page_token)
    except (SQLAlchemyError, ProductConnectionError):
        pass
    try:
        raise ProductConnectionError() from None
    except ProductConnectionError as refusal:
        refusal.__context__ = None
        raise
