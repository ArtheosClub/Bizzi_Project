"""Synthetic WP28 writer, callable by the confirmed WP27 continuation only."""

import logging
from dataclasses import dataclass, field
from enum import StrEnum
from threading import Lock
from uuid import UUID, uuid4
from weakref import WeakSet

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.core.actor_context import ServiceActorContext
from app.core.authorization import (
    ALPHA_PRINCIPAL,
    CONCLUSION_BASIS,
    RUNNER_ORIGIN,
    AuthorizationService,
)
from app.core.errors import AccessDeniedError
from app.core.review_witness import _FreshResult, _issue
from app.models.result import RESULT_FORMAT, RESULT_SOURCE_UNIQUE, Result
from app.repositories import result_repository as store
from app.repositories.context_source_repository import read_task
from app.services.audit_actions import RESULT_RECORDED
from app.services.audit_service import AuditService
from app.services.event_service import EventService
from app.services.runtime_contracts import HANDOFF_VERSION, digest, handoff

log = logging.getLogger(__name__)


class ResultState(StrEnum):
    RECORDED = "recorded"
    ABSENT = "absent"
    UNKNOWN = "unknown"


@dataclass(frozen=True, slots=True)
class RecordingOutcome:
    state: ResultState
    result_id: UUID | None = None
    _fresh: _FreshResult | None = field(default=None, repr=False, compare=False)


@dataclass(frozen=True, eq=False, slots=True, weakref_slot=True)
class _Continuation:
    workspace_id: UUID
    session_id: UUID
    invocation_id: UUID


_ISSUED: WeakSet[_Continuation] = WeakSet()
_LOCK = Lock()


def _continue_after_commit(workspace_id: UUID, session_id: UUID) -> _Continuation:
    """Called exclusively by the confirmed fresh-completion branch of WP27."""
    continuation = _Continuation(workspace_id, session_id, uuid4())
    with _LOCK:
        _ISSUED.add(continuation)
    return continuation


@dataclass(frozen=True, slots=True)
class _BoundHandoff:
    task_id: UUID
    agent_definition_id: UUID
    content: dict[str, object]
    content_sha256: str
    actor: ServiceActorContext


def _read_bound(db: Session, continuation: _Continuation, *, lock: bool) -> _BoundHandoff:
    runtime = store.source(db, continuation.workspace_id, continuation.session_id, lock=lock)
    if (
        runtime is None
        or runtime.workspace_id != continuation.workspace_id
        or runtime.phase != "concluded"
        or runtime.disposition != "completed"
        or runtime.task_id is None
        or runtime.agent_definition_id is None
    ):
        raise AccessDeniedError()
    facts = store.source_facts(db, runtime)
    if facts is None:
        raise AccessDeniedError()
    start, output = facts
    references = {
        "task_id": str(runtime.task_id),
        "session_id": str(runtime.id),
        "package_id": str(start.package_id),
    }
    if (
        start.e1_pin.get("agent_definition_id") != str(runtime.agent_definition_id)
        or output.format_version != HANDOFF_VERSION
        or any(output.content.get(key) != value for key, value in references.items())
    ):
        raise AccessDeniedError()
    content = handoff(output.content, references)
    actor = ServiceActorContext(
        ALPHA_PRINCIPAL,
        RUNNER_ORIGIN,
        CONCLUSION_BASIS,
        runtime.workspace_id,
        continuation.invocation_id,
    )
    AuthorizationService().assert_result_record(
        actor,
        workspace_id=runtime.workspace_id,
        invocation_id=continuation.invocation_id,
        phase=runtime.phase,
        disposition=runtime.disposition,
    )
    return _BoundHandoff(
        runtime.task_id, runtime.agent_definition_id, content, digest(content), actor
    )


