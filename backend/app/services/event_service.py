"""Internal Domain Event writer with Block 5 type admission and scoped fact validation."""

from collections.abc import Collection
from uuid import UUID
from weakref import ref

from sqlalchemy import event, inspect
from sqlalchemy.orm import InstanceState, Session, SessionTransaction

from app.core.preproduction_guard import require_session
from app.db.base import Base
from app.models.decision import Decision
from app.models.event import EVENT_TYPE_KINDS, Event
from app.models.result import Result
from app.models.result_review import ResultReview
from app.models.runtime_session import RuntimeSession
from app.models.task import Task
from app.repositories import event_repository

_TASK_TRANSACTION = "wp18_event_task_transaction"
_SUBJECT_EVIDENCE = "wp18_event_subject_evidence"
_INSERT_EVIDENCE = "wp18_event_insert_evidence"
_SUBJECT_FIELDS: dict[type[object], tuple[str, ...]] = {
    RuntimeSession: ("id", "workspace_id", "task_id"),
    Result: ("id", "workspace_id", "task_id", "content_sha256"),
    ResultReview: (
        "id",
        "workspace_id",
        "task_id",
        "result_id",
        "outcome",
        "result_content_sha256",
    ),
    Decision: ("id", "workspace_id", "basis_result_id", "basis_review_id", "outcome"),
}
_REVIEW_OUTCOME = {"result.review_passed": "passed", "result.review_failed": "failed"}
_DECISION_OUTCOME = {
    "decision.approved": "approve",
    "decision.rejected": "reject",
    "decision.rework_requested": "rework",
}
_ADMITTED_TYPES = frozenset(
    {
        "task.created",
        "task.completed",
        "task.cancelled",
        "runtime_session.started",
        "runtime_session.completed",
        "runtime_session.failed",
        "result.produced",
        *_REVIEW_OUTCOME,
        *_DECISION_OUTCOME,
    }
)


def _transaction(session: Session) -> SessionTransaction | None:
    return session.get_nested_transaction() or session.get_transaction()


@event.listens_for(Session, "loaded_as_persistent")
@event.listens_for(Session, "pending_to_persistent")
def _remember_task_transaction(session: Session, instance: object) -> None:
    # A persistent identity alone can still be cached from an earlier transaction.
    if type(instance) is Task and (transaction := _transaction(session)) is not None:
        inspect(instance).info[_TASK_TRANSACTION] = ref(transaction)


@event.listens_for(Task, "refresh")
def _remember_task_refresh(target: Task, context: object, attrs: object) -> None:
    if (session := inspect(target).session) is not None:
        _remember_task_transaction(session, target)


@event.listens_for(Session, "after_flush")
def _remember_flushed_tasks(session: Session, context: object) -> None:
    for instance in session.dirty:
        _remember_task_transaction(session, instance)


def _event_subject_state(subject: object) -> InstanceState[Base]:
    state = inspect(subject, raiseerr=False)
    if not isinstance(state, InstanceState):
        raise ValueError("Event subject must be a mapped instance")
    return state


def _capture_subject(session: Session, instance: object, *, inserted: bool = False) -> None:
    fields = _SUBJECT_FIELDS.get(type(instance))
    transaction = _transaction(session)
    if fields is None or transaction is None:
        return
    state = _event_subject_state(instance)
    if all(name in state.dict for name in fields):
        evidence = (ref(transaction), tuple(state.dict[name] for name in fields))
        state.info[_SUBJECT_EVIDENCE] = evidence
        if inserted and type(instance) in (ResultReview, Decision):
            state.info[_INSERT_EVIDENCE] = evidence


@event.listens_for(Session, "loaded_as_persistent")
def _remember_subject_read(session: Session, instance: object) -> None:
    _capture_subject(session, instance)


@event.listens_for(Session, "pending_to_persistent")
def _remember_subject_insert(session: Session, instance: object) -> None:
    _capture_subject(session, instance, inserted=True)


@event.listens_for(RuntimeSession, "refresh")
@event.listens_for(Result, "refresh")
@event.listens_for(ResultReview, "refresh")
@event.listens_for(Decision, "refresh")
def _remember_subject_refresh(
    subject: Base, context: object, attrs: Collection[str] | None
) -> None:
    # Refresh updates read evidence only; it cannot establish a fresh insert.
    fields = _SUBJECT_FIELDS[type(subject)]
    if attrs is not None and not all(name in attrs for name in fields):
        return
    if (session := _event_subject_state(subject).session) is not None:
        _capture_subject(session, subject)


def _validate_task(
    instance: Base, session: Session, transaction: SessionTransaction, workspace_id: UUID
) -> tuple[UUID, UUID]:
    if type(instance) is not Task:
        raise ValueError("Event subject and correlated task must be exact Task instances")
    state = inspect(instance)
    marker = state.info.get(_TASK_TRANSACTION)
    if (
        state.session is not session
        or not state.persistent
        or instance in session.deleted
        or marker is None
        or marker() is not transaction
        or state.identity is None
    ):
        raise ValueError("Event task must be persistent in the caller's current transaction")

    # Unflushed key or workspace edits cannot stand in for persisted identity.
    if state.attrs.id.history.has_changes() or state.attrs.workspace_id.history.has_changes():
        raise ValueError("Event task identity and workspace must be persisted")
    (task_id,) = state.identity
    if not isinstance(task_id, UUID) or instance.workspace_id != workspace_id:
        raise ValueError("Event task workspace or identity mismatch")
    return task_id, instance.workspace_id


