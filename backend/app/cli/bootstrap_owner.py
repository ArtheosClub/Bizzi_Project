"""Authenticated Owner bootstrap wrapper for the admitted synthetic pytest venue."""

from sqlalchemy.engine import Connection
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

from app.core.authentication import TokenVerifier, authenticate
from app.core.config import Settings
from app.core.errors import UnauthenticatedError
from app.core.preproduction_guard import require_session
from app.core.supabase_verifier import SupabaseTokenVerifier
from app.models import AuditRecord, User, Workspace, WorkspaceMembership
from app.services.bootstrap_service import (
    BootstrapAlreadyExists,
    BootstrapBindingRefused,
    BootstrapResult,
    BootstrapService,
)


class BootstrapExpectedIdentityMismatch(ValueError):
    """The operator's expected identity does not match the verified identity."""


class BootstrapTransactionRefused(ValueError):
    """The session cannot own a fresh bootstrap transaction."""


class BootstrapTransactionFailed(RuntimeError):
    """Bootstrap rolled back due to an unexpected database failure."""


def bootstrap_owner(
    db: Session,
    *,
    token: str | None,
    workspace_name: str,
    expected_issuer: str | None = None,
    expected_subject: str | None = None,
    settings: Settings | None = None,
    verifier: TokenVerifier | None = None,
) -> BootstrapResult:
    require_session(db)
    bind = db.get_bind()
    # Only the existing externally rolled-back fixtures use the injected test double.
    legacy = verifier is not None and isinstance(bind, Connection) and bind.in_transaction()
    if settings is None:
        if verifier is None or not legacy:
            raise UnauthenticatedError()
        selected: TokenVerifier = verifier
    else:
        if verifier is not None:
            raise UnauthenticatedError()
        selected = SupabaseTokenVerifier(settings)
    if db.in_transaction() or db.new or db.dirty or db.deleted:
        raise BootstrapTransactionRefused("bootstrap requires a fresh session transaction")
    if isinstance(bind, Connection) and not legacy:
        raise BootstrapTransactionRefused("bootstrap requires its own database transaction")
    if any(db.get_bind(mapper=model) is not bind
           for model in (User, Workspace, WorkspaceMembership, AuditRecord)):
        raise BootstrapTransactionRefused("bootstrap requires one database binding")

    identity = authenticate(token, selected)
    if (
        not expected_issuer
        or not expected_subject
        or identity.issuer != expected_issuer
        or identity.subject != expected_subject
    ):
        raise BootstrapExpectedIdentityMismatch("bootstrap expected identity does not match")

    try:
        with db.begin():
            if not legacy:
                db.connection(execution_options={"isolation_level": "READ COMMITTED"})
            result = BootstrapService.create_owner(
                db, identity=identity, workspace_name=workspace_name
            )
    except IntegrityError as exc:
        constraint = getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
        if constraint == "uq_audit_bootstrap_action":
            raise BootstrapAlreadyExists("Owner bootstrap already exists") from None
        if constraint == "uq_users_auth_issuer_auth_subject":
            raise BootstrapBindingRefused("bootstrap identity is already bound") from None
        raise BootstrapTransactionFailed("Owner bootstrap transaction failed") from None
    except DBAPIError:
        raise BootstrapTransactionFailed("Owner bootstrap transaction failed") from None
    return result