def _lookup(db: Session, continuation: _Continuation, bound: _BoundHandoff) -> UUID | None:
    existing = store.find(db, continuation.workspace_id, continuation.session_id)
    if existing is None:
        return None
    if (
        existing.format_version != RESULT_FORMAT
        or existing.task_id != bound.task_id
        or existing.agent_definition_id != bound.agent_definition_id
        or existing.workspace_id != bound.actor.workspace_id
        or existing.source_session_id != continuation.session_id
        or existing.content_sha256 != bound.content_sha256
        or digest(existing.content) != existing.content_sha256
        or existing.content != bound.content
    ):
        raise AccessDeniedError()
    return existing.id


def _insert(db: Session, continuation: _Continuation, bound: _BoundHandoff) -> UUID:
    result = Result(
        workspace_id=bound.actor.workspace_id,
        task_id=bound.task_id,
        source_session_id=continuation.session_id,
        agent_definition_id=bound.agent_definition_id,
        format_version=RESULT_FORMAT,
        content=bound.content,
        content_sha256=bound.content_sha256,
        recording_invocation_id=bound.actor.invocation_id,
        recorder_principal=bound.actor.principal,
        recorder_origin=bound.actor.origin,
        authority_basis=bound.actor.authority_basis,
    )
    store.add(db, result)
    AuditService.record(
        db,
        subject=result,
        action=RESULT_RECORDED,
        expected_workspace_id=bound.actor.workspace_id,
        service_context=bound.actor,
        content={
            "result_id": [None, str(result.id)],
            "source_session_id": [None, str(result.source_session_id)],
            "content_sha256": [None, result.content_sha256],
        },
    )
    task = read_task(db, bound.actor.workspace_id, bound.task_id)
    if task is None:
        raise AccessDeniedError()
    EventService.record(
        db,
        event_type="result.produced",
        subject=result,
        task=task,
        workspace_id=bound.actor.workspace_id,
    )
    return result.id


def _resolve(sessions: sessionmaker[Session], continuation: _Continuation) -> RecordingOutcome:
    try:
        with sessions.begin() as db:
            db.execute(text("SET TRANSACTION READ ONLY"))
            bound = _read_bound(db, continuation, lock=False)
            result_id = _lookup(db, continuation, bound)
    except Exception:
        log.warning("Synthetic Result outcome lookup could not establish a match")
        return RecordingOutcome(ResultState.UNKNOWN)
    if result_id is None:
        return RecordingOutcome(ResultState.UNKNOWN)
    return RecordingOutcome(ResultState.RECORDED, result_id)


def _record_result(
    sessions: sessionmaker[Session], continuation: _Continuation
) -> RecordingOutcome:
    with _LOCK:
        if type(continuation) is not _Continuation or continuation not in _ISSUED:
            raise AccessDeniedError()
        _ISSUED.remove(continuation)

    phase = "read"
    try:
        with sessions() as db:
            bound = _read_bound(db, continuation, lock=True)
            result_id = _lookup(db, continuation, bound)
            if result_id is not None:
                return RecordingOutcome(ResultState.RECORDED, result_id)
            phase = "insert"
            result_id = _insert(db, continuation, bound)
            phase = "commit"
            db.commit()
    except IntegrityError as exc:
        name = getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
        if phase == "insert" and name == RESULT_SOURCE_UNIQUE:
            return _resolve(sessions, continuation)
        if phase == "commit":
            return _resolve(sessions, continuation)
        log.warning("Synthetic Result insert refused by a persistence constraint")
        return RecordingOutcome(ResultState.ABSENT)
    except Exception:
        if phase == "commit":
            return _resolve(sessions, continuation)
        if phase == "read":
            log.warning("Synthetic Result recording could not establish an authorized match")
            return RecordingOutcome(ResultState.UNKNOWN)
        log.warning("Synthetic Result transaction rolled back before commit")
        if phase == "insert":
            observed = _resolve(sessions, continuation)
            if observed.state == ResultState.RECORDED:
                return observed
        return RecordingOutcome(ResultState.ABSENT)
    return RecordingOutcome(
        ResultState.RECORDED,
        result_id,
        _issue(result_id, continuation.workspace_id, continuation.invocation_id),
    )
