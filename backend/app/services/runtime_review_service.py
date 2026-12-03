"""One immutable synthetic Review after a confirmed fresh Result commit."""

import logging
from dataclasses import dataclass
from enum import StrEnum
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.core.actor_context import ServiceActorContext
from app.core.authorization import (
    REVIEW_BASIS,
    REVIEW_ORIGIN,
    REVIEW_PRINCIPAL,
    AuthorizationService,
    ReviewBinding,
)
from app.core.errors import AccessDeniedError
from app.core.preproduction_guard import ScopeViolationError, require_session
from app.core.review_witness import _consume, _FreshResult
from app.models.context_package import CONTEXT_FORMAT
from app.models.result import RESULT_FORMAT, Result
from app.models.result_review import REVIEW_REASONS, REVIEW_RULES, REVIEW_UNIQUE, ResultReview
from app.repositories import result_review_repository as store
from app.repositories.context_source_repository import read_task
from app.services.audit_actions import RESULT_REVIEW_RECORDED
from app.services.audit_service import AuditService
from app.services.event_service import EventService
from app.services.runtime_contracts import digest, handoff, is_executable

log = logging.getLogger(__name__)


class ReviewState(StrEnum):
    REFUSED = "refused"
    RECORDED = "recorded"
    ABSENT = "absent"
    UNKNOWN = "unknown"


@dataclass(frozen=True, slots=True)
class ReviewReply:
    state: ReviewState
    id: UUID | None = None
    outcome: str | None = None


@dataclass(frozen=True, slots=True)
class _Evidence:
    result: Result
    actor: ServiceActorContext
    reasons: tuple[str, ...]

    @property
    def outcome(self) -> str:
        return "failed" if self.reasons else "passed"


def _request(payload: object, *, task_id: UUID, source_id: UUID) -> dict[str, object]:
    if not isinstance(payload, dict):
        raise AccessDeniedError()
    task = payload.get("task")
    source = payload.get("source")
    if (
        not isinstance(task, dict)
        or task.get("id") != str(task_id)
        or not isinstance(source, dict)
        or source.get("id") != str(source_id)
    ):
        raise AccessDeniedError()
    request = source.get("request")
    if not isinstance(request, dict):
        raise AccessDeniedError()
    statement = request.get("problem_statement")
    if not isinstance(statement, str) or not statement:
        raise AccessDeniedError()
    for field in ("business_area", "urgency", "desired_outcome", "known_constraints"):
        if field in request and not isinstance(request[field], str):
            raise AccessDeniedError()
    if "approval_required" in request and type(request["approval_required"]) is not bool:
        raise AccessDeniedError()
    return request


def _evidence(db: Session, binding: ReviewBinding, *, lock: bool) -> _Evidence:
    result = store.source(db, binding.workspace_id, binding.result_id, lock=lock)
    if result is None or result.format_version != RESULT_FORMAT:
        raise AccessDeniedError()
    facts = store.source_facts(db, result)
    if facts is None:
        raise AccessDeniedError()
    start, package = facts
    refs = {
        "task_id": str(result.task_id),
        "session_id": str(result.source_session_id),
        "package_id": str(package.id),
    }
    content = result.content
    try:
        if (
            not isinstance(content, dict)
            or any(content.get(key) != value for key, value in refs.items())
            or digest(content) != result.content_sha256
            or digest(handoff(content, refs)) != result.content_sha256
            or package.format_version != CONTEXT_FORMAT
            or not isinstance(start.e1_pin, dict)
            or binding.review_invocation_id == start.dispatch_invocation_id
        ):
            raise AccessDeniedError()
    except (TypeError, ValueError) as exc:
        raise AccessDeniedError() from exc
    request = _request(package.content, task_id=result.task_id, source_id=package.source_id)
    actor = ServiceActorContext(
        REVIEW_PRINCIPAL,
        REVIEW_ORIGIN,
        REVIEW_BASIS,
        result.workspace_id,
        binding.review_invocation_id,
    )
    AuthorizationService().assert_result_review(
        actor,
        binding,
        result_id=result.id,
        workspace_id=result.workspace_id,
        recording_invocation_id=result.recording_invocation_id,
        synthetic_target=is_executable(start.e1_pin),
    )
    failed = {
        "symptoms_missing": not content["observed_symptoms"],
        "assumptions_missing": not content["assumptions"],
        "risks_missing": not content["risks_and_dependencies"],
        "approval_flag_mismatch": (
            request.get("approval_required") is True and content["approval_required"] is False
        ),
    }
    return _Evidence(result, actor, tuple(code for code in REVIEW_REASONS if failed[code]))


