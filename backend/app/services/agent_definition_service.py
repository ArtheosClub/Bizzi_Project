"""WP14 owner-only creation. See the A-19 row and Amendment Approval Record
in 50_IMPLEMENTATION/MVP_WORK_PACKAGE_PLAN.md for the Q07 operation.

Only the synthetic test suite may invoke this service until a human request
boundary is separately admitted.
"""

from uuid import UUID

from sqlalchemy.orm import Session

from app.core.actor_context import ActorContext
from app.core.errors import AccessDeniedError
from app.core.preproduction_guard import require_session
from app.models.agent_definition import PHASE_ACTIVE, AgentDefinition
from app.repositories import agent_definition_repository
from app.repositories.workspace_repository import lock_for_runtime_configuration
from app.services.audit_actions import AGENT_DEFINITION_CREATED
from app.services.audit_service import AuditService, validate_actor


def create_agent_definition(session: Session, *, actor_context: ActorContext) -> UUID:
    """Stage an active definition and its audit. The caller ends the transaction."""
    require_session(session)
    if actor_context is None:
        raise AccessDeniedError()
    workspace_id = actor_context.workspace_id
    if not lock_for_runtime_configuration(session, workspace_id):
        raise AccessDeniedError()
    try:
        # Re-read persisted ownership and attribution before any mutation.
        validate_actor(session, actor_context, workspace_id)
    except ValueError as exc:
        raise AccessDeniedError() from exc

    definition = AgentDefinition(
        workspace_id=workspace_id, owner_id=actor_context.actor_id, phase=PHASE_ACTIVE
    )
    agent_definition_repository.add(session, definition)
    AuditService.record(
        session,
        subject=definition,
        action=AGENT_DEFINITION_CREATED,
        content={
            "workspace_id": [None, str(definition.workspace_id)],
            "owner_id": [None, str(definition.owner_id)],
            "phase": [None, definition.phase],
        },
        expected_workspace_id=workspace_id,
        actor_context=actor_context,
    )
    return definition.id
