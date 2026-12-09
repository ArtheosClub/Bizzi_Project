"""Record 4b linkage, fresh-subject refusal and six-row atomic rollback."""

import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from time import monotonic, sleep
from uuid import uuid4

import pytest
from alembic.config import Config
from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext, MigrationStep
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, event, func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from app.cli.bootstrap_owner import bootstrap_owner
from app.core.authentication import authenticate
from app.core.preproduction_guard import POLICY_KEY, require_engine
from app.models import AuditRecord, User, Workspace, WorkspaceMembership
from app.services.audit_actions import (
    BOOTSTRAP_ACTIONS,
    MEMBERSHIP_BOOTSTRAP_CREATED,
    USER_BOOTSTRAP_CREATED,
    WORKSPACE_BOOTSTRAP_CREATED,
)
from app.services.audit_service import AuditService
from app.services.bootstrap_service import (
    BootstrapAlreadyExists,
    BootstrapBindingRefused,
    BootstrapService,
    BootstrapUnavailable,
)
from tests.test_bootstrap_owner import synthetic_credentials
from tests.test_supabase_verifier import ISSUER


def _counts(db):
    return [
        db.scalar(select(func.count()).select_from(m))
        for m in (User, Workspace, WorkspaceMembership, AuditRecord)
    ]


def _create(db, verifier):
    if not db.in_transaction():
        db.begin()  # caller explicitly opens Session transaction within fixture rollback
    return BootstrapService.create_owner(
        db,
        identity=authenticate("synthetic-test-token", verifier),
        workspace_name="Synthetic bootstrap",
    )


def test_saved_record_linkage_query(identity_db, verifier):
    result = _create(identity_db, verifier)
    # Verification query of stored records; no reliance on returned ORM objects.
    rows = list(
        identity_db.scalars(
            select(AuditRecord).where(
                AuditRecord.workspace_id == result.workspace_id,
                AuditRecord.action.in_(BOOTSTRAP_ACTIONS),
            )
        )
    )
    assert len(rows) == 3
    by_action = {x.action: x for x in rows}
    u, w, m = [
        by_action[a]
        for a in (USER_BOOTSTRAP_CREATED, WORKSPACE_BOOTSTRAP_CREATED, MEMBERSHIP_BOOTSTRAP_CREATED)
    ]
    assert u.subject_user_id == result.user_id
    assert w.subject_workspace_id == w.workspace_id == result.workspace_id
    assert w.content["owner_id"] == [None, str(u.subject_user_id)]
    assert m.content["user_id"] == [None, str(u.subject_user_id)]
    assert m.content["workspace_id"] == [None, str(result.workspace_id)]
    assert m.content["role"] == [None, "owner"]
    assert len({x.created_at for x in rows}) == 1  # auxiliary only, NOT xact-id proof
    assert all(x.actor_id is None for x in rows)
    assert _counts(identity_db) == [1, 1, 1, 3]


@pytest.mark.parametrize("step", range(1, 7))
def test_failure_each_insert_rolls_back_all_six_rows(identity_db, step, verifier):
    seen = 0

    def fail(mapper, connection, target):
        nonlocal seen
        seen += 1
        if seen == step:
            raise ValueError("synthetic injected failure")

    models = (User, Workspace, WorkspaceMembership, AuditRecord)
    for model in models:
        event.listen(model, "before_insert", fail)
    try:
        with pytest.raises(ValueError, match="synthetic injected"):
            with identity_db.begin_nested():
                _create(identity_db, verifier)
    finally:
        for model in models:
            event.remove(model, "before_insert", fail)
    assert _counts(identity_db) == [0, 0, 0, 0]


@pytest.mark.parametrize("kind", ["user", "workspace", "membership"])
def test_preexisting_subject_refused_even_without_audit(identity_db, owner_graph, kind):
    old_user, old_workspace, old_member = owner_graph
    before = _counts(identity_db)
    with pytest.raises(ValueError, match="existed before"):
        with identity_db.begin_nested():
            user = User(id=uuid4(), auth_issuer="synthetic-issuer", auth_subject="new")
            workspace = Workspace(id=uuid4(), name="New", owner_id=user.id)
            member = WorkspaceMembership(
                id=uuid4(), user_id=user.id, workspace_id=workspace.id, role="owner"
            )
            objects = {"user": user, "workspace": workspace, "membership": member}
            objects[kind] = {
                "user": old_user,
                "workspace": old_workspace,
                "membership": old_member,
            }[kind]
            identity_db.add_all(
                [x for x in objects.values() if x not in (old_user, old_workspace, old_member)]
            )
            AuditService.record_bootstrap(identity_db, **objects)
    assert _counts(identity_db) == before


