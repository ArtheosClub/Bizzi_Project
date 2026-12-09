"""AuditService -- the WP19 / A-11 write-time validation contract, and the
single production consumer of `audit_record_repository`.

The typed `subject_*` columns on `audit_records` carry no foreign key.
Accepted Q2-RI admits that only where durable correctness, validation and
historical subject resolvability are established through another
explicit, recorded mechanism. This module implements the validating part
of that mechanism for the supported application write path. The
repository boundary and transactional tests complete the bounded
implementation; direct Session use and raw SQL remain outside what this
module can enforce. Without a validating write path, the exactly-one
CHECK on `audit_records` proves only that one UUID column is populated --
never that the UUID it holds ever denoted a real, loaded subject.

The contract, as A-11 approved it:

- The caller passes a **loaded subject instance**, never a bare UUID. A
  UUID argument is precisely what this contract exists to refuse: there
  is nothing to check it against.
- `workspace_id` and the subject's canonical identity are derived from
  the loaded subject, not accepted as free values from the caller.
- An unsupported subject kind, an inadmissible action, an invalid
  field-level diff, a deleted or deletion-scheduled subject, a subject
  with no persisted identity, a subject not attached to the caller's own
  session, or a workspace mismatch rejects the whole call before
  anything is added to `session`.
- The already-validated record is handed to `audit_record_repository`,
  which performs no validation of its own.

The ordinary callable surface covers A-11's `EnterpriseObject` and
`Task` kinds and A-19's creation-only `AgentDefinition` kind. A-18 also
provides a `RuntimeSession` column, which remains closed to these calls.
`Workspace`, `User` and `WorkspaceMembership` are absent from ordinary
`SUBJECT_COLUMNS`. Record 4b
authorizes only their dedicated bootstrap batch operation, whose new Workspace
provides the common audit scope and whose User reference identifies the
requesting Owner. It does not broaden ordinary `record()` subject kinds. `User` in
particular carries no `workspace_id` of its own, so the source of the
required `AuditRecord.workspace_id` is not established for it. Listing
any of the three here would assert a service authorization A-11
withholds.

Subject kind is matched on `type(subject)` exactly, never with
`isinstance`. A subclass of an authorized model is a different kind
until something authorizes it; silently inheriting the authorization is
the failure mode this exact-match check exists to prevent.

**The persistent/same-session requirement is a bounded implementation
choice, not something A-11's "trusted loaded subject" language compels
by itself.** `inspect(subject).persistent` and `object_session(subject)
is session` together are a stricter reading than the minimum text
requires, and that strictness binds future callers directly: a newly
created business object is *pending*, not *persistent*, so WP13 and WP15
must flush it before calling `record()` so that it has a persisted
identity. An already-persistent subject may carry pending changes and
needs no prior flush -- the repository's own `flush()` writes them in the
same transaction as the audit record. That is a stated contract this
module imposes on those future work packages, not an incidental detail to
discover later.

A deleted or deletion-scheduled subject is rejected explicitly, in two
parts, because SQLAlchemy's own state machine splits that condition in
two: `state.deleted` becomes true only after `flush()` completes a
`session.delete(...)`, while `subject in session.deleted` is what
reveals it beforehand, in the window between `session.delete(obj)` and
the next flush -- during which the instance is still `persistent` by
SQLAlchemy's own definition. A-11's callable slice records no deletion
actions, and a subject that is about to disappear cannot carry a
resolvable audit reference, which is exactly the resolvability guarantee
Q2-RI conditions the absent foreign keys on.

`AuditService` is a class of static methods rather than a module of
functions so the call site reads exactly as ADR-0005 and A-11 write it:
`AuditService.record(...)`. It holds no state and is never instantiated.

Rejections raise `TypeError` (an unsupported subject kind -- the wrong
kind of thing entirely) or `ValueError` (every other rejection -- the
right kind of thing, an inadmissible value), never an
`app.core.errors.AppError` subclass. `AppError` is the WP22 HTTP
envelope's extension point: it carries an HTTP status (`internal_error`
/ 500 by default) meant for a FastAPI exception handler to translate into
a response. A-11 authorizes no audit API surface in this bounded scope,
so choosing an HTTP status here would decide something this scope does
not own. When an audited endpoint eventually exists, an `AppError`
subclass is the sanctioned way to give these failures a code and a
status -- see `app/core/errors.py`.

Raising `TypeError`/`ValueError` here does not, by itself, stop a caller
from catching either and committing anyway -- no function in this module
can enforce that. What this module guarantees is narrower and honest:
every rejection happens before anything is added to `session`, so an
exception that is allowed to propagate out of the caller's transaction
boundary reaches that boundary's own transaction manager, which is what
performs the rollback. `record()` never commits and never rolls back
itself; ending the transaction, in either direction, is always the
caller's responsibility.

This module enforces membership in the closed named action vocabulary in
`app.services.audit_actions` -- it cannot, and does not claim to, prove
that an equal string a caller passed was written *through* one of the
exported constants rather than typed out ad hoc. Production call sites
are required, by convention, to use the exported constants; nothing here
can verify that mechanically.
"""

