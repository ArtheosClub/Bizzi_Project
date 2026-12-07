"""Database audit shape and P-A admission refusals for D2-2."""

from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.core.actor_context import ActorContext
from app.models import AuditRecord, Provider
from app.services.audit_service import AuditService

PAIRS = {
    "provider.created": "subject_provider_id",
    "model.created": "subject_model_id",
    "workspace_provider_configuration.configured": "subject_workspace_provider_configuration_id",
    "workspace_provider_configuration.enabled": "subject_workspace_provider_configuration_id",
    "workspace_provider_configuration.disabled": "subject_workspace_provider_configuration_id",
    "agent_configuration.bound": "subject_agent_configuration_id",
    "agent_configuration.model_replaced": "subject_agent_configuration_id",
}


@pytest.mark.parametrize(("action", "column"), PAIRS.items())
def test_new_action_pairs_only_with_its_subject(identity_db, owner_graph, action, column):
    _, workspace, _ = owner_graph
    subject_id = uuid4()
    with identity_db.begin_nested():
        identity_db.add(
            AuditRecord(
                workspace_id=workspace.id, action=action, content={}, **{column: subject_id}
            )
        )
        identity_db.flush()
    wrong_column = "subject_model_id" if column == "subject_provider_id" else "subject_provider_id"
    rows = [
        (action, {}, "exactly_one_subject_reference|catalog_action_subject"),
        (action, {column: subject_id, "subject_task_id": uuid4()}, "exactly_one_subject_reference"),
        (action, {wrong_column: subject_id}, "catalog_action_subject"),
        ("fixture.prior", {column: subject_id}, "catalog_action_subject"),
    ]
    for attempted_action, subjects, error in rows:
        with pytest.raises(IntegrityError, match=error), identity_db.begin_nested():
            identity_db.add(
                AuditRecord(
                    workspace_id=workspace.id, action=attempted_action, content={}, **subjects
                )
            )
            identity_db.flush()


def test_platform_audit_requires_bound_owner_and_exact_subject(identity_db, owner_graph):
    user, workspace, membership = owner_graph
    actor = ActorContext(user.id, workspace.id, membership.id, "synthetic-audit")
    foreign = ActorContext(user.id, uuid4(), membership.id, "synthetic-audit")
    provider = Provider(key="platform-audit", kind="synthetic_no_call")
    identity_db.add(provider)
    with pytest.raises(ValueError, match="persisted subject"):
        AuditService.record_platform_catalog(
            identity_db, subject=provider, action="provider.created", actor_context=actor
        )
    identity_db.flush()
    with pytest.raises(ValueError, match="invalid ordinary audit actor"):
        AuditService.record_platform_catalog(
            identity_db, subject=provider, action="provider.created", actor_context=foreign
        )
    with pytest.raises(ValueError, match="unadmitted platform"):
        AuditService.record_platform_catalog(
            identity_db, subject=provider, action="model.created", actor_context=actor
        )
    AuditService.record_platform_catalog(
        identity_db, subject=provider, action="provider.created", actor_context=actor
    )
    stored = identity_db.scalar(
        select(AuditRecord).where(AuditRecord.subject_provider_id == provider.id)
    )
    assert (stored.workspace_id, stored.actor_id, stored.membership_id) == (
        workspace.id,
        user.id,
        membership.id,
    )
    assert stored.content == {"id": [None, str(provider.id)], "scope": [None, "platform"]}
