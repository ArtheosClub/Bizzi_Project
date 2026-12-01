"""WP13/A-12: create, archive and unarchive in the caller's transaction.

RuntimeEvent emission is deferred by A-12. ADR-0005's post-commit obligation
is neither discharged nor reinterpreted: it passes to the work package that
delivers RuntimeEventService after ADW-07 defines event semantics.

Supersession is permitted by ADR-0009 but cannot be implemented until its
D09-typed relationship exists (D10 section 12). Stage 2 adds actor/membership
attribution and checks the persisted owner
membership before writes under the prospective record-5 scope. No API,
type/owner mutation or deletion is added. Workspace scoping alone is not
authorization; trusted context is confirmed against persisted facts.

The caller must roll back on mutation or audit failure. Neither this module nor
its repository ends the transaction, and neither can enforce correct recovery
by a caller that catches an exception and commits anyway. A-20 adds the
bounded synthetic request creation path.

LookupError means not found within the requested workspace, ValueError means
an invalid phase transition. No HTTP status is selected in this API-free slice.
"""

import uuid

from sqlalchemy.orm import Session, SessionTransaction

from app.core.actor_context import ActorContext
from app.core.preproduction_guard import require_session
from app.models.enterprise_object import PHASE_ACTIVE, PHASE_ARCHIVED, EnterpriseObject
from app.repositories import enterprise_object_repository
from app.schemas.business_request_intake import BusinessRequestInput
from app.services.audit_actions import ENTERPRISE_OBJECT_CREATED, ENTERPRISE_OBJECT_UPDATED
from app.services.audit_service import AuditService, validate_actor


def _transition(
    session: Session,
    workspace_id: uuid.UUID,
    object_id: uuid.UUID,
    before: str,
    after: str,
    actor_context: ActorContext | None,
) -> None:
    require_session(session)
    obj = enterprise_object_repository.get_by_id(session, workspace_id, object_id, for_update=True)
    if obj is None:
        raise LookupError("EnterpriseObject not found in workspace")
    if obj.phase != before:
        raise ValueError(f"cannot transition EnterpriseObject from {obj.phase!r} to {after!r}")
    validate_actor(session, actor_context, workspace_id)
    obj.phase = after
    AuditService.record(
        session,
        subject=obj,
        action=ENTERPRISE_OBJECT_UPDATED,
        content={"phase": [before, after]},
        expected_workspace_id=workspace_id,
        actor_context=actor_context,
    )


_FRESH_REQUEST_KEY = "bizzi.a20.fresh_business_request"


class FreshBusinessRequest:
    """Single-use proof issued by the audited creation in this intake transaction."""

    def __init__(
        self, source_id: uuid.UUID, transaction: SessionTransaction, context: ActorContext
    ) -> None:
        self._source_id = source_id
        self._transaction = transaction
        self._context = context

    def claim(self, session: Session, context: ActorContext) -> uuid.UUID:
        require_session(session)
        transaction = session.get_nested_transaction() or session.get_transaction()
        if (
            session.info.get(_FRESH_REQUEST_KEY) is not self
            or transaction is not self._transaction
            or context != self._context
        ):
            raise ValueError("A fresh request in the same intake transaction is required")
        row = enterprise_object_repository.get_by_id(
            session, context.workspace_id, self._source_id, for_update=True
        )
        if (
            row is None
            or row.type != "business_request"
            or row.phase != PHASE_ACTIVE
            or row.owner_id != context.actor_id
            or not row.request_problem_statement
        ):
            raise ValueError("The intake source is not an active business request")
        # Validate persisted fields and omission together, without exposing values.
        BusinessRequestInput.model_validate({
            "problem_statement": row.request_problem_statement,
            **{
                name: value
                for name, value in (
                    ("business_area", row.request_business_area),
                    ("urgency", row.request_urgency),
                    ("desired_outcome", row.request_desired_outcome),
                    ("known_constraints", row.request_known_constraints),
                    ("approval_required", row.request_approval_required),
                )
                if value is not None
            },
        })
        del session.info[_FRESH_REQUEST_KEY]
        return row.id


def _create(
    session: Session,
    workspace_id: uuid.UUID,
    object_type: str,
    owner_id: uuid.UUID,
    actor_context: ActorContext | None,
    content: BusinessRequestInput | None = None,
) -> uuid.UUID:
    validate_actor(session, actor_context, workspace_id)
    if actor_context is None or owner_id != actor_context.actor_id:
        raise ValueError("creation owner does not match trusted actor")
    obj = EnterpriseObject(
        workspace_id=workspace_id, type=object_type, owner_id=owner_id, phase=PHASE_ACTIVE
    )
    changes: dict[str, list[object]] = {
        "workspace_id": [None, str(obj.workspace_id)],
        "type": [None, obj.type],
        "owner_id": [None, str(obj.owner_id)],
        "phase": [None, obj.phase],
    }
    if content is not None:
        obj.request_problem_statement = content.problem_statement
        obj.request_business_area = content.business_area
        obj.request_urgency = content.urgency
        obj.request_desired_outcome = content.desired_outcome
        obj.request_known_constraints = content.known_constraints
        obj.request_approval_required = content.approval_required
        changes.update({
            f"request_{name}": [None, {"recorded": True}]
            for name in content.model_fields_set
        })
    enterprise_object_repository.add(session, obj)
    AuditService.record(
        session,
        subject=obj,
        action=ENTERPRISE_OBJECT_CREATED,
        content=changes,
        expected_workspace_id=workspace_id,
        actor_context=actor_context,
    )
    return obj.id


class EnterpriseObjectService:
    """A-12 operations and A-20's bounded intake creation."""

    @staticmethod
    def create(
        session: Session,
        *,
        workspace_id: uuid.UUID,
        type: str,
        owner_id: uuid.UUID,
        actor_context: ActorContext | None = None,
    ) -> uuid.UUID:
        """Create active, flush for audit identity, and return only that identity."""
        return _create(session, workspace_id, type, owner_id, actor_context)

    @staticmethod
    def create_for_intake(
        session: Session, *, actor_context: ActorContext, content: BusinessRequestInput
    ) -> FreshBusinessRequest:
        require_session(session)
        transaction = session.get_nested_transaction() or session.get_transaction()
        if transaction is None or not transaction.is_active:
            raise ValueError("Intake requires an active caller transaction")
        source_id = _create(
            session, actor_context.workspace_id, "business_request",
            actor_context.actor_id, actor_context, content,
        )
        source = FreshBusinessRequest(source_id, transaction, actor_context)
        session.info[_FRESH_REQUEST_KEY] = source
        return source

    @staticmethod
    def archive(
        session: Session,
        *,
        workspace_id: uuid.UUID,
        object_id: uuid.UUID,
        actor_context: ActorContext | None = None,
    ) -> None:
        """Only active -> archived; repeated archive fails before audit."""
        _transition(session, workspace_id, object_id, PHASE_ACTIVE, PHASE_ARCHIVED, actor_context)

    @staticmethod
    def unarchive(
        session: Session,
        *,
        workspace_id: uuid.UUID,
        object_id: uuid.UUID,
        actor_context: ActorContext | None = None,
    ) -> None:
        """Only archived -> active; superseded is terminal."""
        _transition(session, workspace_id, object_id, PHASE_ARCHIVED, PHASE_ACTIVE, actor_context)
