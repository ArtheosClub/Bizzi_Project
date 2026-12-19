"""Per-path counter evidence; fake destinations NEVER connected."""

import asyncio
import runpy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from app.core.actor_context import ActorContext
from app.core.authentication import VerifiedIdentity
from app.core.preproduction_guard import (
    LOCAL_TEST_POLICY,
    POLICY_KEY,
    ExecutionPolicy,
    ScopeViolationError,
    require_engine,
    require_session,
)

PATHS = [
    "identity_resolve",
    "identity_authorize",
    "audit_record",
    "audit_bootstrap",
    "actor_validation",
    "bootstrap_service",
    "bootstrap_wrapper",
    "eo_create",
    "eo_archive",
    "eo_unarchive",
    "task_create",
    "intake_service",
    "intake_handler",
    "intake_authorize",
    "intake_write",
    "task_repository",
    "eo_repository",
    "audit_repository",
]
CASES = [
    "disabled",
    "unknown",
    "ci_test",
    "missing_policy",
    "remote",
    "port",
    "database",
    "role",
    "query",
    "PGHOSTADDR",
]


@pytest.mark.parametrize("path", PATHS)
@pytest.mark.parametrize("case", CASES)
def test_named_path_refuses_before_query_add_flush(monkeypatch, path, case):
    from fastapi import Response

    from app.api.business_request_intake import create_business_request
    from app.cli.bootstrap_owner import bootstrap_owner
    from app.models import AuditRecord, EnterpriseObject, Task, User, Workspace, WorkspaceMembership
    from app.repositories import (
        audit_record_repository,
        enterprise_object_repository,
        task_repository,
    )
    from app.schemas.business_request_intake import BusinessRequestInput
    from app.services.audit_service import AuditService, validate_actor
    from app.services.bootstrap_service import BootstrapService
    from app.services.business_request_intake_service import (
        BusinessRequestIntakeService,
        authorize_intake_for_token,
        create_and_record,
    )
    from app.services.enterprise_object_service import EnterpriseObjectService
    from app.services.identity_service import IdentityService
    from app.services.task_service import TaskService

    url = "postgresql+psycopg://bizzi@localhost:5433/bizzi_test"
    url = {
        "remote": url.replace("localhost", "remote"),
        "port": url.replace("5433", "5432"),
        "database": url.replace("bizzi_test", "other"),
        "role": url.replace("bizzi@", "other@"),
        "query": url + "?hostaddr=remote",
    }.get(case, url)
    engine = create_engine(url)  # construction only, NEVER connection
    connect = Mock(side_effect=AssertionError("Unexpected connection"))
    monkeypatch.setattr(engine, "connect", connect)
    db = Mock()
    db.info = {
        POLICY_KEY: ExecutionPolicy(case)
        if case in {"disabled", "unknown", "ci_test"}
        else LOCAL_TEST_POLICY
    }
    if case == "missing_policy":
        db.info = {}
    if case == "PGHOSTADDR":
        monkeypatch.setenv("PGHOSTADDR", "remote")
    db.get_bind.return_value = engine
    db.deleted = set()
    ctx = ActorContext(uuid4(), uuid4(), uuid4(), "synthetic-request")
    verifier = Mock()
    verifier.verify.return_value = VerifiedIdentity("synthetic-issuer", "synthetic-owner")
    calls = {
        "identity_resolve": lambda: IdentityService(db, verifier).resolve_actor_context(
            "synthetic", "req"
        ),
        "identity_authorize": lambda: IdentityService(db, verifier).authorize(
            ctx, ctx.workspace_id
        ),
        "actor_validation": lambda: validate_actor(db, ctx, ctx.workspace_id),
        "audit_bootstrap": lambda: AuditService.record_bootstrap(
            db, user=User(), workspace=Workspace(), membership=WorkspaceMembership()
        ),
        "bootstrap_service": lambda: BootstrapService.create_owner(
            db, identity=verifier.verify.return_value, workspace_name="synthetic"
        ),
        "bootstrap_wrapper": lambda: bootstrap_owner(
            db, token="synthetic", verifier=verifier, workspace_name="synthetic",
            expected_issuer="synthetic-issuer", expected_subject="synthetic-owner",
        ),
        "eo_create": lambda: EnterpriseObjectService.create(
            db,
            workspace_id=ctx.workspace_id,
            owner_id=ctx.actor_id,
            type="business_request",
            actor_context=ctx,
        ),
        "eo_archive": lambda: EnterpriseObjectService.archive(
            db, workspace_id=ctx.workspace_id, object_id=uuid4(), actor_context=ctx
        ),
        "eo_unarchive": lambda: EnterpriseObjectService.unarchive(
            db, workspace_id=ctx.workspace_id, object_id=uuid4(), actor_context=ctx
        ),
        "task_create": lambda: TaskService.create(
            db, workspace_id=ctx.workspace_id, actor_context=ctx
        ),
        "intake_service": lambda: BusinessRequestIntakeService.create(
            db, actor_context=ctx, content=BusinessRequestInput(problem_statement="Synthetic")
        ),
        "task_repository": lambda: task_repository.add(db, Task()),
        "eo_repository": lambda: enterprise_object_repository.add(db, EnterpriseObject()),
        "audit_repository": lambda: audit_record_repository.add(db, AuditRecord()),
    }
    if path == "audit_record":
        import app.services.audit_service as audit_module

        subject = Task(id=uuid4(), workspace_id=ctx.workspace_id, phase="active")
        # Instrument a already-loaded subject to reach the pre-query actor gate.
        monkeypatch.setattr(
            audit_module, "sa_inspect", lambda obj: SimpleNamespace(deleted=False, persistent=True)
        )
        monkeypatch.setattr(audit_module, "object_session", lambda obj: db)
        calls[path] = lambda: AuditService.record(
            db,
            subject=subject,
            action="task.created",
            content={"phase": [None, "active"]},
            actor_context=ctx,
        )
    if path == "intake_handler":
        request = Mock()
        request.headers = {"authorization": "Bearer synthetic"}
        calls[path] = lambda: asyncio.run(
            create_business_request(
                request, (engine, db.info.get(POLICY_KEY)), verifier, Response()
            )
        )
    calls["intake_authorize"] = lambda: authorize_intake_for_token(
        engine, db.info.get(POLICY_KEY), verifier, token="synthetic", request_id="synthetic"
    )
    calls["intake_write"] = lambda: create_and_record(
        engine, db.info.get(POLICY_KEY), ctx,
        content=BusinessRequestInput(problem_statement="Synthetic"), request_key="synthetic",
    )
    with pytest.raises(ScopeViolationError):
        calls[path]()
    for method in ("execute", "scalar", "scalars", "query", "add", "add_all", "flush"):
        getattr(db, method).assert_not_called()
    connect.assert_not_called()
    engine.dispose()


