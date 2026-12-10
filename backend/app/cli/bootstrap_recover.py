"""Synthetic O1 read-back on a verified empty, exclusive one-invocation fixture."""

from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from sqlalchemy import Engine, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.authentication import VerifiedIdentity, authenticate
from app.core.config import Settings
from app.core.errors import UnauthenticatedError
from app.core.preproduction_guard import (
    POLICY_KEY,
    ExecutionPolicy,
    require_business_policy,
    require_engine,
    require_session,
)
from app.core.supabase_verifier import SupabaseTokenVerifier
from app.models import AuditRecord, User, Workspace, WorkspaceMembership
from app.services.audit_actions import (
    BOOTSTRAP_ACTIONS,
    MEMBERSHIP_BOOTSTRAP_CREATED,
    USER_BOOTSTRAP_CREATED,
    WORKSPACE_BOOTSTRAP_CREATED,
)


@dataclass(frozen=True, slots=True)
class RecoveryResult:
    outcome: Literal["COMMITTED", "UNKNOWN"]
    subject_ids: tuple[UUID, UUID, UUID] | None = None


_UNKNOWN = RecoveryResult("UNKNOWN")


def _read_graph(
    db: Session, identity: VerifiedIdentity, workspace_name: str
) -> RecoveryResult:
    users = db.scalars(select(User).limit(2)).all()
    workspaces = db.scalars(select(Workspace).limit(2)).all()
    memberships = db.scalars(select(WorkspaceMembership).limit(2)).all()
    if (len(users), len(workspaces), len(memberships)) != (1, 1, 1):
        return _UNKNOWN
    user, workspace, membership = users[0], workspaces[0], memberships[0]
    if (
        (user.auth_issuer, user.auth_subject) != (identity.issuer, identity.subject)
        or user.deactivated_at is not None
        or workspace.name != workspace_name
        or workspace.owner_id != user.id
        or (membership.user_id, membership.workspace_id, membership.role)
        != (user.id, workspace.id, "owner")
    ):
        return _UNKNOWN

    audits = db.scalars(
        select(AuditRecord).where(AuditRecord.action.in_(BOOTSTRAP_ACTIONS)).limit(4)
    ).all()
    if len(audits) != 3 or {audit.action for audit in audits} != BOOTSTRAP_ACTIONS:
        return _UNKNOWN

    expected = {
        USER_BOOTSTRAP_CREATED: ((user.id, None, None), {"id": [None, str(user.id)]}),
        WORKSPACE_BOOTSTRAP_CREATED: (
            (None, workspace.id, None),
            {"owner_id": [None, str(user.id)], "name": [None, workspace.name]},
        ),
        MEMBERSHIP_BOOTSTRAP_CREATED: (
            (None, None, membership.id),
            {
                "user_id": [None, str(user.id)],
                "workspace_id": [None, str(workspace.id)],
                "role": [None, membership.role],
            },
        ),
    }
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
            return _UNKNOWN
    return RecoveryResult("COMMITTED", (user.id, workspace.id, membership.id))


def recover_bootstrap(
    engine: Engine,
    policy: ExecutionPolicy,
    *,
    settings: Settings,
    token: str | None,
    expected_issuer: str,
    expected_subject: str,
    workspace_name: str,
) -> RecoveryResult:
    """Read the exact synthetic target with no attempt to infer rollback from absence."""
    selected = require_business_policy(policy)
    require_engine(engine, selected)
    try:
        identity = authenticate(token, SupabaseTokenVerifier(settings))
        if (identity.issuer, identity.subject) != (expected_issuer, expected_subject):
            return _UNKNOWN
        snapshot = engine.execution_options(isolation_level="REPEATABLE READ")
        with Session(bind=snapshot, info={POLICY_KEY: selected}) as db, db.begin():
            require_session(db)
            db.execute(text("SET TRANSACTION READ ONLY"))
            result = _read_graph(db, identity, workspace_name)
        return result
    except (UnauthenticatedError, SQLAlchemyError):
        return _UNKNOWN
