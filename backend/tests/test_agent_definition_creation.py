"""WP14/A-19 PostgreSQL proof of the creation and audit boundary."""

import os
from dataclasses import replace
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, delete, event, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AccessDeniedError, UnauthenticatedError
from app.core.preproduction_guard import POLICY_KEY, ScopeViolationError, require_engine
from app.models import (
    AgentDefinition,
    AuditRecord,
    EnterpriseObject,
    Event,
    User,
    Workspace,
    WorkspaceMembership,
)
from app.services.agent_definition_service import create_agent_definition
from app.services.audit_actions import AGENT_DEFINITION_CREATED, TASK_CREATED
from app.services.audit_service import AuditService
from app.services.identity_service import IdentityService


def context(db, verifier):
    return IdentityService(db, verifier).resolve_actor_context(
        "synthetic-test-token", "wp14-creation-test"
    )


def counts(db):
    return tuple(
        db.scalar(select(func.count()).select_from(model))
        for model in (AgentDefinition, AuditRecord, EnterpriseObject, Event)
    )


def test_creation_and_audit_commit_in_one_transaction(execution_policy, verifier):
    engine = create_engine(os.environ["DATABASE_URL"])
    require_engine(engine, execution_policy)
    user_id, workspace_id, membership_id = uuid4(), uuid4(), uuid4()
    subject = str(user_id)
    verifier.claims["sub"] = subject
    try:
        with Session(engine, info={POLICY_KEY: execution_policy}) as db, db.begin():
            db.add(User(id=user_id, auth_issuer="synthetic-issuer", auth_subject=subject))
            db.flush()
            db.add(Workspace(id=workspace_id, name="Synthetic WP14 owner", owner_id=user_id))
            db.flush()
            db.add(
                WorkspaceMembership(
                    id=membership_id, user_id=user_id, workspace_id=workspace_id, role="owner"
                )
            )
            db.flush()
            definition_id = create_agent_definition(db, actor_context=context(db, verifier))

        with Session(engine) as readback:
            definition = readback.scalars(
                select(AgentDefinition).where(AgentDefinition.workspace_id == workspace_id)
            ).one()
            assert (definition.id, definition.workspace_id, definition.owner_id) == (
                definition_id,
                workspace_id,
                user_id,
            )
            assert definition.phase == "active"
            assert definition.created_at and definition.updated_at
            assert len(AgentDefinition.__table__.columns) == 6

            audit = readback.scalars(
                select(AuditRecord).where(AuditRecord.workspace_id == workspace_id)
            ).one()
            assert audit.action == AGENT_DEFINITION_CREATED
            assert (audit.actor_id, audit.membership_id) == (user_id, membership_id)
            assert audit.subject_agent_definition_id == definition_id
            assert all(
                getattr(audit, col.name) is None
                for col in AuditRecord.__table__.columns
                if col.name.startswith("subject_") and col.name != "subject_agent_definition_id"
            )
            assert audit.content == {
                "workspace_id": [None, str(workspace_id)],
                "owner_id": [None, str(user_id)],
                "phase": [None, "active"],
            }
            assert (
                readback.scalar(
                    select(EnterpriseObject.id).where(EnterpriseObject.workspace_id == workspace_id)
                )
                is None
            )
            assert (
                readback.scalar(select(Event.id).where(Event.workspace_id == workspace_id)) is None
            )
    finally:
        try:
            with Session(engine) as cleanup, cleanup.begin():
                for model in (AuditRecord, AgentDefinition, WorkspaceMembership):
                    cleanup.execute(delete(model).where(model.workspace_id == workspace_id))
                cleanup.execute(delete(Workspace).where(Workspace.id == workspace_id))
                cleanup.execute(delete(User).where(User.id == user_id))
        finally:
            engine.dispose()


@pytest.mark.parametrize("token", [None, "invalid"])
def test_authentication_boundary_denies_before_creation(identity_db, owner_graph, verifier, token):
    with pytest.raises(UnauthenticatedError):
        IdentityService(identity_db, verifier).resolve_actor_context(token, "wp14-auth")
    assert counts(identity_db) == (0, 0, 0, 0)


@pytest.mark.parametrize(
    "field,value",
    [
        ("actor_id", uuid4()),
        ("workspace_id", uuid4()),
        ("membership_id", uuid4()),
        ("request_id", ""),
    ],
)
def test_service_denies_mismatched_context(identity_db, owner_graph, verifier, field, value):
    actor = context(identity_db, verifier)
    with pytest.raises(AccessDeniedError):
        create_agent_definition(identity_db, actor_context=replace(actor, **{field: value}))
    assert counts(identity_db) == (0, 0, 0, 0)