@pytest.mark.parametrize("case", ["disabled", "ci_test", "unknown", "remote", "PGHOSTADDR"])
def test_provider_and_external_fixture_refuse_before_connection(monkeypatch, case):
    import sqlalchemy

    import app.db.session as provider

    policy = (
        ExecutionPolicy(case) if case in {"disabled", "ci_test", "unknown"} else LOCAL_TEST_POLICY
    )
    url = "postgresql+psycopg://bizzi@localhost:5433/bizzi_test"
    if case == "remote":
        url = url.replace("localhost", "remote")
    if case == "PGHOSTADDR":
        monkeypatch.setenv("PGHOSTADDR", "remote")
    monkeypatch.setattr(provider, "get_settings", lambda: SimpleNamespace(database_url=url))
    constructor = Mock(side_effect=AssertionError("Must refuse before Engine creation"))
    monkeypatch.setattr(provider, "create_engine", constructor)
    with pytest.raises(ScopeViolationError):
        next(provider.get_db_for_policy(policy))
    constructor.assert_not_called()
    engine = sqlalchemy.create_engine(url)
    connect = Mock(side_effect=AssertionError("Must not connect"))
    monkeypatch.setattr(engine, "connect", connect)
    with pytest.raises(ScopeViolationError):
        require_engine(engine, policy)
    connect.assert_not_called()
    engine.dispose()


@pytest.mark.parametrize("case", ["remote", "PGHOSTADDR", "disabled", "ci_test"])
def test_collection_gate_before_module_engine_construction(monkeypatch, case):
    import sqlalchemy

    import app.core.config as config_module

    if case == "remote":
        monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://bizzi@remote:5433/bizzi_test")
    if case == "PGHOSTADDR":
        monkeypatch.setenv("PGHOSTADDR", "remote")
    if case in {"disabled", "ci_test"}:
        settings = config_module.get_settings()
        monkeypatch.setenv("SYNTHETIC_EXECUTION_PROFILE", case)
        monkeypatch.setattr(
            config_module,
            "get_settings",
            lambda: SimpleNamespace(
                database_url=settings.database_url,
                synthetic_execution_profile=case,
            ),
        )
        # ci_test must have missing context, never an accidentally inherited valid job.
        monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    factory = Mock(side_effect=AssertionError("Collection must refuse first"))
    monkeypatch.setattr(sqlalchemy, "create_engine", factory)
    with pytest.raises(ScopeViolationError):
        runpy.run_path(str(Path(__file__).with_name("conftest.py")))
    factory.assert_not_called()


@pytest.mark.parametrize("mode", ["online", "offline"])
@pytest.mark.parametrize("profile", ["disabled", "unknown", "ci_test"])
def test_alembic_refusal_before_engine_or_sql_generation(monkeypatch, mode, profile):
    import alembic.context as context
    import sqlalchemy

    import app.core.config as config_module

    config = SimpleNamespace(config_file_name=None, set_main_option=Mock())
    monkeypatch.setattr(context, "config", config, raising=False)
    monkeypatch.setattr(context, "is_offline_mode", lambda: mode == "offline", raising=False)
    configure = Mock()
    monkeypatch.setattr(context, "configure", configure, raising=False)
    factory = Mock()
    monkeypatch.setattr(sqlalchemy, "engine_from_config", factory)
    monkeypatch.setattr(
        config_module,
        "get_settings",
        lambda: SimpleNamespace(
            database_url="postgresql+psycopg://bizzi@localhost:5433/bizzi_test",
            synthetic_execution_profile=profile,
        ),
    )
    with pytest.raises(ScopeViolationError):
        runpy.run_path(str(Path(__file__).parents[1] / "alembic/env.py"))
    factory.assert_not_called()
    configure.assert_not_called()
    config.set_main_option.assert_not_called()


def test_actual_connection_bound_session_refuses_before_mutation(identity_db, monkeypatch):
    # Connection was already admitted/opened by fixture. Claim BEFORE QUERY, not BEFORE CONNECTION.
    identity_db.info[POLICY_KEY] = ExecutionPolicy("disabled")
    execute = Mock()
    monkeypatch.setattr(identity_db, "execute", execute)
    with pytest.raises(ScopeViolationError):
        require_session(identity_db)
    execute.assert_not_called()


