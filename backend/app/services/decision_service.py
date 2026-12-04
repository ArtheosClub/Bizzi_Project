"""Internal synthetic human Decision and Task outcome, under one commit."""

import logging
from dataclasses import dataclass
from enum import StrEnum
from unicodedata import normalize
from uuid import UUID

from sqlalchemy import Engine, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.core.actor_context import ActorContext
from app.core.authentication import TokenVerifier
from app.core.errors import AccessDeniedError
from app.core.preproduction_guard import (
    POLICY_KEY,
    ExecutionPolicy,
    ScopeViolationError,
    require_business_policy,
    require_engine,
    require_session,
)
from app.models.decision import DECISION_KEY_UNIQUE, DECISION_RESULT_UNIQUE, Decision
from app.models.task import Task
from app.models.task_outcome import OUTCOME_CHAIN_UNIQUE
from app.repositories import context_source_repository, runtime_start_repository
from app.repositories import decision_repository as store
from app.repositories.workspace_repository import lock_for_runtime_configuration
from app.services.audit_actions import DECISION_RECORDED
from app.services.audit_service import AuditService, decision_audit_content, validate_actor
from app.services.event_service import EventService
from app.services.identity_service import IdentityService
from app.services.runtime_contracts import digest
from app.services.task_outcome_service import (
    EFFECT_BY_OUTCOME,
    OUTCOME_FACT,
    _chain_head,
    _record_task_outcome,
)

log = logging.getLogger(__name__)
_RESOLVABLE = {DECISION_RESULT_UNIQUE, DECISION_KEY_UNIQUE, OUTCOME_CHAIN_UNIQUE}


_DECISION_EVENTS = {
    "approve": "decision.approved",
    "reject": "decision.rejected",
    "rework": "decision.rework_requested",
}


class DecisionState(StrEnum):
    RECORDED = "recorded"
    REFUSED = "refused"
    ABSENT = "absent"
    UNKNOWN = "unknown"


@dataclass(frozen=True, slots=True)
class DecisionReply:
    decision_state: DecisionState
    decision_id: UUID | None = None
    recorded_phase: str | None = None


@dataclass(frozen=True, slots=True)
class _Request:
    task_id: UUID
    result_id: UUID
    outcome: str
    task_effect: str
    rationale: str | None
    key: str
    digest: str


def _request(
    task_id: UUID,
    result_id: UUID,
    outcome: str,
    task_effect: str,
    rationale: str | None,
    key: str,
) -> _Request:
    if (
        not isinstance(task_id, UUID)
        or not isinstance(result_id, UUID)
        or type(outcome) is not str
        or EFFECT_BY_OUTCOME.get(outcome) != task_effect
        or not isinstance(key, str)
        or not 1 <= len(key) <= 128
        or "\0" in key
    ):
        raise AccessDeniedError()
    if rationale is not None:
        if not isinstance(rationale, str) or "\0" in rationale:
            raise AccessDeniedError()
        rationale = normalize("NFC", rationale).strip()
        if not 1 <= len(rationale) <= 4000:
            raise AccessDeniedError()
    if outcome != "approve" and rationale is None:
        raise AccessDeniedError()
    return _Request(
        task_id,
        result_id,
        outcome,
        task_effect,
        rationale,
        key,
        digest(["decide_and_close", str(task_id), str(result_id), outcome, task_effect, rationale]),
    )


def _authorize(db: Session, actor: ActorContext) -> None:
    try:
        validate_actor(db, actor, actor.workspace_id, operation="decision.record")
        validate_actor(db, actor, actor.workspace_id, operation="task.record_outcome")
    except ValueError as exc:
        raise AccessDeniedError() from exc