import json
import uuid
from collections.abc import Mapping
from datetime import date
from types import MappingProxyType
from typing import Any, Final, cast

from sqlalchemy import inspect as sa_inspect
from sqlalchemy import select
from sqlalchemy.orm import Session, object_session

import app.repositories.decision_repository as decision_repository
import app.repositories.provider_dispatch_repository as fences
import app.repositories.result_repository as result_repository
import app.repositories.result_review_repository as result_review_repository
from app.core.actor_context import ActorContext, ServiceActorContext
from app.core.authorization import CATALOG_OWNER_OPERATIONS, AuthorizationService, ReviewBinding
from app.core.preproduction_guard import require_session
from app.db.base import Base
from app.models.agent_definition import AgentDefinition
from app.models.audit_record import AuditRecord
from app.models.context_package import ContextPackage
from app.models.decision import Decision
from app.models.enterprise_object import EnterpriseObject
from app.models.provider_dispatch import ProviderDispatchFence
from app.models.result import Result
from app.models.result_review import ResultReview
from app.models.runtime_session import RuntimeSession
from app.models.runtime_start import RuntimeStartTransition
from app.models.spend_ledger import SpendMonth, SpendReservation
from app.models.synthetic_catalog import (
    AgentConfiguration,
    Model,
    Provider,
    WorkspaceProviderConfiguration,
)
from app.models.task import Task
from app.models.task_outcome import TaskOutcomeRecord
from app.models.user import User
from app.models.workspace import Workspace
from app.models.workspace_membership import WorkspaceMembership
from app.repositories import audit_record_repository
from app.services.audit_actions import (
    AGENT_CONFIGURATION_BOUND,
    AGENT_CONFIGURATION_MODEL_REPLACED,
    ALLOWED_ACTIONS_BY_SUBJECT_TYPE,
    BOOTSTRAP_ACTIONS,
    CATALOG_ACTION_OPERATIONS,
    DECISION_RECORDED,
    DISPATCH_ACTIONS,
    DISPATCH_ARMED,
    DISPATCH_OUTCOME_RECORDED,
    DISPATCH_PROFILE_BREACH,
    MEMBERSHIP_BOOTSTRAP_CREATED,
    MODEL_CREATED,
    PROVIDER_CREATED,
    RESULT_RECORDED,
    RESULT_REVIEW_RECORDED,
    RUNTIME_SESSION_CONCLUDED,
    TASK_OUTCOME_RECORDED,
    USER_BOOTSTRAP_CREATED,
    WORKSPACE_BOOTSTRAP_CREATED,
    WORKSPACE_PROVIDER_CONFIGURED,
    WORKSPACE_PROVIDER_DISABLED,
    WORKSPACE_PROVIDER_ENABLED,
)
from app.services.runtime_contracts import digest, is_executable

#: Which `subject_*` column carries each authorized subject kind's
#: canonical identity. The callable kinds are restricted by A-11 and A-19. Its key
#: set must equal `ALLOWED_ACTIONS_BY_SUBJECT_TYPE`'s, so a kind cannot
#: become storable without also being admissible, or admissible without
#: being storable; `tests/test_audit_service.py` asserts that equality.
SUBJECT_COLUMNS: Final[Mapping[type, str]] = MappingProxyType(
    {
        EnterpriseObject: "subject_enterprise_object_id",
        Task: "subject_task_id",
        AgentDefinition: "subject_agent_definition_id",
        ContextPackage: "subject_context_package_id",
        RuntimeSession: "subject_runtime_session_id",
        Result: "subject_result_id",
        ResultReview: "subject_result_review_id",
        Decision: "subject_decision_id",
        WorkspaceProviderConfiguration: "subject_workspace_provider_configuration_id",
        AgentConfiguration: "subject_agent_configuration_id",
    }
)