def _existing(review: ResultReview, evidence: _Evidence) -> ReviewReply:
    if (
        review.rules_version != REVIEW_RULES
        or review.task_id != evidence.result.task_id
        or review.result_content_sha256 != evidence.result.content_sha256
        or review.outcome != evidence.outcome
        or review.reasons != list(evidence.reasons)
    ):
        return ReviewReply(ReviewState.REFUSED)
    return ReviewReply(ReviewState.RECORDED, review.id, review.outcome)


def _insert(db: Session, binding: ReviewBinding, evidence: _Evidence) -> ReviewReply:
    result, actor = evidence.result, evidence.actor
    reasons = evidence.reasons
    if tuple(code for code in REVIEW_REASONS if code in reasons) != reasons:
        raise ValueError("Noncanonical Review reasons")
    review = ResultReview(
        workspace_id=result.workspace_id,
        result_id=result.id,
        task_id=result.task_id,
        rules_version=REVIEW_RULES,
        outcome=evidence.outcome,
        reasons=list(reasons),
        result_content_sha256=result.content_sha256,
        review_invocation_id=actor.invocation_id,
        validator_principal=actor.principal,
        validator_origin=actor.origin,
        authority_basis=actor.authority_basis,
    )
    store.add(db, review)
    AuditService.record(
        db,
        subject=review,
        action=RESULT_REVIEW_RECORDED,
        expected_workspace_id=result.workspace_id,
        service_context=actor,
        review_binding=binding,
        content={
            "review_id": [None, str(review.id)],
            "result_id": [None, str(review.result_id)],
            "outcome": [None, review.outcome],
            "result_content_sha256": [None, review.result_content_sha256],
        },
    )
    task = read_task(db, result.workspace_id, result.task_id)
    if task is None:
        raise AccessDeniedError()
    EventService.record(
        db,
        event_type="result.review_passed" if review.outcome == "passed" else "result.review_failed",
        subject=result,
        task=task,
        workspace_id=actor.workspace_id,
        review=review,
    )
    return ReviewReply(ReviewState.RECORDED, review.id, review.outcome)


def _resolve(sessions: sessionmaker[Session], binding: ReviewBinding) -> ReviewReply:
    try:
        with sessions.begin() as db:
            require_session(db)
            db.execute(text("SET TRANSACTION READ ONLY"))
            evidence = _evidence(db, binding, lock=False)
            found = store.find(db, binding.workspace_id, binding.result_id)
            if found is not None:
                return _existing(found, evidence)
    except Exception:
        log.warning("Synthetic Review outcome lookup could not establish a match")
    return ReviewReply(ReviewState.UNKNOWN)


def _review_result(sessions: sessionmaker[Session], witness: _FreshResult) -> ReviewReply:
    if not _consume(witness):
        return ReviewReply(ReviewState.REFUSED)
    binding = ReviewBinding(
        witness.result_id, witness.workspace_id, witness.recording_invocation_id, uuid4()
    )
    stage = "preconditions"
    try:
        with sessions() as db:
            require_session(db)
            evidence = _evidence(db, binding, lock=True)
            found = store.find(db, binding.workspace_id, binding.result_id)
            if found is not None:
                return _existing(found, evidence)
            stage = "insert"
            reply = _insert(db, binding, evidence)
            stage = "commit"
            db.commit()
    except Exception as exc:
        if stage == "commit":
            return _resolve(sessions, binding)
        if stage == "preconditions" and isinstance(exc, (AccessDeniedError, ScopeViolationError)):
            return ReviewReply(ReviewState.REFUSED)
        if stage == "insert" and isinstance(exc, IntegrityError):
            if getattr(getattr(exc.orig, "diag", None), "constraint_name", None) == REVIEW_UNIQUE:
                return _resolve(sessions, binding)
        log.warning("Synthetic Review transaction ended before commit")
        return ReviewReply(ReviewState.ABSENT)
    return reply