def _validate_evidence(
    subject: Base,
    session: Session,
    transaction: SessionTransaction,
    workspace_id: UUID,
    *,
    fresh: bool = False,
) -> UUID:
    state = _event_subject_state(subject)
    fields = _SUBJECT_FIELDS[type(subject)]
    read = state.info.get(_SUBJECT_EVIDENCE)
    if (
        state.session is not session
        or not state.persistent
        or subject in session.deleted
        or read is None
        or read[0]() is not transaction
        or any(name not in state.dict for name in fields)
        or any(state.attrs[name].history.has_changes() for name in fields)
    ):
        raise ValueError("Event subject must have persisted identity in the current transaction")

    values = tuple(state.dict[name] for name in fields)
    subject_id, subject_workspace_id = values[:2]
    if (
        values != read[1]
        or not isinstance(subject_id, UUID)
        or state.identity != (subject_id,)
        or subject_workspace_id != workspace_id
    ):
        raise ValueError("Event subject identity or workspace mismatch")

    if fresh:
        inserted = state.info.get(_INSERT_EVIDENCE)
        if inserted is None or inserted[0]() is not transaction or inserted[1] != values:
            raise ValueError("Event fact must be freshly inserted in the current transaction")
    return subject_id


def _validate_subject(
    subject: Base,
    kind: str,
    session: Session,
    transaction: SessionTransaction,
    workspace_id: UUID,
    task_id: UUID,
) -> UUID:
    if kind == "Task":
        subject_id, _ = _validate_task(subject, session, transaction, workspace_id)
        if subject_id != task_id:
            raise ValueError("Event subject does not belong to the correlated task")
        return subject_id

    expected_type = RuntimeSession if kind == "RuntimeSession" else Result
    if type(subject) is not expected_type:
        raise ValueError("Event subject must be the exact type for the admitted Event")
    subject_id = _validate_evidence(subject, session, transaction, workspace_id)
    if subject.task_id != task_id:
        raise ValueError("Event subject Task mismatch")
    return subject_id


def _validate_review(
    result: Result,
    review: ResultReview,
    task_id: UUID,
    outcome: str,
) -> None:
    if (
        review.result_id != result.id
        or review.task_id != task_id
        or review.outcome != outcome
        or review.result_content_sha256 != result.content_sha256
    ):
        raise ValueError("Event Review does not match the certified Result, Task and outcome")


def _validate_decision(
    decision: Decision,
    basis: tuple[Result, ResultReview],
    session: Session,
    transaction: SessionTransaction,
    workspace_id: UUID,
    task_id: UUID,
    outcome: str,
) -> UUID:
    result, review = basis
    subject_id = _validate_evidence(decision, session, transaction, workspace_id, fresh=True)
    _validate_evidence(review, session, transaction, workspace_id)
    _validate_evidence(result, session, transaction, workspace_id)
    _validate_review(result, review, task_id, "passed")
    if (
        decision.basis_result_id != result.id
        or decision.basis_review_id != review.id
        or result.task_id != task_id
        or decision.outcome != outcome
    ):
        raise ValueError("Event Decision disagrees with certified basis, Task or outcome")
    return subject_id


class EventService:
    """Record one internal Event inside the owning mutation's transaction."""

    @staticmethod
    def record(
        session: Session,
        *,
        event_type: str,
        subject: Base,
        task: Task,
        workspace_id: UUID,
        review: ResultReview | None = None,
        basis: tuple[Result, ResultReview] | None = None,
    ) -> None:
        """Raise on refusal so the owning caller can roll back the whole mutation."""
        require_session(session)
        if not isinstance(workspace_id, UUID):
            raise ValueError("Event recording requires a trusted workspace")
        kind = EVENT_TYPE_KINDS.get(event_type)
        if kind is None:
            raise ValueError("Unknown Event type")
        if event_type not in _ADMITTED_TYPES:
            raise ValueError("Event type is not enabled")

        transaction = _transaction(session)
        if transaction is None or not transaction.is_active:
            raise ValueError("Event recording requires an open caller transaction")
        task_id, stored_workspace_id = _validate_task(task, session, transaction, workspace_id)
        if event_type in _DECISION_OUTCOME:
            if (
                type(subject) is not Decision
                or review is not None
                or type(basis) is not tuple
                or len(basis) != 2
                or type(basis[0]) is not Result
                or type(basis[1]) is not ResultReview
            ):
                raise ValueError("Decision Event requires only the exact Result and Review basis")
            subject_id = _validate_decision(
                subject,
                basis,
                session,
                transaction,
                stored_workspace_id,
                task_id,
                _DECISION_OUTCOME[event_type],
            )
        elif event_type in _REVIEW_OUTCOME:
            if type(subject) is not Result or type(review) is not ResultReview or basis is not None:
                raise ValueError("Review Event requires only the exact fresh Review")
            subject_id = _validate_subject(
                subject, kind, session, transaction, stored_workspace_id, task_id
            )
            _validate_evidence(review, session, transaction, stored_workspace_id, fresh=True)
            _validate_review(subject, review, task_id, _REVIEW_OUTCOME[event_type])
        else:
            if review is not None or basis is not None:
                raise ValueError("Event type does not accept Review or Decision basis evidence")
            subject_id = _validate_subject(
                subject, kind, session, transaction, stored_workspace_id, task_id
            )

        event_repository.insert(
            session,
            Event(
                workspace_id=stored_workspace_id,
                event_type=event_type,
                task_id=task_id,
                subject_kind=kind,
                subject_id=subject_id,
            ),
        )
