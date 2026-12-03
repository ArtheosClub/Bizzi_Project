"""A-24 synthetic-only, synchronous start. There is no execution boundary call."""

import json
import logging
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from hashlib import sha256
from uuid import UUID

from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.core.actor_context import ActorContext
from app.core.authentication import TokenVerifier
from app.core.authorization import AuthorizationService
from app.core.errors import AccessDeniedError
from app.core.preproduction_guard import (
    POLICY_KEY,
    ExecutionPolicy,
    require_business_policy,
    require_engine,
)
from app.models.context_package import CONTEXT_FORMAT
from app.models.runtime_session import RuntimeSession
from app.models.runtime_start import (
    START_CONTRACT,
    START_KEY_CONSTRAINT,
    RuntimeStartIdempotency,
    RuntimeStartTransition,
)
from app.models.task import Task
from app.repositories import agent_definition_repository as definitions
from app.repositories import runtime_start_repository as start
from app.repositories.synthetic_resolution_repository import resolve
from app.repositories.workspace_repository import lock_for_runtime_configuration
from app.services.audit_actions import RUNTIME_SESSION_STARTED
from app.services.audit_service import AuditService, validate_actor
from app.services.context_assembly import assemble
from app.services.context_package_service import create_package
from app.services.context_source_reader import ContextSource, _read_exact_source_with_task
from app.services.event_service import EventService
from app.services.identity_service import IdentityService
from app.services.runtime_contracts import (
    Selector,
    default_projection,
    digest,
    is_executable,
    project,
)

log = logging.getLogger(__name__)
OWNER_BASIS = "q07_workspace_owner"
START_OPERATION = "runtime_session.start"
EXECUTABLE_START_CONTRACT = "runtime_session.start/v2"


class StartStatus(StrEnum):
    STARTED = "started"
    REPLAY = "replay"
    CONFLICT = "conflict"
    EXPIRED = "expired"
    PENDING = "pending"
    NO_DURABLE_RESULT = "no_durable_result"
    REFUSED = "refused"


@dataclass(frozen=True)
class StartReply:
    status: StartStatus
    session_id: UUID | None = None
    package_id: UUID | None = None
    session_phase: str | None = None
    package_state: str | None = None
    disposition: str | None = None
    dispatch_invocation_id: UUID | None = None
    result_id: UUID | None = None
    result_state: str | None = None
    review_state: str = "not_attempted"
    review_id: UUID | None = None
    review_outcome: str | None = None
    _workspace_id: UUID | None = field(default=None, repr=False, compare=False)


def _check_owner(session: Session, actor: ActorContext) -> None:
    try:
        validate_actor(session, actor, actor.workspace_id)
    except ValueError as exc:
        raise AccessDeniedError() from exc


def _check_mutation_admissions(session: Session, actor: ActorContext) -> None:
    # Separate S4a/S4b grants share the exact same Q07 principal policy.
    _check_owner(session, actor)  # S4a, start
    _check_owner(session, actor)  # S4b, package creation


def _key(actor: ActorContext, request_key: str) -> int:
    scope = json.dumps([str(actor.workspace_id), str(actor.actor_id), request_key])
    return int.from_bytes(sha256(scope.encode()).digest()[:8], "big", signed=True)


def _clock() -> datetime:
    return datetime.now(UTC)


def _lookup(session: Session, actor: ActorContext, key: str, task_id: UUID) -> StartReply | None:
    fact = start.find_fact(session, actor, key)
    if fact is None:
        return None
    if _clock() >= fact.expires_at:
        return StartReply(StartStatus.EXPIRED)
    if (
        fact.task_id != task_id
        or fact.membership_id != actor.membership_id
        or fact.authority_basis != OWNER_BASIS
        or fact.operation != START_OPERATION
        or fact.effect_version not in (START_CONTRACT, EXECUTABLE_START_CONTRACT)
        or fact.material_evidence != {}
    ):
        return StartReply(StartStatus.CONFLICT)
    _check_owner(session, actor)  # S4d, replay read only
    AuthorizationService().assert_runtime_start_replay(
        actor, workspace_id=fact.workspace_id, requester_id=fact.requester_id
    )
    reply = start.read_reply(session, actor.workspace_id, fact.session_id, task_id)
    if reply is None:
        raise AccessDeniedError()
    return StartReply(
        StartStatus.REPLAY,
        fact.session_id,
        reply[0],
        reply[1],
        "frozen",
        reply[2],
        reply[3],
        result_id=reply[4],
    )