@pytest.mark.parametrize("change", ["deactivated", "different_owner", "membership_removed"])
def test_service_rechecks_persisted_owner(identity_db, owner_graph, verifier, change):
    user, workspace, membership = owner_graph
    actor = context(identity_db, verifier)
    if change == "deactivated":
        user.deactivated_at = datetime.now(UTC)
    elif change == "different_owner":
        other = User()
        identity_db.add(other)
        identity_db.flush()
        workspace.owner_id = other.id
    else:
        identity_db.delete(membership)
    identity_db.flush()
    with pytest.raises(AccessDeniedError):
        create_agent_definition(identity_db, actor_context=actor)
    assert counts(identity_db) == (0, 0, 0, 0)


def test_service_refuses_missing_context_and_unadmitted_session(identity_db, owner_graph, verifier):
    actor = context(identity_db, verifier)
    with pytest.raises(AccessDeniedError):
        create_agent_definition(identity_db, actor_context=None)
    with Session(bind=identity_db.connection()) as unadmitted:
        with pytest.raises(ScopeViolationError):
            create_agent_definition(unadmitted, actor_context=actor)
    assert counts(identity_db) == (0, 0, 0, 0)


@pytest.mark.parametrize(
    "case,error,match",
    [
        ("bare_id", TypeError, "unsupported audit subject kind"),
        ("transient", ValueError, "not persistent"),
        ("pending", ValueError, "not persistent"),
        ("detached", ValueError, "not persistent"),
        ("other_session", ValueError, "not attached"),
        ("missing", ValueError, "missing from its Workspace"),
        ("deleted", ValueError, "has been deleted"),
        ("deletion_scheduled", ValueError, "scheduled for deletion"),
        ("wrong_action", ValueError, "not an admissible action"),
        ("wrong_workspace", ValueError, "workspace mismatch"),
        ("no_expected_workspace", ValueError, "requires a persisted identity and Workspace"),
    ],
)
def test_creation_audit_rejects_invalid_subjects(
    identity_db, owner_graph, verifier, execution_policy, case, error, match
):
    actor = context(identity_db, verifier)
    definition = AgentDefinition(workspace_id=actor.workspace_id, owner_id=actor.actor_id)
    if case not in {"bare_id", "transient"}:
        identity_db.add(definition)
        if case != "pending":
            identity_db.flush()
    if case == "detached":
        identity_db.expunge(definition)
    if case == "missing":
        identity_db.execute(
            delete(AgentDefinition)
            .where(AgentDefinition.id == definition.id)
            .execution_options(synchronize_session=False)
        )
    if case in {"deleted", "deletion_scheduled"}:
        identity_db.delete(definition)
        if case == "deleted":
            identity_db.flush()

    writer = identity_db
    if case == "other_session":
        writer = Session(bind=identity_db.connection(), info={POLICY_KEY: execution_policy})
    try:
        with pytest.raises(error, match=match):
            AuditService.record(
                writer,
                subject=uuid4() if case == "bare_id" else definition,
                action=TASK_CREATED if case == "wrong_action" else AGENT_DEFINITION_CREATED,
                content={"phase": [None, "active"]},
                expected_workspace_id={
                    "wrong_workspace": uuid4(),
                    "no_expected_workspace": None,
                }.get(case, actor.workspace_id),
                actor_context=actor,
            )
    finally:
        if writer is not identity_db:
            writer.close()
    with identity_db.no_autoflush:
        assert identity_db.scalar(select(AuditRecord.id)) is None


@pytest.mark.parametrize("failure", ["audit_validation", "audit_insert", "caller_rollback"])
def test_caller_rollback_leaves_no_definition_or_audit(
    identity_db, owner_graph, verifier, execution_policy, monkeypatch, failure
):
    """The test harness owns a savepoint and verifies through a fresh Session."""
    connection = identity_db.connection()
    expected = {
        "audit_validation": ValueError,
        "audit_insert": IntegrityError,
        "caller_rollback": RuntimeError,
    }[failure]
    record = AuditService.record

    def reject_audit(session, **kwargs):
        # Exercise the real validation path after the definition has been flushed.
        assert session.scalar(select(AgentDefinition.id)) == kwargs["subject"].id
        record(session, **{**kwargs, "expected_workspace_id": uuid4()})

    def reject_insert(mapper, connection, target):
        # An absent Workspace causes the real PostgreSQL audit FK failure.
        target.workspace_id = uuid4()

    if failure == "audit_validation":
        monkeypatch.setattr(AuditService, "record", staticmethod(reject_audit))
    if failure == "audit_insert":
        event.listen(AuditRecord, "before_insert", reject_insert)
    try:
        with (
            pytest.raises(expected),
            Session(
                bind=connection,
                join_transaction_mode="create_savepoint",
                info={POLICY_KEY: execution_policy},
            ) as writer,
            writer.begin(),
        ):
            create_agent_definition(writer, actor_context=context(writer, verifier))
            assert failure == "caller_rollback"
            assert counts(writer) == (1, 1, 0, 0)
            raise RuntimeError("caller ends transaction by rollback")
    finally:
        if failure == "audit_insert":
            event.remove(AuditRecord, "before_insert", reject_insert)
    with Session(bind=connection) as readback:
        assert counts(readback) == (0, 0, 0, 0)