def _validate_and_detach_content(
    content: Mapping[str, Any], *, allow_null_predecessor: bool = False,
) -> dict[str, list[Any]]:
    """Validate a field-level diff and return a deep, detached copy.

    Form: `{"field_name": [before, after]}`. Validated and detached one
    field at a time, not with one whole-mapping `json.dumps` -- a single
    serialization of the entire content mapping cannot say which field
    failed, and every failure here must name the offending field.

    `json.dumps(..., allow_nan=False)` raises `TypeError` on a value that
    is not JSON-serializable and `ValueError` on a non-finite float
    (`nan`, `inf`, `-inf`); both are caught and re-raised as one
    `ValueError` naming the field, so this contract has exactly one
    failure type from the caller's perspective. The round trip through
    `json.dumps` then `json.loads` both validates and deeply detaches the
    pair in one operation -- the returned value shares no mutable
    structure with the caller's -- and normalizes a tuple pair into a
    list, since JSON has no tuple type. `before != after` is compared on
    the round-tripped values, so no stored record can carry a pair
    recording no change.
    """
    if not isinstance(content, Mapping) or not content:
        raise ValueError("content must be a non-empty mapping of field-level diffs")

    detached: dict[str, list[Any]] = {}
    for key, pair in content.items():
        if not isinstance(key, str) or key.strip() == "":
            raise ValueError(f"content key {key!r} must be a non-blank string")
        if not isinstance(pair, (list, tuple)) or len(pair) != 2:
            raise ValueError(f"content[{key!r}] must be a two-element [before, after] pair")
        try:
            roundtripped = cast("list[Any]", json.loads(json.dumps(list(pair), allow_nan=False)))
        except (TypeError, ValueError) as exc:
            raise ValueError(f"content[{key!r}] is not JSON-compatible: {exc}") from exc
        before, after = roundtripped
        if before == after and not (
            allow_null_predecessor and key == "previous_record_id" and before is None
        ):
            raise ValueError(f"content[{key!r}] records no change: before and after are equal")
        detached[key] = [before, after]
    return detached