def _fresh_start(
    session: Session,
    actor: ActorContext,
    task_id: UUID,
    request_key: str,
    invocation_id: UUID | None,
) -> StartReply:
    workspace = actor.workspace_id
    if not lock_for_runtime_configuration(session, workspace):
        raise AccessDeniedError()
    if not start.lock_authority(session, actor):
        raise AccessDeniedError()
    _check_mutation_admissions(session, actor)
    replay = _lookup(session, actor, request_key, task_id)
    if replay is not None:
        return replay

    selected = definitions.active_ids(session, workspace)
    if len(selected) != 1 or not definitions.lock_active(session, workspace, selected[0]):
        return StartReply(StartStatus.REFUSED)
    source, task = _read_exact_source_with_task(session, actor, task_id)
    if source.task_id != task_id or source.task_phase != "active":
        return StartReply(StartStatus.REFUSED)
    content, present = assemble(source)
    model = resolve(session, workspace, selected[0])
    if (
        model is None
        or source.task_id != task_id
        or source.task_phase != "active"
        or definitions.active_ids(session, workspace) != selected
        or start.has_running(session, workspace, task_id)
    ):
        return StartReply(StartStatus.REFUSED)
    _check_mutation_admissions(session, actor)
    return _write_start(
        session,
        actor,
        selected[0],
        model,
        source,
        task,
        content,
        present,
        request_key,
        invocation_id,
    )


def _write_start(
    session: Session,
    actor: ActorContext,
    agent_id: UUID,
    model: Selector,
    source: ContextSource,
    task: Task,
    content: dict[str, object],
    present: tuple[str, ...],
    request_key: str,
    invocation_id: UUID | None,
) -> StartReply:
    workspace = actor.workspace_id
    kind, provider_key, model_key, release = model
    pin: dict[str, object] = {
        "agent_definition_id": str(agent_id),
        "provider_kind": kind,
        "provider_key": provider_key,
        "model_key": model_key,
        "model_release": release,
        "configuration": {},
    }
    definition = default_projection()
    try:
        project(definition, CONTEXT_FORMAT, content, pin)
        definition_digest = digest(definition)
    except ValueError:
        return StartReply(StartStatus.REFUSED)
    eligible = is_executable(pin)
    if eligible and invocation_id is None:
        return StartReply(StartStatus.REFUSED)
    binding = invocation_id if eligible else None
    attempt_seq = start.latest_attempt_seq(session, workspace, source.task_id) + 1
    package_id = create_package(session, actor, source, content, present)
    runtime = RuntimeSession(
        workspace_id=workspace,
        task_id=source.task_id,
        agent_definition_id=agent_id,
        phase="running",
        state_version=1,
    )
    start.add(session, runtime)
    start.add(
        session,
        RuntimeStartTransition(
            workspace_id=workspace,
            session_id=runtime.id,
            package_id=package_id,
            task_id=runtime.task_id,
            task_attempt_seq=attempt_seq,
            to_phase="running",
            reason="human_requested_start",
            request_id=actor.request_id,
            authority_basis=OWNER_BASIS,
            requester_id=actor.actor_id,
            effective_actor_id=actor.actor_id,
            state_version=1,
            e1_pin=pin,
            projection_definition=definition,
            projection_sha256=definition_digest,
            dispatch_invocation_id=binding,
        ),
    )
    audit_content = {"package_id": [None, str(package_id)], "phase": [None, runtime.phase]}
    if binding is not None:
        audit_content["dispatch_invocation_id"] = [None, str(binding)]
    AuditService.record(
        session,
        subject=runtime,
        action=RUNTIME_SESSION_STARTED,
        content=audit_content,
        expected_workspace_id=workspace,
        actor_context=actor,
    )
    EventService.record(
        session,
        event_type="runtime_session.started",
        subject=runtime,
        task=task,
        workspace_id=workspace,
    )
    now = _clock()
    start.add(
        session,
        RuntimeStartIdempotency(
            workspace_id=workspace,
            requester_id=actor.actor_id,
            membership_id=actor.membership_id,
            authority_basis=OWNER_BASIS,
            request_key=request_key,
            task_id=source.task_id,
            operation=START_OPERATION,
            effect_version=EXECUTABLE_START_CONTRACT,
            created_at=now,
            expires_at=now + timedelta(hours=24),
            material_evidence={},
            session_id=runtime.id,
        ),
    )
    return StartReply(
        StartStatus.STARTED,
        runtime.id,
        package_id,
        "running",
        "frozen",
        dispatch_invocation_id=binding,
        _workspace_id=workspace,
    )


