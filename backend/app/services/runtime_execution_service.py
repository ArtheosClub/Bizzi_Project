"""One forward-only start continuation in the synthetic test venue."""

import logging
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from threading import Lock
from typing import Never, SupportsIndex
from uuid import UUID, uuid4
from weakref import WeakSet

from sqlalchemy import Engine
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session, sessionmaker

from app.core.actor_context import ServiceActorContext
from app.core.authentication import TokenVerifier
from app.core.authorization import (
    ALPHA_PRINCIPAL,
    CONCLUSION_BASIS,
    RUNNER_ORIGIN,
    AuthorizationService,
)
from app.core.errors import AccessDeniedError
from app.core.preproduction_guard import (
    POLICY_KEY,
    ExecutionPolicy,
    require_business_policy,
    require_engine,
)
from app.models.context_package import ContextPackage
from app.models.runtime_conclusion import (
    RuntimeConclusionIdempotency,
    RuntimeConclusionTransition,
    RuntimeOutputHandoff,
)
from app.models.runtime_session import RuntimeSession
from app.models.runtime_start import RuntimeStartTransition
from app.repositories import runtime_conclusion_repository as persistence
from app.repositories.context_source_repository import read_task
from app.services.audit_actions import RUNTIME_SESSION_CONCLUDED
from app.services.audit_service import AuditService
from app.services.event_service import EventService
from app.services.runtime_contracts import (
    HANDOFF_VERSION,
    TARGET,
    digest,
    handoff,
    is_executable,
    project,
)
from app.services.runtime_result_service import _continue_after_commit, _record_result
from app.services.runtime_review_service import _review_result
from app.services.runtime_start_service import StartReply, StartStatus, _start_attempt

log = logging.getLogger(__name__)
_EFFECT = "runtime_session.conclude/v1"


class _DispatchCapability:
    __slots__ = ("_workspace_id", "_session_id", "_invocation_id", "__weakref__")

    def __init__(self, workspace_id: UUID, session_id: UUID, invocation_id: UUID) -> None:
        self._workspace_id = workspace_id
        self._session_id = session_id
        self._invocation_id = invocation_id

    def __reduce_ex__(self, protocol: SupportsIndex) -> Never:
        raise TypeError("dispatch capability cannot be copied or serialized")


_CAPABILITIES: WeakSet[_DispatchCapability] = WeakSet()
_CAPABILITY_LOCK = Lock()


def _consume(capability: _DispatchCapability) -> bool:
    with _CAPABILITY_LOCK:
        if capability not in _CAPABILITIES:
            return False
        _CAPABILITIES.remove(capability)
        return True


@dataclass(frozen=True, slots=True)
class _Report:
    invocation_id: UUID
    session_id: UUID
    workspace_id: UUID
    expected_version: int
    projection_digest: str
    pin_digest: str
    reason: str
    observed_identity: str
    result: dict[str, object] | None

    def evidence(self) -> dict[str, object]:
        return {
            "report_digest": digest(
                {
                    "reason": self.reason,
                    "observed_identity": self.observed_identity,
                    "result": self.result,
                }
            ),
            "projection_digest": self.projection_digest,
            "pin_digest": self.pin_digest,
        }


class _SyntheticResponderError(Exception):
    """Explicit technical failure of the admitted synthetic responder."""


def _respond(envelope: dict[str, object]) -> tuple[tuple[str, ...] | None, dict[str, object]]:
    """Pure deterministic fixture. No configuration, network, or external effects."""
    return TARGET, {
        "normalized_problem_statement": envelope["problem_statement"],
        "observed_symptoms": [str(envelope["problem_statement"])[:500]],
        "likely_root_cause": "Synthetic fixture: cause unverified",
        "proposed_future_state": "Validate process inputs against the recorded request",
        "recommended_first_action": "Review the captured problem statement",
        "expected_benefit": "A reproducible, traceable assessment",
        "assumptions": ["The captured problem statement is the available evidence"],
        "risks_and_dependencies": ["The synthetic run has no independent process observations"],
        "confidence": "low",
        "approval_required": True,
    }