class AuditService:
    """Namespace for the audit write path. Never instantiated, holds no state."""

    @staticmethod
    def dispatch_facts(
        session: Session, workspace_id: uuid.UUID, session_id: uuid.UUID,
    ) -> tuple[tuple[str, dict[str, object]], ...]:
        require_session(session)
        return tuple(
            (action, dict(content))
            for action, content in session.execute(
                select(AuditRecord.action, AuditRecord.content).where(
                    AuditRecord.workspace_id == workspace_id,
                    AuditRecord.subject_runtime_session_id == session_id,
                    AuditRecord.action.in_(DISPATCH_ACTIONS),
                ).order_by(AuditRecord.created_at, AuditRecord.id)
            )
        )

    @staticmethod
    def record(
        session: Session,
        *,
        subject: Base,
        action: str,
        content: Mapping[str, Any],
        expected_workspace_id: uuid.UUID | None = None,
        actor_context: ActorContext | None = None,
        service_context: ServiceActorContext | None = None,
        review_binding: ReviewBinding | None = None,
        outcome_record: TaskOutcomeRecord | None = None,
    ) -> None:
        """Record one audited mutation in the caller's open transaction.

        `session` must be the same session `subject` was loaded or
        flushed through -- A-11 requires the business mutation and its
        audit record to commit or fail together, and this method never
        commits or rolls back either one.

        `subject` is the persistent ORM instance that was mutated. A newly
        created one must have been flushed already, so that it has a
        persisted identity; an already-persistent one may still carry
        pending changes, which the repository's flush writes in the same
        transaction as the audit record. Its primary key is the canonical
        audited identity and its `workspace_id` is the ADR-0004 scope --
        both derived here, neither accepted from the caller.

        `expected_workspace_id` is a confirmation, never an override. A
        trusted mutation context that already knows which workspace it is
        operating in may pass it; if it disagrees with the subject's own
        `workspace_id`, the whole call is rejected. Passing it can never
        change which workspace the record is written under -- that value
        always comes from `subject.workspace_id`.

        Raises `TypeError` for an unsupported subject kind (the wrong
        kind of thing) and `ValueError` for every other rejection (the
        right kind of thing, an inadmissible value) -- before adding or
        flushing any `AuditRecord` in every case.
        """
        if isinstance(action, str) and action in BOOTSTRAP_ACTIONS:
            raise ValueError("bootstrap actions require the dedicated bootstrap operation")
        subject_type = type(subject)

        # 1. Exact authorized subject type. TypeError: the wrong kind of
        #    thing, not merely an inadmissible value of the right kind.
        column = SUBJECT_COLUMNS.get(subject_type)
        if column is None:
            raise TypeError(f"unsupported audit subject kind: {subject_type.__name__}")

        # 2. Action admissible for that exact type. `isinstance` guards the
        #    membership test: a non-string action (unhashable, e.g. a list
        #    or dict) must not reach `in` and raise TypeError there,
        #    which is reserved for check 1 alone.
        if isinstance(action, str) and action in DISPATCH_ACTIONS:
            if (
                subject_type is not RuntimeSession or actor_context is not None
                or service_context is None or expected_workspace_id is None
            ):
                raise ValueError("Dispatch audit requires exact fixture attribution")
            require_session(session)
        elif action == RESULT_REVIEW_RECORDED:
            if (
                subject_type is not ResultReview
                or actor_context is not None
                or service_context is None
                or review_binding is None
            ):
                raise ValueError("Review audit requires its exact service attribution")
            require_session(session)
        elif action in (RUNTIME_SESSION_CONCLUDED, RESULT_RECORDED):
            expected_type = RuntimeSession if action == RUNTIME_SESSION_CONCLUDED else Result
            if (
                subject_type is not expected_type
                or actor_context is not None
                or service_context is None
            ):
                raise ValueError("runtime audit requires service attribution")
        elif (
            service_context is not None
            or not isinstance(action, str)
            or (action not in ALLOWED_ACTIONS_BY_SUBJECT_TYPE[subject_type])
        ):
            raise ValueError(
                f"action {action!r} is not an admissible action for subject "
                f"kind {subject_type.__name__}"
            )

        # 3. Field-level diff -- validated and detached before anything
        #    below touches `session`.
        detached_content = _validate_and_detach_content(
            content, allow_null_predecessor=action == TASK_OUTCOME_RECORDED
        )

        # 4. Already deleted and flushed -- checked first, because such a
        #    subject is also non-persistent and would otherwise be
        #    reported as merely unflushed, pointing away from the real
        #    cause.
        state = sa_inspect(subject)
        if state.deleted:
            raise ValueError(
                f"{subject_type.__name__} has been deleted; A-11's callable "
                "slice records no deletion actions, and a deleted subject "
                "cannot carry a resolvable audit reference"
            )

        # 5. Transient, pending or detached.
        if not state.persistent:
            raise ValueError(
                f"{subject_type.__name__} is not persistent; a newly "
                "created subject must be flushed before calling record() "
                "so that it has a persisted identity"
            )

        # 6. Attached to the session performing this write, not a
        #    different one. Established before any of that session's own
        #    state is read.
        if object_session(subject) is not session:
            raise ValueError("subject is not attached to the session performing this write")

        # 7. Scheduled for deletion but not yet flushed: still persistent
        #    by SQLAlchemy's definition, so only `session.deleted` reveals
        #    it -- consulted only now that the session is confirmed to be
        #    the subject's own.
        if subject in session.deleted:
            raise ValueError(
                f"{subject_type.__name__} is scheduled for deletion; A-11's "
                "callable slice records no deletion actions, and a subject "
                "that is about to disappear cannot carry a resolvable audit "
                "reference"
            )

        # 8. Non-null canonical identity.
        subject_id = cast(Any, subject).id
        if subject_id is None:
            raise ValueError(f"{subject_type.__name__}.id must be set")

        # 9. Non-null workspace, derived from the subject.
        workspace_id = cast(Any, subject).workspace_id
        if workspace_id is None:
            raise ValueError(f"{subject_type.__name__}.workspace_id must be set")

        # 10. expected_workspace_id confirms; it never overrides.
        if expected_workspace_id is not None and expected_workspace_id != workspace_id:
            raise ValueError(
                "workspace mismatch: expected_workspace_id does not match "
                "the subject's own workspace_id"
            )

        # Record 4b: every new governed ordinary mutation has attribution.
        if service_context is None:
            if type(actor_context) is not ActorContext:
                raise ValueError("ordinary audit requires actor attribution")
            operation = {
                DECISION_RECORDED: "decision.record",
                TASK_OUTCOME_RECORDED: "task.record_outcome",
            }.get(action) or CATALOG_ACTION_OPERATIONS.get(action)
            validate_actor(session, actor_context, workspace_id, operation=operation)
            if operation in CATALOG_OWNER_OPERATIONS:
                _validate_catalog_audit(session, subject, action, detached_content, workspace_id)
            elif operation is not None:
                _validate_human_outcome_audit(
                    session, actor_context, subject, action, detached_content,
                    expected_workspace_id, outcome_record,
                )
        elif isinstance(subject, RuntimeSession) and action in DISPATCH_ACTIONS:
            _validate_dispatch_audit(session, subject, service_context, action, detached_content)
        elif isinstance(subject, ResultReview):
            if review_binding is None or expected_workspace_id is None:
                raise ValueError("Review audit requires a bound invocation and Workspace")
            with session.no_autoflush:
                persisted = result_review_repository.find(session, workspace_id, subject.result_id)
                result = result_review_repository.source(
                    session, workspace_id, subject.result_id, lock=False
                )
                review_facts = (
                    None if result is None
                    else result_review_repository.source_facts(session, result)
                )
            if (
                persisted is not subject
                or state.identity != (subject_id,)
                or result is None
                or review_facts is None
                or result.task_id != subject.task_id
                or result.content_sha256 != subject.result_content_sha256
                or digest(result.content) != result.content_sha256
                or subject.review_invocation_id != service_context.invocation_id
                or subject.validator_principal != service_context.principal
                or subject.validator_origin != service_context.origin
                or subject.authority_basis != service_context.authority_basis
                or detached_content != {
                    "review_id": [None, str(subject_id)],
                    "result_id": [None, str(subject.result_id)],
                    "outcome": [None, subject.outcome],
                    "result_content_sha256": [None, subject.result_content_sha256],
                }
            ):
                raise ValueError("Review audit requires the exact persisted fact and validator")
            AuthorizationService().assert_result_review(
                service_context, review_binding, result_id=result.id, workspace_id=workspace_id,
                recording_invocation_id=result.recording_invocation_id,
                synthetic_target=is_executable(review_facts[0].e1_pin),
            )
        elif isinstance(subject, Result):
            if detached_content != {
                "result_id": [None, str(subject_id)],
                "source_session_id": [None, str(subject.source_session_id)],
                "content_sha256": [None, subject.content_sha256],
            }:
                raise ValueError("Result audit content must identify the exact persisted fact")
            require_session(session)
            with session.no_autoflush:
                current = result_repository.source(
                    session,
                    workspace_id,
                    subject.source_session_id,
                    lock=False,
                )
                facts = (
                    None if current is None else result_repository.source_facts(session, current)
                )
            if (
                current is None
                or facts is None
                or current.task_id != subject.task_id
                or current.agent_definition_id != subject.agent_definition_id
                or facts[1].format_version != "bizzi-handoff/1"
                or facts[1].content != subject.content
                or subject.recorder_principal != service_context.principal
                or subject.recorder_origin != service_context.origin
                or subject.authority_basis != service_context.authority_basis
            ):
                raise ValueError("Result audit requires the exact persisted source and recorder")
            AuthorizationService().assert_result_record(
                service_context,
                workspace_id=workspace_id,
                invocation_id=subject.recording_invocation_id,
                phase=current.phase,
                disposition=current.disposition,
            )
        else:
            require_session(session)
            with session.no_autoflush:
                invocation_id = session.scalar(
                    select(RuntimeStartTransition.dispatch_invocation_id).where(
                        RuntimeStartTransition.session_id == subject_id,
                        RuntimeStartTransition.workspace_id == workspace_id,
                    )
                )
            if invocation_id is None:
                raise ValueError("conclusion audit requires an executable start binding")
            AuthorizationService().assert_runtime_conclude(
                service_context, workspace_id=workspace_id, invocation_id=invocation_id
            )

        if isinstance(subject, (AgentDefinition, ContextPackage, RuntimeSession, Result)):
            model = type(subject)
            # A-19 requires the exact persisted identity and trusted Workspace.
            # An ORM instance can stay marked persistent after its row is gone.
            if expected_workspace_id is None or state.identity != (subject_id,):
                raise ValueError("Audit requires a persisted identity and Workspace")
            with session.no_autoflush:
                persisted_id = session.scalar(
                    select(model.id).where(
                        model.id == subject_id,
                        model.workspace_id == expected_workspace_id,
                    )
                )
            if persisted_id is None:
                raise ValueError("Audit subject is missing from its Workspace")

        # 11. Exactly the mapped subject column is populated.
        record = AuditRecord(
            workspace_id=workspace_id,
            action=action,
            content=detached_content,
            actor_id=actor_context.actor_id if actor_context else None,
            membership_id=actor_context.membership_id if actor_context else None,
            service_principal=service_context.principal if service_context else None,
            service_origin=service_context.origin if service_context else None,
            authority_basis=service_context.authority_basis if service_context else None,
            **{column: subject_id},
        )

        # 12. The validated record, and only the validated record, reaches
        #     the repository.
        audit_record_repository.add(session, record)

    @staticmethod
    def record_platform_catalog(
        session: Session, *, subject: Provider | Model, action: str, actor_context: ActorContext,
    ) -> None:
        """ADR-0037 P-A. Derive platform audit placement from the persisted Owner."""
        require_session(session)
        column = {
            (Provider, PROVIDER_CREATED): "subject_provider_id",
            (Model, MODEL_CREATED): "subject_model_id",
        }.get((type(subject), action))
        if column is None or type(actor_context) is not ActorContext:
            raise ValueError("unadmitted platform catalog audit")
        workspace_id = actor_context.workspace_id
        validate_actor(
            session, actor_context, workspace_id, operation=CATALOG_ACTION_OPERATIONS[action]
        )
        state = cast(Any, sa_inspect(subject))
        if (not state.persistent or object_session(subject) is not session
                or subject in session.deleted or state.identity != (subject.id,)):
            raise ValueError("platform catalog audit requires a persisted subject")
        with session.no_autoflush:
            found = session.scalar(select(type(subject).id).where(type(subject).id == subject.id))
            if found is None:
                raise ValueError("platform audit subject is missing")
        audit_record_repository.add(session, AuditRecord(
            workspace_id=workspace_id, actor_id=actor_context.actor_id,
            membership_id=actor_context.membership_id, action=action,
            content={"id": [None, str(subject.id)], "scope": [None, "platform"]},
            **{column: subject.id},
        ))

    @staticmethod
    def record_bootstrap(
        session: Session,
        *,
        user: User,
        workspace: Workspace,
        membership: WorkspaceMembership,
    ) -> None:
        """Record 4b: one new bootstrap batch; caller alone owns rollback/commit.

        Before writes, reject persistent/previously flushed or duplicate-ID subjects.
        BootstrapService constructs the pending instances in this call; no caller IDs.
        No transaction-id proof or global Session/raw-SQL confinement is claimed.
        """
        require_session(session)
        expected = ((user, User), (workspace, Workspace), (membership, WorkspaceMembership))
        with session.no_autoflush:
            if (
                session.scalar(
                    select(AuditRecord.id).where(AuditRecord.action.in_(BOOTSTRAP_ACTIONS)).limit(1)
                )
                is not None
            ):
                raise ValueError("Owner bootstrap already exists")
            for obj, model in expected:
                if type(obj) is not model or object_session(obj) is not session:
                    raise ValueError("bootstrap subjects must belong to the caller session")
                state = cast(Any, sa_inspect(obj))
                if not state.pending or obj not in session.new or obj.id is None:
                    raise ValueError("bootstrap subject existed before this call")
                if session.scalar(select(model.id).where(model.id == obj.id)) is not None:
                    raise ValueError("bootstrap subject existed before this call")
            if (
                workspace.owner_id != user.id
                or membership.user_id != user.id
                or membership.workspace_id != workspace.id
                or membership.role != "owner"
                or not user.auth_issuer
                or not user.auth_subject
                or user.deactivated_at is not None
            ):
                raise ValueError("invalid bootstrap ownership, identity or membership")
        # Explicit table dependency order; each creation remains in caller transaction.
        session.flush([user])
        session.flush([workspace])
        session.flush([membership])
        records = (
            AuditRecord(
                workspace_id=workspace.id,
                action=USER_BOOTSTRAP_CREATED,
                subject_user_id=user.id,
                actor_id=None,
                membership_id=None,
                content={"id": [None, str(user.id)]},
            ),
            AuditRecord(
                workspace_id=workspace.id,
                action=WORKSPACE_BOOTSTRAP_CREATED,
                subject_workspace_id=workspace.id,
                actor_id=None,
                membership_id=None,
                content={"owner_id": [None, str(user.id)], "name": [None, workspace.name]},
            ),
            AuditRecord(
                workspace_id=workspace.id,
                action=MEMBERSHIP_BOOTSTRAP_CREATED,
                subject_workspace_membership_id=membership.id,
                actor_id=None,
                membership_id=None,
                content={
                    "user_id": [None, str(user.id)],
                    "workspace_id": [None, str(workspace.id)],
                    "role": [None, membership.role],
                },
            ),
        )
        for record in records:
            _validate_and_detach_content(record.content)
            audit_record_repository.add(session, record)
        stored = list(
            session.scalars(
                select(AuditRecord).where(
                    AuditRecord.workspace_id == workspace.id,
                    AuditRecord.action.in_(BOOTSTRAP_ACTIONS),
                )
            )
        )
        if len(stored) != 3 or {x.action for x in stored} != BOOTSTRAP_ACTIONS:
            raise ValueError("bootstrap audit set incomplete")
        if len({x.created_at for x in stored}) != 1:
            raise ValueError("bootstrap audit timestamps differ")