def test_default_app_absent_route_and_health():
    from app.main import app

    with TestClient(app) as client:
        response = client.post("/business-requests", json={})
        assert response.status_code == 404 and response.json()["error"]["code"] == "not_found"
        assert response.headers["X-Request-Id"]
        assert client.get("/health").status_code == 200


@pytest.mark.parametrize("mode", ["online", "offline"])
def test_alembic_checks_resolved_engine_or_offline_url(monkeypatch, mode):
    import alembic.context as context
    import sqlalchemy

    import app.core.config as config_module

    config = Mock()
    config.config_file_name = None
    config.config_ini_section = "alembic"
    config.get_section.return_value = {}
    config.get_main_option.return_value = "postgresql+psycopg://bizzi@remote:5433/bizzi_test"
    monkeypatch.setattr(context, "config", config, raising=False)
    monkeypatch.setattr(context, "is_offline_mode", lambda: mode == "offline", raising=False)
    configure = Mock()
    monkeypatch.setattr(context, "configure", configure, raising=False)
    monkeypatch.setattr(
        config_module,
        "get_settings",
        lambda: SimpleNamespace(
            database_url="postgresql+psycopg://bizzi@localhost:5433/bizzi_test",
            synthetic_execution_profile="local_test",
        ),
    )
    wrong_engine = sqlalchemy.create_engine("postgresql+psycopg://bizzi@remote:5433/bizzi_test")
    connect = Mock(side_effect=AssertionError("wrong destination must not connect"))
    monkeypatch.setattr(wrong_engine, "connect", connect)
    monkeypatch.setattr(sqlalchemy, "engine_from_config", lambda *a, **k: wrong_engine)
    with pytest.raises(ScopeViolationError):
        runpy.run_path(str(Path(__file__).parents[1] / "alembic/env.py"))
    connect.assert_not_called()
    configure.assert_not_called()
    wrong_engine.dispose()


@pytest.mark.parametrize("case", ["port", "database", "role", "remote", "query", "override"])
def test_ci_bind_refuses_before_sql_on_mock(monkeypatch, case):
    from app.core.preproduction_guard import PG_OVERRIDES, resolve_policy
    from tests.test_preproduction_guard import CI_NAMES, CI_VALUES, install_ci_environment

    install_ci_environment(monkeypatch, dict(zip(CI_NAMES, CI_VALUES, strict=True)))
    policy = resolve_policy("ci_test")
    urls = {
        "port": "postgresql+psycopg://bizzi@localhost:5433/bizzi_test",
        "database": "postgresql+psycopg://bizzi@localhost:5432/bizzi_dev",
        "role": "postgresql+psycopg://other@localhost:5432/bizzi_test",
        "remote": "postgresql+psycopg://bizzi@remote:5432/bizzi_test",
        "query": "postgresql+psycopg://bizzi@localhost:5432/bizzi_test?host=remote",
        "override": "postgresql+psycopg://bizzi@localhost:5432/bizzi_test",
    }
    db = Mock()
    db.info = {POLICY_KEY: policy}
    engine = create_engine(urls[case])
    db.get_bind.return_value = engine
    if case == "override":
        monkeypatch.setenv(PG_OVERRIDES[0], "unadmitted")
    with pytest.raises(ScopeViolationError):
        require_session(db)
    db.query.assert_not_called()
    db.execute.assert_not_called()
    db.add.assert_not_called()
    db.flush.assert_not_called()
    engine.dispose()


def test_compose_refuses_business_factory_provider_and_session(monkeypatch):
    import app.db.session as provider
    from app.core.preproduction_guard import resolve_policy
    from app.main import create_application
    from tests.test_preproduction_guard import CI_NAMES, CI_VALUES, install_ci_environment

    env = dict(zip(CI_NAMES, CI_VALUES, strict=True))
    env["GITHUB_JOB"] = "compose-e2e"
    install_ci_environment(monkeypatch, env)
    policy = resolve_policy("ci_compose")
    constructor = Mock(side_effect=AssertionError("Engine creation forbidden"))
    monkeypatch.setattr(provider, "create_engine", constructor)
    monkeypatch.setattr(provider, "get_settings", lambda: SimpleNamespace(
        database_url="postgresql+psycopg://bizzi@postgres-test:5432/bizzi_test"))
    with pytest.raises(ScopeViolationError):
        next(provider.get_db_for_policy(policy))
    constructor.assert_not_called()
    with pytest.raises(ScopeViolationError):
        create_application(policy)
    db = Mock()
    db.info = {POLICY_KEY: policy}
    with pytest.raises(ScopeViolationError):
        require_session(db)
    db.get_bind.assert_not_called()
    for name in ("execute", "query", "scalar", "scalars", "add", "flush", "commit", "delete"):
        getattr(db, name).assert_not_called()