def _lookup_only(session: Session, actor: ActorContext, key: str, task_id: UUID) -> StartReply:
    _check_mutation_admissions(session, actor)
    return _lookup(session, actor, key, task_id) or StartReply(StartStatus.NO_DURABLE_RESULT)


def _execute(
    sessions: sessionmaker[Session],
    actor: ActorContext,
    task_id: UUID,
    request_key: str,
    invocation_id: UUID | None,
) -> StartReply:
    lock_key = _key(actor, request_key)
    waiting = False
    try:
        with sessions.begin() as session:
            if start.try_key(session, lock_key):
                return _fresh_start(session, actor, task_id, request_key, invocation_id)
            waiting = True
            start.wait_key(session, lock_key)
            waiting = False
            return _lookup_only(session, actor, request_key, task_id)
    except IntegrityError as exc:
        diagnostic = getattr(exc.orig, "diag", None)
        if getattr(diagnostic, "constraint_name", None) != START_KEY_CONSTRAINT:
            return StartReply(StartStatus.REFUSED)
        with sessions.begin() as session:
            session.execute(text("SET TRANSACTION READ ONLY"))
            return _lookup_only(session, actor, request_key, task_id)
    except DBAPIError as exc:
        if not waiting or getattr(exc.orig, "sqlstate", None) != "55P03":
            raise
        with sessions.begin() as session:
            session.execute(text("SET TRANSACTION READ ONLY"))
            _check_mutation_admissions(session, actor)
            return StartReply(StartStatus.PENDING)


def _start_attempt(
    engine: Engine,
    policy: ExecutionPolicy,
    verifier: TokenVerifier,
    *,
    token: str | None,
    request_id: str,
    task_id: UUID,
    request_key: str,
    invocation_id: UUID | None,
) -> StartReply:
    policy = require_business_policy(policy)
    require_engine(engine, policy)
    sessions = sessionmaker(
        bind=engine.execution_options(isolation_level="READ COMMITTED"),
        info={POLICY_KEY: policy},
    )
    try:
        with sessions.begin() as session:
            actor = IdentityService(session, verifier).resolve_actor_context(token, request_id)
            _check_mutation_admissions(session, actor)
        if not request_key or len(request_key) > 256 or "\0" in request_key:
            return StartReply(StartStatus.REFUSED)
        return _execute(sessions, actor, task_id, request_key, invocation_id)
    except AccessDeniedError:
        # Keep the refusal signal uniform, with no Task, key, content or scope details.
        log.warning("Synthetic runtime start denied")
        raise


def start_attempt(
    engine: Engine,
    policy: ExecutionPolicy,
    verifier: TokenVerifier,
    *,
    token: str | None,
    request_id: str,
    task_id: UUID,
    request_key: str,
) -> StartReply:
    """Existing no-call entry. It never issues dispatch authority."""
    reply = _start_attempt(
        engine,
        policy,
        verifier,
        token=token,
        request_id=request_id,
        task_id=task_id,
        request_key=request_key,
        invocation_id=None,
    )
    return replace(reply, _workspace_id=None)