def validate_actor(
    session: Session, context: ActorContext | None, workspace_id: uuid.UUID,
    *, operation: str | None = None,
) -> None:
    if context is None or not context.request_id:
        raise ValueError("ordinary audit requires actor attribution")
    require_session(session)
    with session.no_autoflush:
        if operation in CATALOG_OWNER_OPERATIONS:
            memberships = session.scalars(select(WorkspaceMembership.id).where(
                WorkspaceMembership.user_id == context.actor_id,
            ).limit(2)).all()
            if memberships != [context.membership_id]:
                raise ValueError("catalog audit requires the sole persisted owner membership")
        row = session.execute(
            select(User, WorkspaceMembership, Workspace)
            .join(WorkspaceMembership, WorkspaceMembership.user_id == User.id)
            .join(Workspace, Workspace.id == WorkspaceMembership.workspace_id)
            .where(
                User.id == context.actor_id,
                WorkspaceMembership.id == context.membership_id,
                Workspace.id == workspace_id,
            )
            .execution_options(populate_existing=True)
        ).one_or_none()
    if row is None or row[0].deactivated_at is not None:
        raise ValueError("invalid ordinary audit actor attribution")
    user, membership, workspace = row
    authorization = AuthorizationService()
    check = {
        None: authorization.assert_owner,
        "decision.record": authorization.assert_decision_record,
        "task.record_outcome": authorization.assert_task_record_outcome,
    }.get(operation)
    if operation in CATALOG_OWNER_OPERATIONS:
        check = authorization.assert_owner
    if check is None:
        raise ValueError("unadmitted human operation")
    check(
        context,
        membership_id=membership.id,
        member_id=user.id,
        workspace_id=workspace.id,
        workspace_owner_id=workspace.owner_id,
        role=membership.role,
        resource_workspace_id=workspace_id,
    )