def _lookup(db: Session, actor: ActorContext, request: _Request) -> DecisionReply | None:
    workspace = actor.workspace_id
    decision = store.find_key(db, workspace, actor.actor_id, request.key)
    if decision is None:
        if store.for_result(db, workspace, request.result_id) is not None:
            return DecisionReply(DecisionState.REFUSED)
        return None
    if (
        decision.request_digest != request.digest
        or decision.basis_result_id != request.result_id
        or decision.decided_by_membership_id != actor.membership_id
        or decision.outcome != request.outcome
        or decision.rationale != request.rationale
    ):
        return DecisionReply(DecisionState.REFUSED)
    facts = store.basis(db, workspace, request.task_id, request.result_id)
    row = store.outcome_for_decision(db, workspace, decision.id)
    kind, phase = OUTCOME_FACT[request.task_effect]
    if (
        facts is None
        or facts[1].id != decision.basis_review_id
        or row is None
        or row.task_id != request.task_id
        or row.kind != kind
        or row.phase_after != phase
        or row.phase_before != "active"
        or row.basis_attempt_seq != facts[3].task_attempt_seq
        or row.actor_id != actor.actor_id
        or row.membership_id != actor.membership_id
    ):
        return DecisionReply(DecisionState.REFUSED)
    return DecisionReply(DecisionState.RECORDED, decision.id, row.phase_after)


def _act(db: Session, actor: ActorContext, task: Task, request: _Request) -> DecisionReply:
    workspace = actor.workspace_id
    facts = store.basis(db, workspace, task.id, request.result_id)
    if facts is None or task.phase != "active" or task.source_object_id is None:
        raise AccessDeniedError()
    result, review, runtime, start, package = facts
    if (
        review.outcome != "passed"
        or review.result_content_sha256 != result.content_sha256
        or runtime.phase != "concluded"
        or runtime.disposition != "completed"
        or start.requester_id is None
        or start.task_id != task.id
        or package.source_id != task.source_object_id
        or not isinstance(result.content, dict)
        or result.content.get("task_id") != str(task.id)
        or result.content.get("session_id") != str(runtime.id)
        or result.content.get("package_id") != str(package.id)
    ):
        raise AccessDeniedError()
    try:
        if digest(result.content) != result.content_sha256:
            raise AccessDeniedError()
    except ValueError as exc:
        raise AccessDeniedError() from exc
    attempts: list[int] = []
    for bound_task, seq in store.attempts(db, workspace, task.id):
        if bound_task != task.id or seq is None or seq < 1:
            raise AccessDeniedError()
        attempts.append(seq)
    seq = start.task_attempt_seq
    head = _chain_head(store.history(db, workspace, task.id))
    if (
        seq is None
        or not attempts
        or seq != max(attempts)
        or (head is not None and seq <= head.basis_attempt_seq)
    ):
        raise AccessDeniedError()
    source = context_source_repository.lock_source(db, workspace, task.source_object_id)
    if source is None or source.type != "business_request":
        raise AccessDeniedError()
    decision = Decision(
        workspace_id=workspace,
        outcome=request.outcome,
        rationale=request.rationale,
        concerns_enterprise_object_id=source.id,
        basis_result_id=result.id,
        basis_review_id=review.id,
        decided_by_actor_id=actor.actor_id,
        decided_by_membership_id=actor.membership_id,
        attribution_role="approved_by" if request.outcome == "approve" else "issued_by",
        approver_is_run_requester=actor.actor_id == start.requester_id,
        request_key=request.key,
        request_digest=request.digest,
    )
    store.add(db, decision)
    AuditService.record(
        db,
        subject=decision,
        action=DECISION_RECORDED,
        actor_context=actor,
        expected_workspace_id=workspace,
        content=decision_audit_content(decision),
    )
    EventService.record(
        db,
        event_type=_DECISION_EVENTS[decision.outcome],
        subject=decision,
        task=task,
        workspace_id=workspace,
        basis=(result, review),
    )
    outcome = _record_task_outcome(db, actor, task, decision, request.task_effect, seq, head)
    return DecisionReply(DecisionState.RECORDED, decision.id, outcome.phase_after)