# Fixed bounded corpus: any changed/new source must be reviewed, never silently classified.
CORPUS_SHA256 = {
    "backend/app/v1_application.py": (
        "e4a1c6f9506849a92401114a04ffd8cb34e10f86fef07f33432833783fb90a1b"
    ),
    "backend/app/v1_product_policy.py": (
        "2c9aea5cd2a32519b4d617ecbbc581cdacc613c0c82a459b5f2774af03069d71"
    ),
    "backend/app/v1_product_custody.py": (
        "c51aa6085ffdd575597b71da9e542d3aa3fed10e67f7b58946a8f971d5e4e9a9"
    ),
    "backend/app/v1_product_connection.py": (
        "fcdf35aec136587ac4b0661a56484cbde1e4999a9bc65d8d15a515b564338150"
    ),
    "backend/app/v1_task_list_adapter.py": (
        "912aa6da646f7d8ba047452f9b6f371dbc97ba25c48442d207aa0dc3ebdd396d"
    ),
    "backend/app/v1_launcher.py": (
        "1c0106b5d69bd44a46411325cf1b6cd6e83aa33f284d1183f411c2e2aff196f8"
    ),
    "backend/app/v1_migration_operator.py": (
        "ad510d1c35c0bf8ffcf8cc9bbbd4b50143c24dfb15aacc552153f112b5af559a"
    ),
    "backend/app/v1_migration_launcher.py": (
        "bcd3685664ad6eace72b146d898a6d7239c7b559345364069cc99efb4359c728"
    ),
    "backend/app/v1_migration_custody.py": (
        "86b9db5c0cbc731b2fadceca7dd56e6caa2dbe381bf16d57039080eb14577fd6"
    ),
    "backend/app/v1_migration_window.py": (
        "746a96af0f151ccbafed9d592e931b8a3a5fc848cdb900ba46b6497d47f6021c"
    ),
    "backend/app/v1_bootstrap_adapter.py": (
        "10aca32a128a714b8ab74863b5e5cd112eadc11535eccd9a7f1708c48469f18d"
    ),
    "backend/app/v1_recovery_adapter.py": (
        "ee875296c2f780ed689c84399caa79bb856d99439cccfcf4f72c170ee280c362"
    ),
    "backend/app/cli/bootstrap_recover.py": (
        "f04c2dd0d67a58f18a2c59bf459938b62aa165dcda853adfbe4d924137204b37"
    ),
    "backend/app/repositories/provider_dispatch_repository.py":
        "f1c7401fa57e51f77285ee34ebe33a3654197fc8101e5ad5cdb9033b00365e56",
    "backend/app/services/provider_dispatch_service.py":
        "0bb114f9fa68b508e0dbd46a66c9af90231d1870371e61cc15aac6cd1a8b9bfb",
    "backend/app/services/openai_transport.py": (
        "665724a72561ff8ea93419e045c3ef34200e0ed7754f960b0579313526667848"
    ),
    'backend/app/services/openai_request.py': (
        '7b8aeae8509aba84782ef89792a21ee189e7eccf01fd2c9651f1f7c85e2c61f7'
    ),
    'backend/app/services/openai_adapter.py': (
        'ab411641c595efa6fd8e0bec44cd8760e538ffbd6fedad0cf07b6b1e0ccdce4c'
    ),
    "backend/app/services/workspace_provider_config_service.py":
        "d450928f469a7cdfb681eab283d897d61c8d2b1f9fe31c14cef154a6c03b9c21",
    "backend/app/services/catalog_service.py":
        "195cf2f51c2364ce2e2835d04620ae209047c6ce36ae82309d8f5133be84a989",
    "backend/app/services/agent_configuration_service.py":
        "9e1187164942b95aed2562eb41c1b7bafe6d3c21d20e46595759ffa73db97a2a",
    "backend/app/repositories/catalog_writer_repository.py":
        "20e3fa97f939d616f56c647619a35892391e8d9f9d9ed7c8cf7e8e2a7250c92c",
    "backend/app/cli/catalog_admin.py":
        "63e484407a0dc29ce5cf8a363a0d8265277a911c069ad6a9f6e80cfad69ea321",
    "backend/app/repositories/spend_ledger_repository.py":
        "2b66725f841b52bb5220e63d44ff6a9a34faf0470c7bf0db5d63433f606f6e60",
    "backend/app/services/spend_ledger_service.py":
        "b43c1ad8a7ff635ecfef3643ab804b6a002d0c629699da88cd59044f66c66b5c",
    'backend/app/services/task_view_service.py': (
        'd75c19419a1cd0dd74bc356e0a745240216567bcf86db9865529c681f8360842'),
    'backend/app/api/task_journey.py': (
        'a13a4a882f186112a15338ea1b84d9e83f4160d2dfd33ae0c3649ad0a5d1b8a9'),
    'backend/app/api/__init__.py': (
        'e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855'
    ),
    'backend/app/api/business_request_intake.py': (
        'db07d4c30420dfc8e489f13822df9e444a87edd13e6fdece0261bb9fdda54d51'
    ),
    'backend/app/api/health.py': (
        'fcc29735819fec8288d87103525ea5b9c3c07683b444b4716344ddb599bff4b3'
    ),
    'backend/app/cli/__init__.py': (
        'f4c0120ab70daf2f266725b1b98dc1711ed0bf9934a128408d3f5cd4a664909d'
    ),
    'backend/app/cli/bootstrap_owner.py': (
        '6f0a16e527fd0dd8fb3634a3d0d989f2e15f7d6a4c3f001888a32de4a98948e6'
    ),
    'backend/app/repositories/__init__.py': (
        'a7f4ce28f14a68fbd25223aa964da9c5c36d7baeb669ec01caa424f6598c7dbd'
    ),
    'backend/app/repositories/agent_definition_repository.py': (
        '02b510c8e229a3faed2ef0b5fbab139f4457d9f0da7577bf63b9ecb068aac672'
    ),
    'backend/app/repositories/audit_record_repository.py': (
        '1bedd743606efca51dafdec797af9dc338de00f18fa3df0d6af255b59396b00e'
    ),
    'backend/app/repositories/business_request_idempotency_repository.py': (
        '0bc1cc91069aec790b559a28ed89a74fde7168a2c3617f504d64d5bd6356e7ca'
    ),
    'backend/app/repositories/enterprise_object_repository.py': (
        '9870d0bd3fc7ea78eb360e7c881022a3a369f803749723f4fcb7bd2ffea2776e'
    ),
    'backend/app/repositories/event_repository.py': (
        'd4d426a8f0a7334e726f6c28c9bcb582db70b364908500a111b2661be79aac9e'
    ),
    'backend/app/repositories/task_repository.py': (
        '0000a67b089f3f1a4e7b970582a413120b85b08204b207714d0f1f7d239d49c7'
    ),
    'backend/app/repositories/user_repository.py': (
        '780ccdf2fdcd3bb912aa87f89ea3364ee5c0336fe775839b63949bd9d6c53007'
    ),
    'backend/app/repositories/workspace_membership_repository.py': (
        'c2e24c69c136abbecaa319c82e6aeb61c973bc2389f0352099908465241ec2da'
    ),
    'backend/app/repositories/workspace_repository.py': (
        '2b8c276b3b03b55b24385b61fd1fb86e1d603d5ba021abbccf63ca39981ab156'
    ),
    'backend/app/services/__init__.py': (
        'e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855'
    ),
    'backend/app/services/agent_definition_service.py': (
        '9a41afdce7619116391450c070f9f552a2ff08d2990674af8cdff1121f324554'
    ),
    'backend/app/services/audit_actions.py': (
        'c1c490b52626d3acc3a6817af893f5cb25cc86d03318d108962851c7dc11e237'
    ),
    'backend/app/services/audit_service.py': (
        '80c9bac058406cfb08b1c73c216cf9c55cc015e3744bb0ce6d460736a0a9a4e3'
    ),
    'backend/app/services/bootstrap_service.py': (
        'ee129975dd0d7021bcfd1d947de319291f9abd828b2e84028ca0e95293d4e27f'
    ),
    'backend/app/services/business_request_intake_service.py': (
        '2d7aef5d287617fa9d19f857a5e7c354343be6c66516658d55808ae01b6ac7da'
    ),
    'backend/app/services/enterprise_object_service.py': (
        '9299d0416481fed1d7f93c4ee70d3b4f57f2321bb7ff3425ceee086d090b0ff5'
    ),
    'backend/app/services/event_service.py': (
        '1747383317bc595706c4e2fe062c02b3d70bb46e8615a5232b8e6b788c9b4ae2'
    ),
    'backend/app/services/identity_service.py': (
        '18a5c2ede20bef2290caa7be6e68b95882d3537029e9d4c5aff5dc7aeabc7fa6'
    ),
    'backend/app/services/task_service.py': (
        '9f08a450715df41a7bbb1de6f47265cea7928fbbb6b737b84cbef0f5bfb7fe77'
    ),
    'backend/app/repositories/context_package_repository.py': (
        'dfb0b7e22b3f1d29f470e7d037feb770cf12062e67b2a26eee905e6dd62a6b80'
    ),
    'backend/app/repositories/context_source_repository.py': (
        '21d196f36aa76759a8e1451285552b8ebc8298035b19061ed96f4526d2e7bb5e'
    ),
    'backend/app/repositories/runtime_start_repository.py': (
        '1f9ec7dfc59c0e4313eaac8c198d1b4d4afbc698d55ec8587882d67a838d636e'
    ),
    'backend/app/repositories/synthetic_resolution_repository.py': (
        '8a5dc953849d6f96fd7a2a26af51cc83c4667465df6385dfa51791437eda5d6a'
    ),
    'backend/app/services/context_assembly.py': (
        '6deae9a52ad3a4ab9eda8bd5a9a041ea0355cb5c7952f667fa41086c60b06ebe'
    ),
    'backend/app/services/context_package_service.py': (
        'f21655a80c241578412c12270466aef1bd904af4351116ef6662d729b64e6509'
    ),
    'backend/app/services/context_source_reader.py': (
        '312571a39a2738ce66f5d54ee2e1c3472d8a75506aa7efdb2001949f84be1e1b'
    ),
    'backend/app/services/runtime_start_service.py': (
        '5f00d0b42e4f3d9332adc666381c1e2adfc36793e45dd4e5a3c3a7df4c0423e6'
    ),
    'backend/app/repositories/runtime_conclusion_repository.py': (
        '1c4082cdc5e375daab6f1407ea313a4e0bb037525eb9fc330463067c3f6573d5'
    ),
    'backend/app/services/runtime_adapter.py': (
        'd7d61f6940515f0972305a286beaf06659422ac0ae9089269ecceb20a329ae7c'
    ),
    'backend/app/services/runtime_contracts.py': (
        '4ca4e6acde15946b31fa34fc1dec7abeb2f1199db6f564ef8ed36de88cb33a8f'
    ),
    'backend/app/services/runtime_execution_service.py': (
        'a1785d99319f0e24a08103f44f33393cfed692949db7078311fd899db00a4e83'
    ),
    'backend/app/services/runtime_result_service.py': (
        'b7f886b054d8dad649a029be09c0606ee9040f472ca68463375f2e77c69e596d'
    ),
    'backend/app/repositories/result_repository.py': (
        '89bda8c2736340a742dacd96f78b89028ab7bffa6e22ce721c2b82988296c738'
    ),
    'backend/app/services/runtime_review_service.py': (
        '838f707cc33705775cf8d7b33e4838d9f1b3c4430f3ad8782d36149691218bb3'
    ),
    'backend/app/repositories/result_review_repository.py': (
        '0d891ea6ea6b289df068c24db897fe0c75d774b1a9e9e24ff51487ecc558dde4'
    ),
    'backend/app/services/synthetic_adapter.py': (
        '9a67609e221d35ce52014601a4a3468f46bf94f3c40339d70230795f3966d332'
    ),
    'backend/app/services/decision_service.py': (
        '68dab5355ccf4f679e81b0f3d41d8a067aacf365b2ec0b7372372bc1bca8f17e'
    ),
    'backend/app/services/task_outcome_service.py': (
        'a64743b8db9b256b6ff29f35fa121ddc7d271e8040c05e57da1be584e9dd02cf'
    ),
    'backend/app/repositories/decision_repository.py': (
        'c98df907b4604a6a71d589e7c4158cc5ae4acd8ede38db7640cf195b85ff3810'
    ),
}
DELEGATED_CALLERS = {
    "catalog_writer_repository.insert_provider": {
        "catalog_service.CatalogService.create_provider",
    },
    "catalog_writer_repository.provider_by_key": {
        "catalog_service.CatalogService.create_provider",
    },
    "catalog_writer_repository.provider": {
        "catalog_service.CatalogService.create_model",
        "workspace_provider_config_service.WorkspaceProviderConfigService.configure",
    },
    "catalog_writer_repository.insert_model": {
        "catalog_service.CatalogService.create_model",
    },
    "catalog_writer_repository.model_by_key": {
        "catalog_service.CatalogService.create_model",
    },
    "catalog_writer_repository.insert_workspace_configuration": {
        "workspace_provider_config_service.WorkspaceProviderConfigService.configure",
    },
    "catalog_writer_repository.workspace_configuration": {
        "workspace_provider_config_service.WorkspaceProviderConfigService.configure",
        "workspace_provider_config_service.WorkspaceProviderConfigService._set_enabled",
        "agent_configuration_service.AgentConfigurationService._change",
    },
    "catalog_writer_repository.lock_definition": {
        "agent_configuration_service.AgentConfigurationService._change",
    },
    "catalog_writer_repository.agent_configuration": {
        "agent_configuration_service.AgentConfigurationService._change",
    },
    "catalog_writer_repository.model": {
        "agent_configuration_service.AgentConfigurationService._change",
    },
    "catalog_writer_repository.insert_agent_configuration": {
        "agent_configuration_service.AgentConfigurationService._change",
    },
    "spend_ledger_repository.admission_closed": {
        "spend_ledger_service.reserve", "spend_ledger_service.change",
    },
    "spend_ledger_service.change": {
        "provider_dispatch_service.arm", "provider_dispatch_service.record_outcome",
        "provider_dispatch_service.freeze_profile_breach", "provider_dispatch_service.inspect",
    },
    "provider_dispatch_repository.insert_fence": {"provider_dispatch_service.arm"},
    "provider_dispatch_repository.update_outcome": {"provider_dispatch_service.record_outcome"},
    "provider_dispatch_repository.lock_fence": {
        "provider_dispatch_service.arm", "provider_dispatch_service.record_outcome",
        "provider_dispatch_service.freeze_profile_breach", "provider_dispatch_service.inspect",
        "audit_service._validate_dispatch_audit",
    },
    "spend_ledger_repository.ensure_month": {"spend_ledger_service.reserve"},
    "spend_ledger_repository.insert_reservation": {"spend_ledger_service.reserve"},
    "spend_ledger_repository.lock_month": {
        "spend_ledger_service.change", "spend_ledger_service.reserve",
    },
    "spend_ledger_repository.lock_reservation": {
        "spend_ledger_service.change", "spend_ledger_service.reserve",
    },
    "spend_ledger_repository.lock_scope": {
        "spend_ledger_service.change", "spend_ledger_service.reserve",
    },
    "spend_ledger_repository.reservation_month": {
        "spend_ledger_service.change", "spend_ledger_service.reserve",
    },
    "spend_ledger_repository.valid_start": {
        "spend_ledger_service.change", "spend_ledger_service.reserve",
    },
    "agent_definition_repository.add": {"agent_definition_service.create_agent_definition"},
    "user_repository.get_by_auth_identity": {
        "bootstrap_service.BootstrapService.create_owner",
        "identity_service.IdentityService.resolve_actor_context",
    },
    "user_repository.get_by_id": {"identity_service.IdentityService.authorize"},
    "user_repository.create_for_bootstrap": {"bootstrap_service.BootstrapService.create_owner"},
    "workspace_repository.create_for_bootstrap": {
        "bootstrap_service.BootstrapService.create_owner"
    },
    "workspace_membership_repository.find_for_identity": {
        "identity_service.IdentityService.resolve_actor_context",
        "identity_service.IdentityService.authorize"
    },
    "workspace_membership_repository.create_for_bootstrap": {
        "bootstrap_service.BootstrapService.create_owner"},
    "enterprise_object_repository.get_by_id": {
        "enterprise_object_service._transition",
        "enterprise_object_service.FreshBusinessRequest.claim",
    },
    "enterprise_object_repository.list_by_workspace": set(),
    "audit_record_repository.list_by_workspace": set(),
    "event_repository.insert": {"event_service.EventService.record"},
    "event_repository.list_for_task": {"task_view_service.TaskViewService.read"},
    "context_source_repository.read_task": {
        "task_view_service.TaskViewService.read", "runtime_execution_service._conclude",
        "runtime_result_service._insert", "runtime_review_service._insert",
    },
    "context_source_repository.read_source": {"task_view_service.TaskViewService.read"},
    "context_source_repository.list_tasks": {"task_view_service.TaskViewService.list"},
    "business_request_idempotency_repository.find": {
        "business_request_intake_service._lookup",
    },
    "business_request_idempotency_repository.insert": {
        "business_request_intake_service._insert",
    },
    "runtime_start_repository.list_for_task": {"task_view_service.TaskViewService.read"},
    "result_repository.find": {
        "task_view_service.TaskViewService.read", "runtime_result_service._lookup",
    },
    "result_review_repository.find": {
        "task_view_service.TaskViewService.read", "audit_service.AuditService.record",
        "runtime_review_service._resolve", "runtime_review_service._review_result",
    },
    "decision_repository.decision": {
        "task_view_service.TaskViewService.read", "audit_service._validate_human_outcome_audit",
    },
    "decision_repository.for_result": {"decision_service._lookup"},
    "decision_repository.history": {
        "task_view_service.TaskViewService.read", "decision_service._act",
    },
}


