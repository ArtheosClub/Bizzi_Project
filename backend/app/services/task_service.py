"""WP15 prospective record-5 Stage 3: CREATE TASK ONLY, synthetic local scope.

A-13 remains unapproved; preservation of the earlier candidate is not authority.
RuntimeEvent emission is deferred by Owner record 4, not waived. All bounded
D07 deferrals expire before the first real user or authoritative use.

Create verifies persisted actor/membership/Workspace facts and carries trusted
ActorContext to AuditService. Caller owns the transaction and must roll back on
mutation/audit failure; no expected-version, idempotency or full history claim.
A-20 admits R9 creation only for the fresh source in the bounded WP23 intake.

Amendment 4 removes excluded archive/unarchive and repository read/list APIs.
No API or production exposure is introduced; A-13 remains unapproved.
"""

import uuid

from sqlalchemy.orm import Session

from app.core.actor_context import ActorContext
from app.models.task import PHASE_ACTIVE, Task
from app.repositories import task_repository
from app.services.audit_actions import TASK_CREATED
from app.services.audit_service import AuditService, validate_actor
from app.services.enterprise_object_service import FreshBusinessRequest
from app.services.event_service import EventService


class TaskService:
    """Prospectively authorised create-only surface; amendment 4 removes excluded APIs."""

    @staticmethod
    def create(
        session: Session,
        *,
        workspace_id: uuid.UUID,
        source_object_id: uuid.UUID | None = None,
        actor_context: ActorContext | None = None,
    ) -> uuid.UUID:
        """Create active, flush for audit identity, and return only that identity."""
        if source_object_id is not None:
            raise ValueError("source_object_id creation requires separately approved R9 authority")
        validate_actor(session, actor_context, workspace_id)
        return _create(session, workspace_id, actor_context, None)

    @staticmethod
    def create_for_intake(
        session: Session, *, actor_context: ActorContext, source: FreshBusinessRequest
    ) -> uuid.UUID:
        workspace_id = actor_context.workspace_id
        validate_actor(session, actor_context, workspace_id)
        if type(source) is not FreshBusinessRequest:
            raise ValueError("Intake creation proof is required")
        source_id = source.claim(session, actor_context)
        return _create(session, workspace_id, actor_context, source_id)


def _create(
    session: Session,
    workspace_id: uuid.UUID,
    actor_context: ActorContext | None,
    source_id: uuid.UUID | None,
) -> uuid.UUID:
    obj = Task(workspace_id=workspace_id, phase=PHASE_ACTIVE, source_object_id=source_id)
    task_repository.add(session, obj)
    changes: dict[str, list[str | None]] = {
        "workspace_id": [None, str(obj.workspace_id)],
        "phase": [None, obj.phase],
    }
    if obj.source_object_id is not None:
        changes["source_object_id"] = [None, str(obj.source_object_id)]
    AuditService.record(
        session,
        subject=obj,
        action=TASK_CREATED,
        content=changes,
        expected_workspace_id=workspace_id,
        actor_context=actor_context,
    )
    EventService.record(
        session,
        event_type="task.created",
        subject=obj,
        task=obj,
        workspace_id=workspace_id,
    )
    return obj.id
