"""Internal Domain Event writer with slice 4a type and subject admission."""

from collections.abc import Collection
from uuid import UUID
from weakref import ref

from sqlalchemy import event, inspect
from sqlalchemy.orm import InstanceState, Session, SessionTransaction

from app.core.preproduction_guard import require_session
from app.db.base import Base
from app.models.event import EVENT_TYPE_KINDS, Event
from app.models.result import Result
from app.models.runtime_session import RuntimeSession
from app.models.task import Task
from app.repositories import event_repository

_TASK_TRANSACTION = "wp18_event_task_transaction"
_SUBJECT_EVIDENCE = "wp18_event_subject_evidence"
_SUBJECT_FIELDS = ("id", "workspace_id", "task_id")
_ADMITTED_TYPES = frozenset(
    {
        "task.created",
        "task.completed",
        "task.cancelled",
        "runtime_session.started",
        "runtime_session.completed",
        "runtime_session.failed",
        "result.produced",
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


@event.listens_for(Session, "loaded_as_persistent")
@event.listens_for(Session, "pending_to_persistent")
def _remember_subject_evidence(session: Session, instance: object) -> None:
    if type(instance) not in (RuntimeSession, Result):
        return
    state = _event_subject_state(instance)
    transaction = _transaction(session)
    if transaction is not None and all(name in state.dict for name in _SUBJECT_FIELDS):
        values = tuple(state.dict[name] for name in _SUBJECT_FIELDS)
        state.info[_SUBJECT_EVIDENCE] = (ref(transaction), values)


@event.listens_for(RuntimeSession, "refresh")
@event.listens_for(Result, "refresh")
def _remember_subject_refresh(
    subject: RuntimeSession | Result, context: object, attrs: Collection[str] | None
) -> None:
    # A partial refresh cannot certify identity or lineage from a previous transaction.
    if attrs is not None and not all(name in attrs for name in _SUBJECT_FIELDS):
        return
    if (session := _event_subject_state(subject).session) is not None:
        _remember_subject_evidence(session, subject)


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
    state = _event_subject_state(subject)
    evidence = state.info.get(_SUBJECT_EVIDENCE)
    if (
        state.session is not session
        or not state.persistent
        or subject in session.deleted
        or evidence is None
        or evidence[0]() is not transaction
        or any(name not in state.dict for name in _SUBJECT_FIELDS)
        or any(state.attrs[name].history.has_changes() for name in _SUBJECT_FIELDS)
    ):
        raise ValueError("Event subject must have persisted identity in the current transaction")

    values = tuple(state.dict[name] for name in _SUBJECT_FIELDS)
    subject_id, subject_workspace_id, subject_task_id = values
    if (
        values != evidence[1]
        or not isinstance(subject_id, UUID)
        or state.identity != (subject_id,)
        or subject_workspace_id != workspace_id
        or subject_task_id != task_id
    ):
        raise ValueError("Event subject identity, workspace or Task mismatch")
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
        subject_id = _validate_subject(subject, kind, session, transaction, workspace_id, task_id)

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