def _validate_catalog_audit(
    session: Session, subject: Base, action: str,
    content: dict[str, list[Any]], workspace_id: uuid.UUID,
) -> None:
    if isinstance(subject, WorkspaceProviderConfiguration):
        if subject.credentials_reference is not None:
            raise ValueError("catalog audit requires NULL credentials reference")
        if action == WORKSPACE_PROVIDER_CONFIGURED:
            expected = {"id": [None, str(subject.id)], "enabled": [None, subject.enabled]}
        else:
            enabled = action == WORKSPACE_PROVIDER_ENABLED
            if subject.enabled is not enabled or action not in {
                WORKSPACE_PROVIDER_ENABLED, WORKSPACE_PROVIDER_DISABLED,
            }:
                raise ValueError("catalog audit enable state mismatch")
            if cast(Any, sa_inspect(subject)).attrs.enabled.history.deleted != [not enabled]:
                raise ValueError("catalog audit enable predecessor mismatch")
            expected = {"enabled": [not enabled, enabled]}
    elif isinstance(subject, AgentConfiguration):
        if action == AGENT_CONFIGURATION_BOUND:
            expected = {"id": [None, str(subject.id)], "model_id": [None, str(subject.model_id)]}
        elif action == AGENT_CONFIGURATION_MODEL_REPLACED and set(content) == {"model_id"}:
            previous = content["model_id"][0]
            if not isinstance(previous, str) or str(uuid.UUID(previous)) != previous:
                raise ValueError("invalid catalog audit before state")
            old_model = cast(Any, sa_inspect(subject)).attrs.model_id.history.deleted
            if old_model != [uuid.UUID(previous)]:
                raise ValueError("catalog audit model predecessor mismatch")
            expected = {"model_id": [previous, str(subject.model_id)]}
        else:
            raise ValueError("unadmitted agent configuration audit")
    else:
        raise ValueError("unadmitted scoped catalog audit subject")
    if content != expected:
        raise ValueError("catalog audit diff does not match the admitted state")
    model = type(subject)
    with session.no_autoflush:
        if session.scalar(select(model.id).where(
            model.id == subject.id, model.workspace_id == workspace_id,
        )) is None:
            raise ValueError("catalog audit subject is missing from its Workspace")