BOUNDARY_GUARDED_CALLERS = {
    # Decision transaction guard before replays, and guarded repository.
    ("decision_service._lookup", "decision_repository.for_result"),
    # Decision writer transaction guard before _act, and guarded repository.
    ("decision_service._act", "decision_repository.history"),
    # Guarded Decision repository entry after AuditService.record admission.
    ("audit_service._validate_human_outcome_audit", "decision_repository.decision"),
    # AuditService.record service-context branch and guarded Review repository.
    ("audit_service.AuditService.record", "result_review_repository.find"),
    # Result transaction guard and guarded Result lookup.
    ("runtime_result_service._lookup", "result_repository.find"),
    # Result transaction guard and guarded Task lookup.
    ("runtime_result_service._insert", "context_source_repository.read_task"),
    # Read-only Review resolver transaction guard and guarded Review lookup.
    ("runtime_review_service._resolve", "result_review_repository.find"),
    # Review writer transaction guard and guarded Review lookup.
    ("runtime_review_service._review_result", "result_review_repository.find"),
    # Review writer transaction guard and guarded Task lookup.
    ("runtime_review_service._insert", "context_source_repository.read_task"),
    # _execute_bound admission and guarded Task lookup.
    ("runtime_execution_service._conclude", "context_source_repository.read_task"),
}