def _resolve(
    engine: Engine,
    policy: ExecutionPolicy,
    actor: ActorContext,
    request: _Request,
) -> DecisionReply:
    try:
        sessions = sessionmaker(
            engine.execution_options(isolation_level="REPEATABLE READ"),
            info={POLICY_KEY: policy},
        )
        with sessions.begin() as db:
            require_session(db)
            db.execute(text("SET TRANSACTION READ ONLY"))
            _authorize(db, actor)
            return _lookup(db, actor, request) or DecisionReply(DecisionState.UNKNOWN)
    except (AccessDeniedError, ScopeViolationError):
        return DecisionReply(DecisionState.REFUSED)
    except Exception:
        log.warning("Synthetic Decision outcome lookup could not establish a match")
        return DecisionReply(DecisionState.UNKNOWN)


def decide_and_close(
    engine: Engine,
    policy: ExecutionPolicy,
    actor: ActorContext,
    *,
    task_id: UUID,
    basis_result_id: UUID,
    outcome: str,
    task_effect: str,
    rationale: str | None,
    request_key: str,
) -> DecisionReply:
    """Trusted internal caller only; both human effects are requested explicitly."""
    try:
        policy = require_business_policy(policy)
        require_engine(engine, policy)
        if type(actor) is not ActorContext or not actor.request_id:
            raise AccessDeniedError()
        request = _request(task_id, basis_result_id, outcome, task_effect, rationale, request_key)
    except (AccessDeniedError, ScopeViolationError):
        return DecisionReply(DecisionState.REFUSED)

    sessions = sessionmaker(
        engine.execution_options(isolation_level="READ COMMITTED"), info={POLICY_KEY: policy}
    )
    workspace = actor.workspace_id
    lock_material = digest(["decide_and_close", str(workspace), str(actor.actor_id), request.key])
    lock_key = int.from_bytes(bytes.fromhex(lock_material)[:8], "big", signed=True)
    committing = False
    try:
        with sessions() as db:
            require_session(db)
            if not runtime_start_repository.try_key(db, lock_key):
                runtime_start_repository.wait_key(db, lock_key)
            if not lock_for_runtime_configuration(
                db, workspace
            ) or not runtime_start_repository.lock_authority(db, actor):
                raise AccessDeniedError()
            _authorize(db, actor)
            task = context_source_repository.lock_task(db, workspace, task_id)
            if task is None:
                raise AccessDeniedError()
            reply = _lookup(db, actor, request)
            if reply is not None:
                return reply
            reply = _act(db, actor, task, request)
            committing = True
            db.commit()
    except Exception as exc:
        if committing or (
            isinstance(exc, IntegrityError)
            and getattr(getattr(exc.orig, "diag", None), "constraint_name", None) in _RESOLVABLE
        ):
            return _resolve(engine, policy, actor, request)
        if isinstance(exc, (AccessDeniedError, ScopeViolationError)):
            return DecisionReply(DecisionState.REFUSED)
        log.warning("Synthetic Decision transaction ended before commit")
        return DecisionReply(DecisionState.ABSENT)
    return reply


def decide_for_token(
    engine: Engine,
    policy: ExecutionPolicy,
    verifier: TokenVerifier,
    *,
    token: str | None,
    request_id: str,
    task_id: UUID,
    basis_result_id: UUID,
    outcome: str,
    rationale: str | None,
    request_key: str,
) -> DecisionReply:
    """Resolve identity on a separate read; the writer revalidates bound authority."""
    policy = require_business_policy(policy)
    require_engine(engine, policy)
    db = Session(engine, info={POLICY_KEY: policy})
    require_session(db)
    with db, db.begin():
        db.execute(text("SET TRANSACTION READ ONLY"))
        actor = IdentityService(db, verifier).resolve_actor_context(token, request_id)
    task_effect = EFFECT_BY_OUTCOME.get(outcome)
    if task_effect is None:
        raise AccessDeniedError()
    return decide_and_close(
        engine, policy, actor, task_id=task_id, basis_result_id=basis_result_id,
        outcome=outcome, task_effect=task_effect, rationale=rationale, request_key=request_key,
    )
