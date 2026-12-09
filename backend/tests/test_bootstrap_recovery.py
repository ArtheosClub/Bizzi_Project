"""Read-only O1 classification on a bounded synthetic bootstrap fixture."""

import os
from pathlib import Path
from uuid import uuid4

import pytest
from alembic.config import Config
from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext, MigrationStep
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, delete, event, select, text, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import sessionmaker

from app.cli import bootstrap_recover
from app.cli.bootstrap_owner import bootstrap_owner
from app.core.authentication import VerifiedIdentity
from app.core.preproduction_guard import (
    POLICY_KEY,
    ExecutionPolicy,
    ScopeViolationError,
    require_engine,
)
from app.models import AuditRecord, User, Workspace, WorkspaceMembership
from app.services.audit_actions import USER_BOOTSTRAP_CREATED
from app.services.bootstrap_service import BootstrapService
from tests.test_bootstrap_owner import synthetic_credentials
from tests.test_supabase_verifier import ISSUER

SUBJECT = "synthetic-bootstrap-recovery"
WORKSPACE = "Synthetic recovery"


@pytest.fixture
def ceremony(execution_policy, tmp_path):
    url = os.environ["DATABASE_URL"]
    admin = create_engine(url)
    require_engine(admin, execution_policy)
    schema = f"recovery_{uuid4().hex}"
    settings, sign = synthetic_credentials(tmp_path)
    engine = create_engine(url, connect_args={"options": f"-c search_path={schema}"})
    require_engine(engine, execution_policy)
    with admin.begin() as conn:
        conn.execute(text(f'CREATE SCHEMA "{schema}"'))
    try:
        config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
        script = ScriptDirectory.from_config(config)
        revisions = reversed(
            list(script.walk_revisions(base="base", head=script.get_current_head()))
        )
        steps = [
            MigrationStep.upgrade_from_script(script.revision_map, rev)
            for rev in revisions
        ]
        with engine.begin() as conn:
            context = MigrationContext.configure(
                conn, opts={"fn": lambda heads, ctx: steps}
            )
            with Operations.context(context):
                context.run_migrations()

        sessions = sessionmaker(bind=engine, info={POLICY_KEY: execution_policy})
        args = {
            "settings": settings,
            "token": sign(SUBJECT),
            "expected_issuer": ISSUER,
            "expected_subject": SUBJECT,
            "workspace_name": WORKSPACE,
        }

        def invoke():
            with sessions() as db:
                return bootstrap_owner(db, **args)

        def recover(**overrides):
            return bootstrap_recover.recover_bootstrap(
                engine, execution_policy, **(args | overrides)
            )

        yield sessions, invoke, recover
    finally:
        engine.dispose()
        try:
            with admin.begin() as conn:
                conn.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        finally:
            admin.dispose()


@pytest.mark.parametrize("reply_withheld", [False, True])
def test_committed_linkage_even_if_reply_is_withheld(ceremony, reply_withheld):
    sessions, invoke, recover = ceremony
    binding = invoke()
    if reply_withheld:
        del binding
        with sessions.begin() as db:
            expected = tuple(
                db.scalars(select(m.id)).one()
                for m in (User, Workspace, WorkspaceMembership)
            )
    else:
        expected = (binding.user_id, binding.workspace_id, binding.membership_id)
    assert recover() == bootstrap_recover.RecoveryResult("COMMITTED", expected)


