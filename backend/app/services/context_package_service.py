"""S2 package mutation, called only inside the S6 transaction."""

from uuid import UUID

from sqlalchemy.orm import Session

from app.core.actor_context import ActorContext
from app.core.errors import AccessDeniedError
from app.models.context_package import CONTEXT_FORMAT, ContextPackage
from app.repositories.context_package_repository import add
from app.services.audit_actions import CONTEXT_PACKAGE_CREATED
from app.services.audit_service import AuditService, validate_actor
from app.services.context_source_reader import ContextSource


def create_package(
    session: Session,
    actor: ActorContext,
    source: ContextSource,
    content: dict[str, object],
    present: tuple[str, ...],
) -> UUID:
    try:
        # S4b is checked for this mutation independently of the start grant.
        validate_actor(session, actor, actor.workspace_id)
    except ValueError as exc:
        raise AccessDeniedError() from exc
    package = ContextPackage(
        workspace_id=actor.workspace_id,
        task_id=source.task_id,
        source_id=source.source_id,
        format_version=CONTEXT_FORMAT,
        content=content,
    )
    add(session, package)
    AuditService.record(
        session,
        subject=package,
        action=CONTEXT_PACKAGE_CREATED,
        content={
            "task_id": [None, str(source.task_id)],
            "source_id": [None, str(source.source_id)],
            "present_fields": [None, list(present)],
        },
        expected_workspace_id=actor.workspace_id,
        actor_context=actor,
    )
    return package.id
