"""Task-owned effect of the exact authorized slice 3b request."""

from uuid import UUID

from sqlalchemy.orm import Session

from app.core.actor_context import ActorContext
from app.core.errors import AccessDeniedError
from app.models.decision import Decision
from app.models.task import Task
from app.models.task_outcome import TaskOutcomeRecord
from app.repositories import decision_repository as store
from app.services.audit_actions import TASK_OUTCOME_RECORDED
from app.services.audit_service import AuditService, task_outcome_audit_content, validate_actor
from app.services.event_service import EventService

EFFECT_BY_OUTCOME = {"approve": "complete", "reject": "cancel", "rework": "keep_active_rework"}
_TERMINAL_EVENTS = {"completed": "task.completed", "cancelled": "task.cancelled"}
OUTCOME_FACT = {
    "complete": ("completed", "completed"),
    "cancel": ("cancelled", "cancelled"),
    "keep_active_rework": ("rework_requested", "active"),
}


def _chain_head(records: list[TaskOutcomeRecord]) -> TaskOutcomeRecord | None:
    if not records:
        return None
    by_id = {record.id: record for record in records}
    previous = {record.previous_record_id for record in records if record.previous_record_id}
    roots = [record for record in records if record.previous_record_id is None]
    heads = by_id.keys() - previous
    if len(roots) != 1 or len(heads) != 1 or not previous <= by_id.keys():
        raise AccessDeniedError()
    head = by_id[next(iter(heads))]
    visited: set[UUID] = set()
    current = head
    while current.previous_record_id is not None:
        if current.id in visited:
            raise AccessDeniedError()
        visited.add(current.id)
        predecessor = by_id[current.previous_record_id]
        if (
            predecessor.workspace_id != head.workspace_id
            or predecessor.task_id != head.task_id
            or predecessor.basis_attempt_seq >= current.basis_attempt_seq
            or predecessor.phase_after != current.phase_before
        ):
            raise AccessDeniedError()
        current = predecessor
    if current.id != roots[0].id or len(visited) + 1 != len(records):
        raise AccessDeniedError()
    return head


def _record_task_outcome(
    db: Session,
    actor: ActorContext,
    task: Task,
    decision: Decision,
    task_effect: str,
    attempt_seq: int,
    head: TaskOutcomeRecord | None,
) -> TaskOutcomeRecord:
    validate_actor(db, actor, task.workspace_id, operation="task.record_outcome")
    if (
        task.phase != "active"
        or decision.workspace_id != task.workspace_id
        or decision.decided_by_actor_id != actor.actor_id
        or decision.decided_by_membership_id != actor.membership_id
        or EFFECT_BY_OUTCOME.get(decision.outcome) != task_effect
        or (head is not None and head.basis_attempt_seq >= attempt_seq)
    ):
        raise AccessDeniedError()
    kind, phase_after = OUTCOME_FACT[task_effect]
    record = TaskOutcomeRecord(
        workspace_id=task.workspace_id,
        task_id=task.id,
        previous_record_id=head.id if head else None,
        kind=kind,
        phase_before=task.phase,
        phase_after=phase_after,
        basis_decision_id=decision.id,
        basis_attempt_seq=attempt_seq,
        actor_id=actor.actor_id,
        membership_id=actor.membership_id,
    )
    if task.phase != phase_after:
        task.phase = phase_after
    store.add(db, record)
    AuditService.record(
        db,
        subject=task,
        action=TASK_OUTCOME_RECORDED,
        expected_workspace_id=actor.workspace_id,
        actor_context=actor,
        outcome_record=record,
        content=task_outcome_audit_content(record),
    )
    if (event_type := _TERMINAL_EVENTS.get(record.kind)) is not None:
        EventService.record(
            db,
            event_type=event_type,
            subject=task,
            task=task,
            workspace_id=actor.workspace_id,
        )
    return record