@pytest.mark.parametrize(
    "disturbance",
    [
        "missing_user",
        "missing_workspace",
        "missing_membership",
        "missing_audit",
        "extra_user",
        "extra_workspace",
        "extra_membership",
        "wrong_audit",
        "wrong_audit_subject",
        "wrong_identity",
        "wrong_workspace",
    ],
)
def test_incomplete_or_conflicting_linkage_is_unknown(ceremony, disturbance):
    sessions, invoke, recover = ceremony
    binding = invoke()
    owner_audit = AuditRecord.action == USER_BOOTSTRAP_CREATED
    with sessions.begin() as db:
        if disturbance in {"missing_user", "missing_workspace", "missing_membership"}:
            db.execute(delete(WorkspaceMembership))
            if disturbance in {"missing_user", "missing_workspace"}:
                db.execute(delete(AuditRecord))
                db.execute(delete(Workspace))
            if disturbance == "missing_user":
                db.execute(delete(User))
        elif disturbance == "missing_audit":
            db.execute(delete(AuditRecord).where(owner_audit))
        elif disturbance == "extra_user":
            db.add(User())
        elif disturbance == "extra_workspace":
            db.add(Workspace(owner_id=binding.user_id, name="Other workspace"))
        elif disturbance == "extra_membership":
            other = User()
            db.add(other)
            db.flush()
            db.add(
                WorkspaceMembership(
                    workspace_id=binding.workspace_id, user_id=other.id, role="owner"
                )
            )
        elif disturbance == "wrong_audit":
            db.execute(
                update(AuditRecord)
                .where(owner_audit)
                .values(content={"id": [None, "wrong"]})
            )
        elif disturbance == "wrong_audit_subject":
            db.execute(
                update(AuditRecord).where(owner_audit).values(subject_user_id=uuid4())
            )
    overrides = {
        "wrong_identity": {"expected_subject": "other"},
        "wrong_workspace": {"workspace_name": "other"},
    }.get(disturbance, {})
    assert recover(**overrides) == bootstrap_recover.RecoveryResult("UNKNOWN")


def test_empty_rollback_and_unreadable_are_unknown(ceremony, monkeypatch):
    sessions, _, recover = ceremony
    unknown = bootstrap_recover.RecoveryResult("UNKNOWN")
    assert recover() == unknown
    with sessions() as writer, writer.begin():
        BootstrapService.create_owner(
            writer,
            identity=VerifiedIdentity(ISSUER, SUBJECT),
            workspace_name=WORKSPACE,
        )
        writer.rollback()
    assert recover() == unknown

    def unavailable(*args):
        raise DBAPIError.instance(None, None, OSError("read unavailable"), OSError)

    monkeypatch.setattr(bootstrap_recover, "_read_graph", unavailable)
    assert recover() == unknown


def test_writer_commits_after_reader_snapshot(ceremony, monkeypatch):
    sessions, _, recover = ceremony
    read_graph = bootstrap_recover._read_graph
    with sessions() as writer:
        with writer.begin():
            BootstrapService.create_owner(
                writer,
                identity=VerifiedIdentity(ISSUER, SUBJECT),
                workspace_name=WORKSPACE,
            )

            def read_then_finish(db, identity, workspace_name):
                assert db.scalars(select(User)).all() == []
                writer.commit()
                return read_graph(db, identity, workspace_name)

            with monkeypatch.context() as patch:
                patch.setattr(bootstrap_recover, "_read_graph", read_then_finish)
                assert recover() == bootstrap_recover.RecoveryResult("UNKNOWN")
    assert recover().outcome == "COMMITTED"


def test_recovery_transaction_is_repeatable_read_and_read_only(ceremony, monkeypatch):
    sessions, invoke, recover = ceremony
    invoke()

    def attempt_write(db, identity, workspace_name):
        assert db.scalar(text("SHOW transaction_isolation")) == "repeatable read"
        assert db.scalar(text("SHOW transaction_read_only")) == "on"
        try:
            db.execute(delete(User))
        except DBAPIError as exc:
            assert exc.orig.sqlstate == "25006"
            raise
        pytest.fail("Database accepted a write in the recovery transaction")

    with monkeypatch.context() as patch:
        patch.setattr(bootstrap_recover, "_read_graph", attempt_write)
        assert recover().outcome == "UNKNOWN"
    assert recover().outcome == "COMMITTED"
    with sessions() as db:
        assert len(db.scalars(select(AuditRecord)).all()) == 3


@pytest.mark.parametrize("bad_input", ["profile", "destination"])
def test_refuses_unadmitted_destination_before_checkout(
    execution_policy, monkeypatch, tmp_path, bad_input
):
    settings, sign = synthetic_credentials(tmp_path)
    url = os.environ["DATABASE_URL"]
    if bad_input == "profile":
        execution_policy = ExecutionPolicy("product_v1")
    else:
        url += "?host=remote"

    def refuse(*args):
        pytest.fail("Unexpected connection")

    engine = create_engine(url)
    event.listen(engine, "do_connect", refuse)
    try:
        with pytest.raises(ScopeViolationError):
            bootstrap_recover.recover_bootstrap(
                engine,
                execution_policy,
                settings=settings,
                token=sign(SUBJECT),
                expected_issuer=ISSUER,
                expected_subject=SUBJECT,
                workspace_name=WORKSPACE,
            )
    finally:
        engine.dispose()
