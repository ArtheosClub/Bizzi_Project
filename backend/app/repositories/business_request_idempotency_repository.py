"""Workspace-bound persistence for the two intake fact operations."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.actor_context import ActorContext
from app.core.preproduction_guard import require_session
from app.models.business_request_idempotency import BusinessRequestIdempotency
from app.models.enterprise_object import EnterpriseObject
from app.models.task import Task


def _linked(session: Session, workspace_id: UUID, task_id: UUID, object_id: UUID) -> bool:
    return session.scalar(
        select(Task.id)
        .join(EnterpriseObject, EnterpriseObject.id == Task.source_object_id)
        .where(
            Task.id == task_id,
            Task.workspace_id == workspace_id,
            EnterpriseObject.id == object_id,
            EnterpriseObject.workspace_id == workspace_id,
            EnterpriseObject.type == "business_request",
        )
    ) is not None


def find(
    session: Session, actor: ActorContext, request_key: str
) -> tuple[BusinessRequestIdempotency, bool] | None:
    require_session(session)
    fact = session.scalar(
        select(BusinessRequestIdempotency).where(
            BusinessRequestIdempotency.workspace_id == actor.workspace_id,
            BusinessRequestIdempotency.requester_id == actor.actor_id,
            BusinessRequestIdempotency.request_key == request_key,
        )
    )
    if fact is None:
        return None
    return fact, _linked(session, actor.workspace_id, fact.task_id, fact.enterprise_object_id)


def insert(
    session: Session, actor: ActorContext, *, request_key: str, material_sha256: str,
    task_id: UUID, enterprise_object_id: UUID,
) -> None:
    require_session(session)
    if not _linked(session, actor.workspace_id, task_id, enterprise_object_id):
        raise ValueError("Invalid intake linkage")
    session.add(
        BusinessRequestIdempotency(
            workspace_id=actor.workspace_id, requester_id=actor.actor_id,
            membership_id=actor.membership_id, request_key=request_key,
            material_sha256=material_sha256, task_id=task_id,
            enterprise_object_id=enterprise_object_id,
        )
    )
    session.flush()