def decision_audit_content(decision: Decision) -> dict[str, list[Any]]:
    return {
        "decision_id": [None, str(decision.id)],
        "basis_result_id": [None, str(decision.basis_result_id)],
        "basis_review_id": [None, str(decision.basis_review_id)],
        "outcome": [None, decision.outcome],
        "request_digest": [None, decision.request_digest],
    }


def task_outcome_audit_content(record: TaskOutcomeRecord) -> dict[str, list[Any]]:
    return {
        "task_id": [None, str(record.task_id)],
        "outcome_record_id": [None, str(record.id)],
        "basis_decision_id": [None, str(record.basis_decision_id)],
        "kind": [None, record.kind],
        "phase_before": [None, record.phase_before],
        "phase_after": [None, record.phase_after],
        "previous_record_id": [
            None, str(record.previous_record_id) if record.previous_record_id is not None else None
        ],
    }


def _validate_human_outcome_audit(
    db: Session, actor: ActorContext, subject: Base, action: str,
    content: Mapping[str, Any], workspace_id: uuid.UUID | None,
    outcome: TaskOutcomeRecord | None,
) -> None:
    if workspace_id != actor.workspace_id or workspace_id is None:
        raise ValueError("Decision and outcome audit require the exact Workspace")
    with db.no_autoflush:
        if isinstance(subject, Decision) and action == DECISION_RECORDED:
            stored = decision_repository.decision(db, workspace_id, subject.id)
            if (
                stored is not subject
                or stored.decided_by_actor_id != actor.actor_id
                or stored.decided_by_membership_id != actor.membership_id
                or content != decision_audit_content(stored)
            ):
                raise ValueError("Decision audit requires the exact persisted determination")
            return

        if (
            not isinstance(subject, Task) or action != TASK_OUTCOME_RECORDED
            or type(outcome) is not TaskOutcomeRecord or object_session(outcome) is not db
            or not sa_inspect(outcome).persistent or outcome in db.deleted
        ):
            raise ValueError("Task outcome audit requires the exact persisted fact")
        stored_outcome = decision_repository.outcome_for_decision(
            db, workspace_id, outcome.basis_decision_id
        )
        decision = decision_repository.decision(db, workspace_id, outcome.basis_decision_id)
        task = decision_repository.task(db, workspace_id, subject.id)
        if (
            stored_outcome is not outcome or task is not subject or decision is None
            or outcome.task_id != subject.id or outcome.phase_after != task.phase
            or outcome.actor_id != actor.actor_id or outcome.membership_id != actor.membership_id
            or decision.decided_by_actor_id != actor.actor_id
            or decision.decided_by_membership_id != actor.membership_id
            or {"approve": "completed", "reject": "cancelled", "rework": "rework_requested"}.get(
                decision.outcome
            ) != outcome.kind
            or content != task_outcome_audit_content(outcome)
        ):
            raise ValueError("Task outcome audit requires matching authority and history")