def _evaluate(
    envelope: dict[str, object],
    runtime: RuntimeSession,
    package: ContextPackage,
) -> tuple[str, str, dict[str, object] | None]:
    try:
        identity, output = _respond(envelope)
    except _SyntheticResponderError:
        return "provider_error", "unobserved", None
    if identity is None:
        return "unobserved_identity", "unobserved", None
    if identity != TARGET:
        return "reported_mismatch", "reported_mismatch", None
    try:
        return (
            "completed",
            "matching",
            handoff(
                output,
                {
                    "task_id": str(runtime.task_id),
                    "package_id": str(package.id),
                    "session_id": str(runtime.id),
                },
            ),
        )
    except (TypeError, ValueError):
        return "invalid_output", "matching", None


def _conclude(
    session: Session, runtime: RuntimeSession, start: RuntimeStartTransition, report: _Report
) -> str:
    if (
        runtime.id != report.session_id
        or runtime.workspace_id != report.workspace_id
        or start.workspace_id != runtime.workspace_id
        or start.session_id != runtime.id
        or start.dispatch_invocation_id != report.invocation_id
        or start.projection_sha256 != report.projection_digest
        or digest(start.e1_pin) != report.pin_digest
    ):
        raise AccessDeniedError()
    actor = ServiceActorContext(
        ALPHA_PRINCIPAL, RUNNER_ORIGIN, CONCLUSION_BASIS, runtime.workspace_id, report.invocation_id
    )
    AuthorizationService().assert_runtime_conclude(
        actor, workspace_id=runtime.workspace_id, invocation_id=report.invocation_id
    )
    now = datetime.now(UTC)
    evidence = report.evidence()
    fact = persistence.find_fact(session, runtime.workspace_id, runtime.id)
    if fact is not None:
        if (
            fact.invocation_id == report.invocation_id
            and fact.principal == actor.principal
            and fact.origin == actor.origin
            and fact.authority_basis == actor.authority_basis
            and fact.effect == _EFFECT
            and fact.expected_version == report.expected_version
            and fact.material_evidence == evidence
            and now < fact.expires_at
            and runtime.phase == "concluded"
            and runtime.disposition is not None
        ):
            return runtime.disposition
        raise AccessDeniedError()
    if runtime.phase != "running" or runtime.state_version != report.expected_version:
        raise AccessDeniedError()
    disposition = "completed" if report.result is not None else "failed"
    runtime.phase = "concluded"
    runtime.disposition = disposition
    runtime.state_version = report.expected_version + 1
    observations = {"synthetic": True, "identity": report.observed_identity}
    persistence.add(
        session,
        RuntimeConclusionTransition(
            workspace_id=runtime.workspace_id,
            session_id=runtime.id,
            from_phase="running",
            to_phase="concluded",
            disposition=disposition,
            reason=report.reason,
            requester_invocation_id=actor.invocation_id,
            effective_principal=actor.principal,
            authority_basis=actor.authority_basis,
            state_version=runtime.state_version,
            observations=observations,
        ),
    )
    if report.result is not None:
        persistence.add(
            session,
            RuntimeOutputHandoff(
                workspace_id=runtime.workspace_id,
                session_id=runtime.id,
                format_version=HANDOFF_VERSION,
                content=report.result,
            ),
        )
    persistence.add(
        session,
        RuntimeConclusionIdempotency(
            workspace_id=runtime.workspace_id,
            session_id=runtime.id,
            invocation_id=actor.invocation_id,
            principal=actor.principal,
            origin=actor.origin,
            authority_basis=actor.authority_basis,
            effect=_EFFECT,
            expected_version=report.expected_version,
            created_at=now,
            expires_at=now + timedelta(hours=24),
            material_evidence=evidence,
        ),
    )
    AuditService.record(
        session,
        subject=runtime,
        action=RUNTIME_SESSION_CONCLUDED,
        content={
            "phase": ["running", "concluded"],
            "disposition": [None, disposition],
            "task_id": [None, str(runtime.task_id)],
            "invocation_id": [None, str(actor.invocation_id)],
        },
        expected_workspace_id=actor.workspace_id,
        service_context=actor,
    )
    task = read_task(session, runtime.workspace_id, runtime.task_id)
    if task is None:
        raise AccessDeniedError()
    EventService.record(
        session,
        event_type=(
            "runtime_session.completed"
            if runtime.disposition == "completed"
            else "runtime_session.failed"
        ),
        subject=runtime,
        task=task,
        workspace_id=actor.workspace_id,
    )
    return disposition