def test_partial_unique_index_refuses_duplicate_action(identity_db, verifier):
    result = _create(identity_db, verifier)
    row = identity_db.scalar(
        select(AuditRecord).where(AuditRecord.action == USER_BOOTSTRAP_CREATED)
    )
    with pytest.raises(IntegrityError):
        with identity_db.begin_nested():
            identity_db.add(
                AuditRecord(
                    workspace_id=result.workspace_id,
                    action=row.action,
                    subject_user_id=result.user_id,
                    content={"id": [None, str(result.user_id)]},
                )
            )
            identity_db.flush()
    assert _counts(identity_db) == [1, 1, 1, 3]


def test_second_bootstrap_with_different_verified_identity_refused(identity_db, verifier):
    _create(identity_db, verifier)
    before = _counts(identity_db)
    verifier.claims["sub"] = "different-synthetic-owner"
    with pytest.raises(ValueError, match="bootstrap already exists"):
        with identity_db.begin_nested():
            _create(identity_db, verifier)
    assert _counts(identity_db) == before == [1, 1, 1, 3]


@pytest.mark.parametrize("action", sorted(BOOTSTRAP_ACTIONS))
def test_any_existing_bootstrap_action_refuses_before_creating_subjects(
    identity_db, owner_graph, verifier, action
):
    user, workspace, member = owner_graph
    columns = {
        USER_BOOTSTRAP_CREATED: {"subject_user_id": user.id},
        WORKSPACE_BOOTSTRAP_CREATED: {"subject_workspace_id": workspace.id},
        MEMBERSHIP_BOOTSTRAP_CREATED: {"subject_workspace_membership_id": member.id},
    }
    identity_db.add(
        AuditRecord(
            workspace_id=workspace.id,
            action=action,
            content={"fixture": [None, "synthetic"]},
            **columns[action],
        )
    )
    identity_db.flush()
    before = _counts(identity_db)
    with pytest.raises(ValueError, match="bootstrap already exists"):
        with identity_db.begin_nested():
            _create(identity_db, verifier)
    assert _counts(identity_db) == before


def test_historical_workspace_without_bootstrap_does_not_prevent_new_subjects(
    identity_db, owner_graph, verifier
):
    historical_user, historical_workspace, historical_member = owner_graph
    verifier.claims["sub"] = "new-synthetic-owner"
    result = _create(identity_db, verifier)
    assert result.user_id != historical_user.id
    assert result.workspace_id != historical_workspace.id
    assert result.membership_id != historical_member.id
    assert _counts(identity_db) == [2, 2, 2, 3]


@pytest.mark.parametrize("action", sorted(BOOTSTRAP_ACTIONS))
def test_global_index_rejects_duplicate_action_in_another_workspace(
    identity_db, owner_graph, verifier, action
):
    # No second bootstrap: raw synthetic fixture isolates database enforcement.
    _, other_workspace, _ = owner_graph
    verifier.claims["sub"] = "new-synthetic-owner"
    result = _create(identity_db, verifier)
    columns = {
        USER_BOOTSTRAP_CREATED: {"subject_user_id": result.user_id},
        WORKSPACE_BOOTSTRAP_CREATED: {"subject_workspace_id": result.workspace_id},
        MEMBERSHIP_BOOTSTRAP_CREATED: {"subject_workspace_membership_id": result.membership_id},
    }
    before = _counts(identity_db)
    with pytest.raises(IntegrityError) as exc:
        with identity_db.begin_nested():
            identity_db.add(
                AuditRecord(
                    workspace_id=other_workspace.id,
                    action=action,
                    content={"fixture": [None, "synthetic"]},
                    **columns[action],
                )
            )
            identity_db.flush()
    assert exc.value.orig.diag.constraint_name == "uq_audit_bootstrap_action"
    assert _counts(identity_db) == before



@pytest.fixture
def isolated_bootstrap(execution_policy, tmp_path):
    url = os.environ["DATABASE_URL"]
    admin = create_engine(url)
    require_engine(admin, execution_policy)
    schema = f"bootstrap_{uuid4().hex}"
    settings, token = synthetic_credentials(tmp_path)
    engine = create_engine(url, connect_args={"options": f"-c search_path={schema}"})
    require_engine(engine, execution_policy)
    with admin.begin() as conn:
        conn.execute(text(f'CREATE SCHEMA "{schema}"'))
    try:
        config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
        script = ScriptDirectory.from_config(config)
        revisions = list(reversed(list(script.walk_revisions(base="base", head="wp31_01"))))
        steps = [MigrationStep.upgrade_from_script(script.revision_map, rev) for rev in revisions]
        with engine.begin() as conn:
            context = MigrationContext.configure(conn, opts={"fn": lambda heads, ctx: steps})
            with Operations.context(context):
                context.run_migrations()

        sessions = sessionmaker(bind=engine, info={POLICY_KEY: execution_policy})

        def invoke(db, subject):
            return bootstrap_owner(
                db, token=token(subject), settings=settings, expected_issuer=ISSUER,
                expected_subject=subject, workspace_name="Synthetic bootstrap",
            )

        yield sessions, invoke
    finally:
        engine.dispose()
        try:
            with admin.begin() as conn:
                conn.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
                assert conn.scalar(text("SELECT to_regnamespace(:name)"), {"name": schema}) is None
        finally:
            admin.dispose()


