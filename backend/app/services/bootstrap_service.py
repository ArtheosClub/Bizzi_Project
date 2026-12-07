"""Owner-only synthetic bootstrap; record 4b and record-5 amendment 1.

No subject IDs accepted. CLI invocation is not admitted outside pytest.
Caller owns the transaction; failures must propagate to its rollback boundary.
Bootstrap RuntimeEvent is retained under the sixth bounded deferral.
"""

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.core.authentication import VerifiedIdentity
from app.core.preproduction_guard import require_session
from app.models.audit_record import AuditRecord
from app.repositories import user_repository, workspace_membership_repository, workspace_repository
from app.services.audit_actions import BOOTSTRAP_ACTIONS
from app.services.audit_service import AuditService


@dataclass(frozen=True, slots=True)
class BootstrapResult:
    user_id: UUID
    workspace_id: UUID
    membership_id: UUID


class BootstrapAlreadyExists(ValueError):
    """A Record 4b audit already consumed the database's bootstrap."""


class BootstrapBindingRefused(ValueError):
    """An existing identity cannot become a subject of this bootstrap."""


class BootstrapUnavailable(ValueError):
    """Serialization could not be acquired within the bootstrap lock deadline."""


def _lock_bootstrap(db: Session) -> None:
    previous = db.scalar(text("SHOW lock_timeout"))
    db.execute(text("SET LOCAL lock_timeout = '2s'"))
    try:
        db.execute(text("SELECT pg_advisory_xact_lock(424242, 1)"))
    except DBAPIError as exc:
        if getattr(exc.orig, "sqlstate", None) == "55P03":
            raise BootstrapUnavailable("Owner bootstrap is busy") from None
        raise
    db.execute(text("SELECT set_config('lock_timeout', :previous, true)"), {"previous": previous})


class BootstrapService:
    @staticmethod
    def create_owner(
        db: Session, *, identity: VerifiedIdentity, workspace_name: str
    ) -> BootstrapResult:
        if (
            not isinstance(identity, VerifiedIdentity)
            or not identity.issuer
            or not identity.subject
            or not isinstance(workspace_name, str)
            or not workspace_name.strip()
            or len(workspace_name) > 255
        ):
            raise ValueError("bootstrap identity and Workspace name required")
        if not db.in_transaction():
            raise ValueError("bootstrap requires a caller-owned transaction")
        require_session(db)
        with db.no_autoflush:
            _lock_bootstrap(db)
            if (
                db.scalar(
                    select(AuditRecord.id).where(AuditRecord.action.in_(BOOTSTRAP_ACTIONS)).limit(1)
                )
                is not None
            ):
                raise BootstrapAlreadyExists("Owner bootstrap already exists")
            existing = user_repository.get_by_auth_identity(db, identity.issuer, identity.subject)
            if existing is not None:
                raise BootstrapBindingRefused("bootstrap identity is already bound")
            user = user_repository.create_for_bootstrap(
                db, issuer=identity.issuer, subject=identity.subject
            )
            workspace = workspace_repository.create_for_bootstrap(
                db, name=workspace_name, owner_id=user.id
            )
            membership = workspace_membership_repository.create_for_bootstrap(
                db, user_id=user.id, workspace_id=workspace.id
            )
            AuditService.record_bootstrap(db, user=user, workspace=workspace, membership=membership)
        return BootstrapResult(user.id, workspace.id, membership.id)
