"""Pending Workspace creation for the single Owner bootstrap only."""

from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.preproduction_guard import require_session
from app.models.workspace import Workspace


def create_for_bootstrap(db: Session, *, name: str, owner_id: UUID) -> Workspace:
    obj = Workspace(id=uuid4(), name=name, owner_id=owner_id)
    db.add(obj)
    return obj


def lock_for_runtime_configuration(db: Session, workspace_id: UUID) -> bool:
    """Shared predicate mutex for the approved A-19 and A-24 writers."""
    require_session(db)
    return db.scalar(
        select(Workspace.id).where(Workspace.id == workspace_id).with_for_update(key_share=True)
    ) is not None
