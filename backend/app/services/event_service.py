"""Internal A-15 Event writer. Task is the only enabled kind."""

from uuid import UUID
from weakref import ref

from sqlalchemy import event, inspect
from sqlalchemy.orm import Session, SessionTransaction

from app.core.preproduction_guard import require_session
from app.db.base import Base
from app.models.event import EVENT_TYPE_KINDS, Event
from app.models.task import Task
from app.repositories import event_repository

_TASK_TRANSACTION = "wp18_event_task_transaction"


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
        if kind != "Task":
            raise ValueError("Event subject kind is not enabled")

        transaction = _transaction(session)
        if transaction is None or not transaction.is_active:
            raise ValueError("Event recording requires an open caller transaction")
        task_id, _ = _validate_task(task, session, transaction, workspace_id)
        subject_id, stored_workspace_id = _validate_task(
            subject, session, transaction, workspace_id
        )
        if subject_id != task_id:
            raise ValueError("Event subject does not belong to the correlated task")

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