@pytest.mark.parametrize(
    ("same_identity", "rollback_winner"), [(True, False), (False, False), (False, True)],
)
def test_two_connections_serialize_bootstrap(isolated_bootstrap, same_identity, rollback_winner):
    sessions, invoke = isolated_bootstrap
    first = "first-synthetic-owner"
    second = first if same_identity else "second-synthetic-owner"
    original_pid = None
    future = None

    with sessions() as winner, ThreadPoolExecutor(max_workers=1) as pool:
        def contender():
            with sessions() as loser:
                return invoke(loser, second)

        def release_winner(db):
            nonlocal future, original_pid
            assert db.scalar(text("SHOW transaction_isolation")) == "read committed"
            original_pid = db.scalar(text("SELECT pg_backend_pid()"))
            future = pool.submit(contender)
            waiting_pid = text(
                "SELECT pid FROM pg_locks WHERE locktype = 'advisory' AND classid = 424242 "
                "AND objid = 1 AND objsubid = 2 AND NOT granted"
            )
            deadline = monotonic() + 1.8
            while monotonic() < deadline:
                pid = db.scalar(waiting_pid)
                if pid is not None:
                    assert pid != original_pid and not future.done()
                    break
                sleep(0.01)
            else:
                pytest.fail("the contender did not wait on the bootstrap lock")
            if rollback_winner:
                raise RuntimeError("synthetic winner rollback")

        event.listen(winner, "before_commit", release_winner)
        if rollback_winner:
            with pytest.raises(RuntimeError, match="synthetic winner rollback"):
                invoke(winner, first)
            assert future is not None
            result = future.result(timeout=5)
        else:
            result = invoke(winner, first)
            assert future is not None
            with pytest.raises(BootstrapAlreadyExists):
                future.result(timeout=5)

    with sessions() as db:
        assert _counts(db) == [1, 1, 1, 3]
        user = db.get(User, result.user_id)
        assert user.auth_subject == (second if rollback_winner else first)
        assert {a.action for a in db.scalars(select(AuditRecord))} == BOOTSTRAP_ACTIONS
        assert all(
            audit.workspace_id == result.workspace_id and audit.actor_id is None
            and audit.membership_id is None for audit in db.scalars(select(AuditRecord))
        )
    for replay in (first, "different-replay-owner"):
        with sessions() as db, pytest.raises(BootstrapAlreadyExists):
            invoke(db, replay)


def test_bootstrap_bounds_the_lock_wait_and_leaves_no_graph(isolated_bootstrap):
    sessions, invoke = isolated_bootstrap
    with sessions.begin() as holder, sessions() as contender:
        holder.execute(text("SELECT pg_advisory_xact_lock(424242, 1)"))
        started = monotonic()
        with pytest.raises(BootstrapUnavailable, match="Owner bootstrap is busy"):
            invoke(contender, "synthetic-timeout")
        assert 1.8 <= monotonic() - started < 10
        assert not contender.in_transaction()
        assert _counts(holder) == [0, 0, 0, 0]
    with sessions() as retry:
        invoke(retry, "synthetic-explicit-new-attempt")
    with sessions() as db:
        assert _counts(db) == [1, 1, 1, 3]


@pytest.mark.parametrize("disabled", [False, True])
def test_existing_identity_refuses_without_writes(identity_db, verifier, disabled):
    from datetime import UTC, datetime

    existing = User(auth_issuer="synthetic-issuer", auth_subject="synthetic-owner")
    if disabled:
        existing.deactivated_at = datetime.now(UTC)
    identity_db.add(existing)
    identity_db.flush()
    with pytest.raises(BootstrapBindingRefused, match="identity is already bound"):
        _create(identity_db, verifier)
    assert _counts(identity_db) == [1, 0, 0, 0]



@pytest.mark.parametrize("stage", range(1, 7))
def test_verified_wrapper_rolls_back_each_persistence_stage(isolated_bootstrap, stage):
    sessions, invoke = isolated_bootstrap
    seen = 0

    def fail(mapper, connection, target):
        nonlocal seen
        seen += 1
        if seen == stage:
            raise RuntimeError("synthetic persistence failure")

    models = (User, Workspace, WorkspaceMembership, AuditRecord)
    for model in models:
        event.listen(model, "before_insert", fail)
    try:
        with sessions() as db:
            with pytest.raises(RuntimeError, match="synthetic persistence failure"):
                invoke(db, "synthetic-failure")
            assert not db.in_transaction()
    finally:
        for model in models:
            event.remove(model, "before_insert", fail)
    assert seen == stage
    with sessions() as db:
        assert _counts(db) == [0, 0, 0, 0]
