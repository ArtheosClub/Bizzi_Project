"""S4c exact-source precondition, exercised independently of WP25."""

from uuid import uuid4

import pytest

from app.core.actor_context import ActorContext
from app.core.errors import AccessDeniedError
from app.models import Task, User, Workspace, WorkspaceMembership
from app.schemas.business_request_intake import BusinessRequestInput
from app.services.business_request_intake_service import BusinessRequestIntakeService
from app.services.context_source_reader import read_exact_source


def test_a20_origin_and_original_values(identity_db, owner_graph):
    user, workspace, membership = owner_graph
    actor = ActorContext(user.id, workspace.id, membership.id, "s4c")
    task_id = BusinessRequestIntakeService.create(
        identity_db,
        actor_context=actor,
        content=BusinessRequestInput(problem_statement="  exact values  ", approval_required=False),
    )
    bound = read_exact_source(identity_db, actor, task_id)
    assert bound.task_id == task_id
    assert bound.source_id == identity_db.get(Task, task_id).source_object_id
    assert bound.source_kind == "business_request"
    assert bound.problem_statement == "  exact values  "
    assert bound.approval_required is False
    assert bound.business_area is None
    assert bound.created_at.tzinfo is not None


def test_absent_task_and_foreign_r9_are_denied(identity_db, owner_graph):
    user, workspace, membership = owner_graph
    actor = ActorContext(user.id, workspace.id, membership.id, "s4c")
    task_id = BusinessRequestIntakeService.create(
        identity_db, actor_context=actor, content=BusinessRequestInput(problem_statement="request")
    )
    foreign_owner = User(id=uuid4())
    identity_db.add(foreign_owner)
    identity_db.flush()
    foreign_workspace = Workspace(id=uuid4(), name="Other", owner_id=foreign_owner.id)
    identity_db.add(foreign_workspace)
    identity_db.flush()
    foreign = Task(
        workspace_id=foreign_workspace.id,
        source_object_id=identity_db.get(Task, task_id).source_object_id,
    )
    identity_db.add(foreign)
    identity_db.flush()
    for refused_id in (uuid4(), foreign.id):
        with pytest.raises(AccessDeniedError):
            read_exact_source(identity_db, actor, refused_id)
    foreign_membership = WorkspaceMembership(
        workspace_id=foreign_workspace.id, user_id=foreign_owner.id, role="owner"
    )
    identity_db.add(foreign_membership)
    identity_db.flush()
    foreign_context = ActorContext(
        foreign_owner.id, foreign_workspace.id, foreign_membership.id, "s4c"
    )
    with pytest.raises(AccessDeniedError):
        read_exact_source(identity_db, foreign_context, foreign.id)