def dispatch_audit_content(
    fence: ProviderDispatchFence,
    action: str,
    *,
    month: date | None = None,
    frozen_reason: str | None = None,
    charged_micro_usd: int | None = None,
    profile_breach: bool = False,
) -> dict[str, list[object]]:
    facts: dict[str, object] = {
        "attempt_id": str(fence.invocation_id),
        "request_sha256": fence.request_sha256,
    }
    if action == DISPATCH_ARMED:
        facts.update(
            phase="armed", version=1, request_bytes=fence.request_bytes,
            pin_sha256=fence.pin_sha256, projection_sha256=fence.projection_sha256,
        )
    else:
        if month is None:
            raise ValueError("Dispatch audit requires the original month")
        facts.update(phase=fence.phase, version=fence.version, month_utc=month.isoformat())
        if frozen_reason is not None:
            facts["frozen_reason"] = frozen_reason
        if charged_micro_usd is not None:
            facts["charged_micro_usd"] = charged_micro_usd
        if action == DISPATCH_OUTCOME_RECORDED:
            if profile_breach:
                facts["profile_breach"] = True
            for name in ("response_id", "observed_model", "observed_tier", "input_tokens",
                         "output_tokens", "http_status"):
                value = getattr(fence, name)
                if value is not None:
                    facts[name] = value
    return {key: [None, value] for key, value in facts.items()}


def _validate_dispatch_audit(
    session: Session,
    subject: RuntimeSession,
    context: ServiceActorContext,
    action: str,
    content: Mapping[str, object],
) -> None:
    require_session(session)
    start = session.scalar(select(RuntimeStartTransition).where(
        RuntimeStartTransition.workspace_id == subject.workspace_id,
        RuntimeStartTransition.session_id == subject.id,
        RuntimeStartTransition.to_phase == "running",
    ))
    if start is None or start.dispatch_invocation_id is None or subject.phase != "running":
        raise ValueError("Dispatch audit requires a scoped running start")
    AuthorizationService().assert_dispatch_fixture(
        context, workspace_id=subject.workspace_id, invocation_id=start.dispatch_invocation_id,
    )
    fence = fences.lock_fence(session, subject.workspace_id, subject.id)
    if (
        fence is None or fence.invocation_id != start.dispatch_invocation_id
        or fence.state_version != subject.state_version
        or fence.projection_sha256 != start.projection_sha256
        or fence.pin_sha256 != digest(start.e1_pin)
        or not is_executable(start.e1_pin)
    ):
        raise ValueError("Dispatch audit requires the exact persisted fence")
    if action == DISPATCH_ARMED:
        if fence.phase != "armed" or fence.version != 1:
            raise ValueError("Arming audit requires version one")
        expected = dispatch_audit_content(fence, action)
    else:
        row = session.execute(
            select(SpendReservation, SpendMonth)
            .join(SpendMonth, (SpendMonth.scope_key == SpendReservation.scope_key)
                  & (SpendMonth.month_utc == SpendReservation.month_utc))
            .join(RuntimeSession, RuntimeSession.id == SpendReservation.runtime_session_id)
            .where(
                RuntimeSession.id == subject.id,
                RuntimeSession.workspace_id == subject.workspace_id,
            )
        ).one_or_none()
        if row is None:
            raise ValueError("Dispatch audit requires the original reservation")
        reservation, month = row
        if action == DISPATCH_OUTCOME_RECORDED:
            if fence.phase == "armed" or fence.version != 2 or fence.outcome_at is None:
                raise ValueError("Outcome audit requires the recorded transition")
        elif action == DISPATCH_PROFILE_BREACH:
            if (
                month.frozen_at is None or month.frozen_at < fence.armed_at
                or month.frozen_reason not in {"profile_breach", "proven_overrun"}
            ):
                raise ValueError("Profile-breach audit requires the recorded original-month freeze")
        profile_breach = content.get("profile_breach") == [None, True]
        if profile_breach and (
            action != DISPATCH_OUTCOME_RECORDED or month.frozen_at is None
        ):
            raise ValueError("Profile-breach observation requires an original-month freeze")
        expected = dispatch_audit_content(
            fence, action, month=month.month_utc, frozen_reason=month.frozen_reason,
            charged_micro_usd=reservation.charged_micro_usd, profile_breach=profile_breach,
        )
    if content != expected:
        raise ValueError("Dispatch audit content differs from the persisted facts")