def _check_delegation(observed, boundary_observed, expected, boundary_expected):
    assert observed == expected
    assert boundary_observed == boundary_expected
    assert all(
        not label.startswith("task_view_service.") and label != "decision_service.decide_for_token"
        for label, _ in boundary_expected
    )


@pytest.mark.parametrize("case", ["extra", "missing", "displaced", "stale", "new_boundary"])
def test_registered_read_delegation_refuses_unadmitted_delta(case):
    key = "decision_repository.history"
    new = "task_view_service.TaskViewService.read"
    legacy = "decision_service._act"
    expected = {key: {legacy, new}}
    observed = {key: set(expected[key])}
    boundary_expected = {(legacy, key)}
    boundary_observed = set(boundary_expected)
    if case == "extra":
        observed[key].add("other.run")
    elif case == "missing":
        observed[key].remove(new)
    elif case == "displaced":
        observed[key] = {legacy, "task_view_service.TaskViewService.other"}
    elif case == "stale":
        boundary_observed.clear()
    else:
        boundary_expected.add((new, key))
        boundary_observed.add((new, key))
    with pytest.raises(AssertionError):
        _check_delegation(observed, boundary_observed, expected, boundary_expected)


def test_current_business_paths_reach_require_session():
    import ast
    import hashlib
    import json
    import os

    root = Path(__file__).parents[2]
    files = {p.relative_to(root).as_posix(): p for folder in
             ("services", "repositories", "api", "cli")
             for p in (root / "backend/app" / folder).rglob("*.py")}
    v1_factory = "backend/app/v1_application.py"
    files[v1_factory] = root / v1_factory
    v1_product_policy = "backend/app/v1_product_policy.py"
    files[v1_product_policy] = root / v1_product_policy
    v1_product_custody = "backend/app/v1_product_custody.py"
    files[v1_product_custody] = root / v1_product_custody
    v1_product_connection = "backend/app/v1_product_connection.py"
    files[v1_product_connection] = root / v1_product_connection
    v1_task_list_adapter = "backend/app/v1_task_list_adapter.py"
    files[v1_task_list_adapter] = root / v1_task_list_adapter
    v1_launcher = "backend/app/v1_launcher.py"
    files[v1_launcher] = root / v1_launcher
    v1_migration_operator = "backend/app/v1_migration_operator.py"
    files[v1_migration_operator] = root / v1_migration_operator
    v1_migration_launcher = "backend/app/v1_migration_launcher.py"
    files[v1_migration_launcher] = root / v1_migration_launcher
    v1_migration_custody = "backend/app/v1_migration_custody.py"
    files[v1_migration_custody] = root / v1_migration_custody
    v1_migration_window = "backend/app/v1_migration_window.py"
    files[v1_migration_window] = root / v1_migration_window
    v1_bootstrap_adapter = "backend/app/v1_bootstrap_adapter.py"
    files[v1_bootstrap_adapter] = root / v1_bootstrap_adapter
    v1_recovery_adapter = "backend/app/v1_recovery_adapter.py"
    files[v1_recovery_adapter] = root / v1_recovery_adapter
    assert set(files) == set(CORPUS_SHA256), "new/missing static module requires review"
    observed = {key: set() for key in DELEGATED_CALLERS}
    evidence = []
    runtime_reads = set()
    dispatch_audit_calls = set()
    boundary_observed = set()
    for name, path in files.items():
        source = path.read_bytes()
        assert hashlib.sha256(source).hexdigest() == CORPUS_SHA256[name], name
        tree = ast.parse(source)
        aliases = {}
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                for alias in node.names:
                    module = node.module or ""
                    if module.startswith("app.repositories."):
                        local = module.rsplit(".", 1)[-1]
                        aliases[alias.asname or alias.name] = f"{local}.{alias.name}"
                    else:
                        aliases[alias.asname or alias.name] = alias.name
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.asname and alias.name.startswith("app.repositories."):
                        aliases[alias.asname] = alias.name.removeprefix("app.repositories.")
                    if alias.asname and alias.name == "app.services.spend_ledger_service":
                        aliases[alias.asname] = "spend_ledger_service"

        def normalize_call(target, aliases):
            if isinstance(target, ast.Name):
                return aliases.get(target.id, target.id)
            if isinstance(target, ast.Attribute):
                owner = normalize_call(target.value, aliases)
                if owner is not None:
                    return f"{owner}.{target.attr}".removeprefix("app.repositories.")
            return None

        parents = {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}
        functions = [node for node in ast.walk(tree)
                     if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))]
        # The pins freeze all other service ordering/delegation; enumerate the unguarded
        # repository call sites explicitly rather than claiming a general Python sandbox.
        for function in functions:
            owner = parents.get(function)
            label = path.stem + "." + (
                owner.name + "." if isinstance(owner, ast.ClassDef) else "") + function.name
            guard_lines = [node.lineno for node in ast.walk(function)
                           if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                           and aliases.get(node.func.id, node.func.id) == "require_session"]
            for node in ast.walk(function):
                if not isinstance(node, ast.Call):
                    continue
                key = normalize_call(node.func, aliases)
                if key in {"runtime_conclusion_repository.lock_runtime",
                           "runtime_conclusion_repository.bound_start"}:
                    runtime_reads.add((label, key))
                    if label == "provider_dispatch_service._lock_start":
                        assert any(
                            isinstance(statement, ast.Expr)
                            and isinstance(statement.value, ast.Call)
                            and isinstance(statement.value.func, ast.Name)
                            and statement.value.func.id == "require_session"
                            and statement.lineno < node.lineno
                            for statement in function.body
                        )
                if key == "AuditService.record" and path.stem == "provider_dispatch_service":
                    action, = [kw.value for kw in node.keywords if kw.arg == "action"]
                    assert isinstance(action, ast.Name) and action.id == "action"
                    dispatch_audit_calls.add(label)
                if key == "_audit" and path.stem == "provider_dispatch_service":
                    action = node.args[3]
                    assert isinstance(action, ast.Name) and action.id in {
                        "DISPATCH_ARMED", "DISPATCH_OUTCOME_RECORDED", "DISPATCH_PROFILE_BREACH",
                    }
                if key not in DELEGATED_CALLERS:
                    continue
                observed[key].add(label)
                # In these pinned callers, require_session is a standalone preceding
                # statement. Check ancestor blocks, not merely textual line numbers.
                block = function.body
                if label in DELEGATED_CALLERS["spend_ledger_service.change"]:
                    transaction, = [
                        statement for statement in block if isinstance(statement, ast.With)
                        and len(statement.items) == 1
                        and isinstance(statement.items[0].context_expr, ast.Call)
                        and isinstance(statement.items[0].context_expr.func, ast.Name)
                        and statement.items[0].context_expr.func.id == "_transaction"
                    ]
                    assert node in ast.walk(transaction)
                    block = transaction.body
                guards = [statement for statement in block
                          if isinstance(statement, ast.Expr)
                          and isinstance(statement.value, ast.Call)
                          and isinstance(statement.value.func, ast.Name)
                          and aliases.get(statement.value.func.id, statement.value.func.id)
                          == "require_session"]
                pair = (label, key)
                if pair in BOUNDARY_GUARDED_CALLERS:
                    boundary_observed.add(pair)
                    guard_line = None
                else:
                    assert any(g.lineno < node.lineno for g in guards), (label, key)
                    assert guard_lines
                    guard_line = min(g.lineno for g in guards if g.lineno < node.lineno)
                evidence.append({"caller": label, "target": key,
                                 "guard_line": guard_line, "call_line": node.lineno})
    assert runtime_reads == {
        (caller, "runtime_conclusion_repository." + method)
        for caller in ("runtime_execution_service._execute_bound",
                       "provider_dispatch_service._lock_start")
        for method in ("lock_runtime", "bound_start")
    }
    assert dispatch_audit_calls == {"provider_dispatch_service._audit"}
    _check_delegation(observed, boundary_observed, DELEGATED_CALLERS, BOUNDARY_GUARDED_CALLERS)
    payload = {"scope": "bounded application delegation; direct repository entry excluded",
               "pins": CORPUS_SHA256, "delegated_calls": evidence,
               "BOUNDARY_GUARDED_CALLERS": sorted(BOUNDARY_GUARDED_CALLERS),
               "test_only_outside_certification": [
                   key for key, value in observed.items() if not value
               ],
               "dynamic_external": "UNKNOWN", "non_session": [
                   "services/__init__.py", "services/audit_actions.py",
                   "repositories/__init__.py", "api/__init__.py", "cli/__init__.py",
                   "api/health.py"]}
    (Path(os.environ["BIZZI_EVIDENCE_DIR"]) / "STATIC_BUSINESS_PATH_INVENTORY.json").write_text(
        json.dumps(payload, indent=2) + "\n")