def _execute_bound(session: Session, capability: _DispatchCapability) -> str | None:
    if type(capability) is not _DispatchCapability or not _consume(capability):
        raise AccessDeniedError()
    workspace_id, session_id = capability._workspace_id, capability._session_id
    runtime = persistence.lock_runtime(session, workspace_id, session_id)
    if (
        runtime is None
        or runtime.task_id is None
        or runtime.state_version is None
        or runtime.phase != "running"
    ):
        raise AccessDeniedError()
    bound = persistence.bound_start(session, workspace_id, session_id, runtime.task_id)
    if bound is None:
        raise AccessDeniedError()
    start, package = bound
    AuthorizationService().assert_runtime_execution(
        invocation_id=capability._invocation_id,
        bound_invocation_id=start.dispatch_invocation_id,
        workspace_id=workspace_id,
        resource_workspace_id=runtime.workspace_id,
    )
    definition = start.projection_definition
    try:
        if (
            start.state_version != runtime.state_version
            or not is_executable(start.e1_pin)
            or definition is None
            or start.projection_sha256 is None
            or digest(definition) != start.projection_sha256
        ):
            raise ValueError("unadmitted pin or projection")
        envelope = project(definition, package.format_version, package.content, start.e1_pin)
        pin_digest = digest(start.e1_pin)
    except ValueError:
        log.warning("Synthetic runtime execution refused before dispatch")
        return None
    reason, identity, result = _evaluate(envelope, runtime, package)
    return _conclude(
        session,
        runtime,
        start,
        _Report(
            capability._invocation_id,
            runtime.id,
            workspace_id,
            runtime.state_version,
            start.projection_sha256,
            pin_digest,
            reason,
            identity,
            result,
        ),
    )


def start_and_execute(
    engine: Engine,
    policy: ExecutionPolicy,
    verifier: TokenVerifier,
    *,
    token: str | None,
    request_id: str,
    task_id: UUID,
    request_key: str,
) -> StartReply:
    policy = require_business_policy(policy)
    require_engine(engine, policy)
    invocation_id = uuid4()
    started = _start_attempt(
        engine,
        policy,
        verifier,
        token=token,
        request_id=request_id,
        task_id=task_id,
        request_key=request_key,
        invocation_id=invocation_id,
    )
    reply = replace(started, _workspace_id=None)
    if started.status == StartStatus.STARTED and started.dispatch_invocation_id is None:
        log.warning("Synthetic runtime execution refused: start is non-executable")
        return reply
    if (
        started.status != StartStatus.STARTED
        or started.dispatch_invocation_id != invocation_id
        or started.session_id is None
        or started._workspace_id is None
    ):
        return reply
    capability = _DispatchCapability(started._workspace_id, started.session_id, invocation_id)
    sessions = sessionmaker(
        bind=engine.execution_options(isolation_level="READ COMMITTED"), info={POLICY_KEY: policy}
    )
    with _CAPABILITY_LOCK:
        _CAPABILITIES.add(capability)
    try:
        with sessions.begin() as session:
            disposition = _execute_bound(session, capability)
    except DBAPIError as exc:
        if getattr(exc.orig, "sqlstate", None) != "55P03":
            raise
        log.warning("Synthetic runtime execution refused: session lock busy")
        return reply
    finally:
        with _CAPABILITY_LOCK:
            _CAPABILITIES.discard(capability)
    if disposition is None:
        return reply
    completed = replace(reply, session_phase="concluded", disposition=disposition)
    if disposition != "completed":
        return completed
    continuation = _continue_after_commit(started._workspace_id, started.session_id)
    outcome = _record_result(sessions, continuation)
    recorded = replace(completed, result_id=outcome.result_id, result_state=outcome.state)
    if outcome._fresh is None:
        return recorded
    review = _review_result(sessions, outcome._fresh)
    return replace(
        recorded, review_state=review.state, review_id=review.id, review_outcome=review.outcome
    )
