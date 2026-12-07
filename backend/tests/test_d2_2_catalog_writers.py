"""D2-2 Offline Owner operations, rollback and two-connection ordering."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event
from uuid import uuid4

import pytest
from sqlalchemy import delete, func, select, update

from app.cli.catalog_admin import CatalogAdmin
from app.core.errors import UnauthenticatedError
from app.models import (
    AgentConfiguration,
    AuditRecord,
    Model,
    Provider,
    User,
    WorkspaceProviderConfiguration,
)
from app.repositories import catalog_writer_repository, synthetic_resolution_repository
from app.services.audit_service import AuditService
from tests.test_slice1_runtime_start import TOKEN, scenario  # noqa: F401


@pytest.fixture
def catalog(scenario):  # noqa: F811
    engine, sessions, fixture, policy, verifier = scenario
    admin = CatalogAdmin(engine, policy, verifier)
    common = {"token": TOKEN, "request_id": "catalog-test"}
    scope = common | {"workspace_id": fixture.actor.workspace_id}
    keys = []
    with sessions.begin() as db:
        db.execute(
            delete(AgentConfiguration).where(
                AgentConfiguration.workspace_id == fixture.actor.workspace_id
            )
        )
    try:
        yield admin, sessions, fixture, common, scope, keys
    finally:
        with sessions.begin() as db:
            provider_ids = select(Provider.id).where(Provider.key.in_(keys))
            db.execute(
                delete(AgentConfiguration).where(
                    AgentConfiguration.workspace_id == fixture.actor.workspace_id
                )
            )
            db.execute(
                delete(WorkspaceProviderConfiguration).where(
                    WorkspaceProviderConfiguration.provider_id.in_(provider_ids)
                )
            )
            db.execute(delete(Model).where(Model.provider_id.in_(provider_ids)))
            db.execute(delete(Provider).where(Provider.key.in_(keys)))


def _audit(sessions, workspace_id):
    with sessions() as db:
        return db.scalars(select(AuditRecord).where(AuditRecord.workspace_id == workspace_id)).all()


def _setup(catalog):
    admin, _, _, common, scope, keys = catalog
    key = f"test-{uuid4()}"
    keys.append(key)
    provider = admin.create_provider(**common, key=key, kind="synthetic_deterministic")
    assert provider.status == "created"
    config = admin.configure(
        **scope, provider_id=provider.subject_id, enabled=True, credentials_reference=None
    )
    assert config.status == "created"
    models = [
        admin.create_model(
            **common, provider_id=provider.subject_id, key="synthetic", release=release
        ).subject_id
        for release in ("one", "two", "three")
    ]
    return provider.subject_id, config.subject_id, models


def test_every_write_has_exact_audit_and_replay_is_read_only(catalog):
    admin, sessions, fixture, common, scope, keys = catalog
    provider_id, config_id, (one, two, three) = _setup(catalog)
    agent = scope | {"agent_definition_id": fixture.definition_id}
    provider = scope | {"provider_id": provider_id}
    bound = admin.bind(**agent, model_id=one)
    assert bound.status == "created"
    assert admin.replace_model(**agent, expected_model_id=one, model_id=two).status == "updated"
    assert admin.disable(**provider, expected_enabled=True).status == "updated"
    assert admin.bind(**agent, model_id=two).status == "refused"
    with sessions.begin() as db:
        assert (
            synthetic_resolution_repository.resolve(
                db, fixture.actor.workspace_id, fixture.definition_id
            )
            is None
        )
        assert db.get(AgentConfiguration, bound.subject_id).model_id == two
    assert admin.enable(**provider, expected_enabled=False).status == "updated"
    expected = {
        "provider.created": ("subject_provider_id", provider_id),
        "model.created": ("subject_model_id", two),
        "workspace_provider_configuration.configured": (
            "subject_workspace_provider_configuration_id",
            config_id,
        ),
        "workspace_provider_configuration.enabled": (
            "subject_workspace_provider_configuration_id",
            config_id,
        ),
        "workspace_provider_configuration.disabled": (
            "subject_workspace_provider_configuration_id",
            config_id,
        ),
        "agent_configuration.bound": ("subject_agent_configuration_id", bound.subject_id),
        "agent_configuration.model_replaced": ("subject_agent_configuration_id", bound.subject_id),
    }
    rows = _audit(sessions, fixture.actor.workspace_id)
    for action, (field, subject) in expected.items():
        matches = [row for row in rows if row.action == action and getattr(row, field) == subject]
        (record,) = matches
        assert (
            record.actor_id == fixture.actor.actor_id
            and record.membership_id == fixture.actor.membership_id
        )
        assert "credentials_reference" not in record.content
        if action in {"provider.created", "model.created"}:
            assert record.content["scope"] == [None, "platform"]
    assert (
        admin.create_provider(**common, key=keys[0], kind="synthetic_deterministic").status
        == "replayed"
    )
    assert (
        admin.create_provider(**common, key=keys[0], kind="openai_responses").status == "conflict"
    )
    assert (
        admin.create_model(**common, provider_id=provider_id, key="synthetic", release="one").status
        == "replayed"
    )
    assert (
        admin.configure(**provider, enabled=True, credentials_reference=None).status == "replayed"
    )
    assert (
        admin.configure(**provider, enabled=False, credentials_reference=None).status == "conflict"
    )
    assert admin.enable(**provider, expected_enabled=False).status == "replayed"
    assert admin.disable(**provider, expected_enabled=False).status == "conflict"
    assert admin.bind(**agent, model_id=two).status == "replayed"
    assert admin.bind(**agent, model_id=one).status == "conflict"
    assert admin.replace_model(**agent, expected_model_id=one, model_id=three).status == "conflict"
    assert admin.replace_model(**agent, expected_model_id=one, model_id=two).status == "replayed"
    assert {row.id for row in _audit(sessions, fixture.actor.workspace_id)} == {
        row.id for row in rows
    }


def test_denials_leave_no_audit_or_configuration(catalog):
    admin, sessions, fixture, common, scope, _ = catalog
    provider, config, (one, _, _) = _setup(catalog)
    cases = [
        (admin.create_provider, common | {"key": "never-written", "kind": "synthetic_no_call"}),
        (
            admin.create_model,
            common | {"provider_id": provider, "key": "never-written", "release": "v1"},
        ),
        (
            admin.configure,
            scope | {"provider_id": provider, "enabled": True, "credentials_reference": None},
        ),
        (admin.enable, scope | {"provider_id": provider, "expected_enabled": False}),
        (admin.disable, scope | {"provider_id": provider, "expected_enabled": True}),
        (admin.bind, scope | {"agent_definition_id": fixture.definition_id, "model_id": one}),
        (
            admin.replace_model,
            scope
            | {
                "agent_definition_id": fixture.definition_id,
                "model_id": one,
                "expected_model_id": uuid4(),
            },
        ),
    ]
    before = {row.id for row in _audit(sessions, fixture.actor.workspace_id)}
    for operation, args in cases:
        with pytest.raises(UnauthenticatedError):
            operation(**(args | {"token": None}))
        if "workspace_id" in args:
            with pytest.raises(ValueError, match="invalid ordinary audit actor"):
                operation(**(args | {"workspace_id": uuid4()}))
    assert (
        admin.configure(
            **scope, provider_id=provider, enabled=True, credentials_reference="secretref:synthetic"
        ).status
        == "refused"
    )
    assert (
        admin.configure(
            **scope, provider_id=uuid4(), enabled=True, credentials_reference=None
        ).status
        == "refused"
    )
    assert admin.bind(**scope, agent_definition_id=uuid4(), model_id=one).status == "refused"
    assert admin.create_provider(**common, key="invalid-kind", kind="unknown").status == "refused"
    with sessions.begin() as db:
        assert db.get(WorkspaceProviderConfiguration, config).credentials_reference is None
        assert db.scalar(select(func.count()).select_from(AgentConfiguration)) == 0
        from datetime import UTC, datetime

        db.execute(
            update(User)
            .where(User.id == fixture.actor.actor_id)
            .values(deactivated_at=datetime.now(UTC))
        )
    from app.core.errors import AccessDeniedError

    for operation, args in cases:
        with pytest.raises(AccessDeniedError):
            operation(**args)
    assert {row.id for row in _audit(sessions, fixture.actor.workspace_id)} == before


@pytest.mark.parametrize("platform", [True, False])
def test_audit_error_rolls_back_after_row_flushed(catalog, monkeypatch, platform):
    admin, sessions, fixture, common, scope, keys = catalog
    provider, config_id, _ = _setup(catalog)
    before = {row.id for row in _audit(sessions, fixture.actor.workspace_id)}
    method = "record_platform_catalog" if platform else "record"
    original = getattr(AuditService, method)

    def fail_after_audit(*args, **kwargs):
        original(*args, **kwargs)
        raise RuntimeError("synthetic audit failure")

    monkeypatch.setattr(AuditService, method, staticmethod(fail_after_audit))
    key = f"test-{uuid4()}"
    keys.append(key)
    with pytest.raises(RuntimeError, match="synthetic audit failure"):
        if platform:
            admin.create_provider(**common, key=key, kind="synthetic_no_call")
        else:
            admin.disable(**scope, provider_id=provider, expected_enabled=True)
    with sessions() as db:
        assert db.scalar(select(Provider.id).where(Provider.key == key)) is None
        assert db.get(WorkspaceProviderConfiguration, config_id).enabled
    assert {row.id for row in _audit(sessions, fixture.actor.workspace_id)} == before


@pytest.mark.parametrize("second_kind", ["synthetic_no_call", "openai_responses"])
def test_concurrent_provider_creates(catalog, second_kind):
    admin, sessions, fixture, common, _, keys = catalog
    ready = Barrier(2, timeout=10)
    key = f"test-{uuid4()}"
    keys.append(key)

    def create(kind):
        ready.wait()
        return admin.create_provider(**common, key=key, kind=kind).status

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(create, "synthetic_no_call")
        second = pool.submit(create, second_kind)
        assert {first.result(timeout=12), second.result(timeout=12)} == {
            "created",
            "replayed" if second_kind == "synthetic_no_call" else "conflict",
        }
    assert (
        len(
            [
                r
                for r in _audit(sessions, fixture.actor.workspace_id)
                if r.action == "provider.created"
            ]
        )
        == 1
    )


def test_concurrent_replacements_recheck_previous_binding(catalog):
    admin, _, fixture, _, scope, _ = catalog
    _, _, (one, two, three) = _setup(catalog)
    agent = scope | {"agent_definition_id": fixture.definition_id}
    assert admin.bind(**agent, model_id=one).status == "created"
    ready = Barrier(2, timeout=10)

    def replace(target):
        ready.wait()
        return admin.replace_model(**agent, expected_model_id=one, model_id=target).status

    with ThreadPoolExecutor(max_workers=2) as pool:
        a, b = [pool.submit(replace, target) for target in (two, three)]
        assert {a.result(timeout=12), b.result(timeout=12)} == {"updated", "conflict"}


@pytest.mark.parametrize("first", ["bind", "disable"])
def test_bind_disable_and_resolver_share_a_consistent_order(catalog, monkeypatch, first):
    admin, sessions, fixture, _, scope, _ = catalog
    provider, _, (one, _, _) = _setup(catalog)
    acquired, release, contender = Event(), Event(), Event()
    original = catalog_writer_repository.workspace_configuration

    def controlled(db, workspace_id, provider_id):
        operation = db.info.get("test_operation")
        if operation != first:
            contender.set()
        row = original(db, workspace_id, provider_id)
        if operation == first:
            acquired.set()
            assert release.wait(10)
        return row

    from threading import local

    from sqlalchemy import event
    from sqlalchemy.orm import Session

    current = local()

    def name_transaction(session, transaction, connection):
        name = getattr(current, "operation", None)
        if name is not None:
            session.info["test_operation"] = name

    def invoke(operation):
        current.operation = operation
        if operation == "bind":
            return admin.bind(
                **scope, agent_definition_id=fixture.definition_id, model_id=one
            ).status
        return admin.disable(**scope, provider_id=provider, expected_enabled=True).status

    monkeypatch.setattr(catalog_writer_repository, "workspace_configuration", controlled)
    event.listen(Session, "after_begin", name_transaction)
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            winner = pool.submit(invoke, first)
            try:
                assert acquired.wait(10)
                other = pool.submit(invoke, "disable" if first == "bind" else "bind")
                assert contender.wait(10)
            finally:
                release.set()
            assert (winner.result(timeout=12), other.result(timeout=12)) == (
                ("created", "updated") if first == "bind" else ("updated", "refused")
            )
        with sessions.begin() as db:
            assert (
                synthetic_resolution_repository.resolve(
                    db, fixture.actor.workspace_id, fixture.definition_id
                )
                is None
            )
    finally:
        event.remove(Session, "after_begin", name_transaction)


def test_legacy_resolver_and_replacement_overlap(catalog, monkeypatch):
    admin, sessions, fixture, _, scope, _ = catalog
    _, _, (one, two, _) = _setup(catalog)
    agent = scope | {"agent_definition_id": fixture.definition_id}
    assert admin.bind(**agent, model_id=one).status == "created"
    ready = Event()
    original = catalog_writer_repository.agent_configuration

    def before_binding_lock(*args):
        ready.set()
        return original(*args)

    monkeypatch.setattr(catalog_writer_repository, "agent_configuration", before_binding_lock)
    with ThreadPoolExecutor(max_workers=1) as pool:
        with sessions.begin() as db:
            args = (db, fixture.actor.workspace_id, fixture.definition_id)
            before = synthetic_resolution_repository.resolve(*args)
            assert before[-1] == "one"
            replace = pool.submit(admin.replace_model, **agent, expected_model_id=one, model_id=two)
            assert ready.wait(10)
            assert not replace.done()
        assert replace.result(timeout=12).status == "updated"
    with sessions.begin() as db:
        after = synthetic_resolution_repository.resolve(
            db, fixture.actor.workspace_id, fixture.definition_id
        )
        assert after[-1] == "two"
