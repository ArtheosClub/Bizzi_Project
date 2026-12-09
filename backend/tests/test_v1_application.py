"""Exact synthetic V1 routes, identity and denial behavior."""

from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, delete
from sqlalchemy.orm import Session

from app import main, v1_application
from app.cli.bootstrap_owner import bootstrap_owner
from app.core.config import get_settings
from app.core.preproduction_guard import (
    POLICY_KEY,
    ExecutionPolicy,
    ScopeViolationError,
    require_engine,
)
from app.models import AuditRecord, User, Workspace, WorkspaceMembership
from tests.test_bootstrap_owner import synthetic_credentials
from tests.test_supabase_verifier import ISSUER


@pytest.fixture
def client_config(execution_policy, monkeypatch, tmp_path):
    settings, sign = synthetic_credentials(tmp_path)
    for name in (
        "identity_issuer",
        "identity_audience",
        "identity_trust_bundle_path",
        "identity_trust_bundle_sha256",
    ):
        monkeypatch.setenv(name.upper(), str(getattr(settings, name)))
    get_settings.cache_clear()
    try:
        yield execution_policy, get_settings(), sign
    finally:
        get_settings.cache_clear()


def _reject_connection(*args, **kwargs):
    raise AssertionError("Unexpected database checkout")


def _assert_request_id(response):
    request_id = response.headers["X-Request-Id"]
    assert len(request_id) == 32
    assert int(request_id, 16) >= 0


def test_exact_routes_and_denials(client_config, monkeypatch):
    policy, _, _ = client_config
    monkeypatch.setattr(Engine, "connect", _reject_connection)
    app = v1_application.create_v1_application(policy=policy)
    assert isinstance(app.app, FastAPI)
    routes = []
    for route in app.app.routes:
        # FastAPI preserves the included health router as a route group.
        included = getattr(route, "original_router", None)
        routes.extend(included.routes if included is not None else [route])
    assert len(routes) == 2
    assert {(route.path, tuple(sorted(route.methods))) for route in routes} == {
        ("/health", ("GET",)),
        ("/tasks", ("GET",)),
    }
    with TestClient(app) as client:
        assert client.get("/health").json() == {"status": "ok"}
        for method, path, status in (
            ("GET", "/docs", 404),
            ("GET", "/redoc", 404),
            ("GET", "/openapi.json", 404),
            ("POST", "/business-requests", 404),
            ("POST", "/tasks/id/runs", 404),
            ("POST", "/tasks/id/decisions", 404),
            ("GET", "/tasks/id", 404),
            ("GET", "/tasks/", 404),
            ("GET", "/health/", 404),
            ("HEAD", "/tasks", 405),
            ("OPTIONS", "/tasks", 405),
            ("HEAD", "/health", 405),
            ("OPTIONS", "/health", 405),
            ("POST", "/tasks", 405),
        ):
            response = client.request(method, path, follow_redirects=False)
            assert response.status_code == status
            _assert_request_id(response)


def test_default_app_still_mounts_only_health_as_a_bizzi_operation(monkeypatch):
    monkeypatch.setattr(Engine, "connect", _reject_connection)
    with TestClient(main.app) as client:
        assert client.get("/health").status_code == 200
        assert client.get("/tasks").status_code == 404
        assert set(client.get("/openapi.json").json()["paths"]) == {"/health"}


@pytest.mark.parametrize(
    "overrides", [None, {"iss": "wrong"}, {"aud": "wrong"}, {"exp": 0}]
)
def test_bad_token_fails_before_checkout(client_config, monkeypatch, overrides):
    policy, _, sign = client_config
    monkeypatch.setattr(Engine, "connect", _reject_connection)
    headers = (
        {} if overrides is None else {"Authorization": f"Bearer {sign(**overrides)}"}
    )
    with TestClient(v1_application.create_v1_application(policy=policy)) as client:
        response = client.get("/tasks", headers=headers)
    assert response.status_code == 401
    _assert_request_id(response)


@pytest.mark.parametrize("bad_input", ["profile", "destination"])
def test_factory_refuses_before_checkout(client_config, monkeypatch, bad_input):
    policy, settings, _ = client_config
    monkeypatch.setattr(Engine, "connect", _reject_connection)
    if bad_input == "profile":
        policy = ExecutionPolicy("ci_compose")
    else:
        invalid = settings.model_copy(
            update={"database_url": settings.database_url + "?host=remote"}
        )
        monkeypatch.setattr(v1_application, "get_settings", lambda: invalid)
    with pytest.raises(ScopeViolationError):
        v1_application.create_v1_application(policy=policy)


def test_verified_owner_list_and_persisted_membership(client_config):
    policy, settings, sign = client_config
    engine = create_engine(settings.database_url)
    require_engine(engine, policy)
    subject = str(uuid4())
    token = sign(subject)
    try:
        with Session(engine, info={POLICY_KEY: policy}) as db:
            binding = bootstrap_owner(
                db,
                token=token,
                expected_issuer=ISSUER,
                expected_subject=subject,
                settings=settings,
                workspace_name="Synthetic V1",
            )
        try:
            with TestClient(
                v1_application.create_v1_application(policy=policy)
            ) as client:
                headers = {"Authorization": f"Bearer {token}"}
                response = client.get("/tasks", headers=headers)
                assert response.status_code == 200
                assert response.json() == {"items": [], "next_page_token": None}
                _assert_request_id(response)
                assert client.get(
                    "/tasks", headers={"Authorization": f"Bearer {sign('unbound')}"}
                ).status_code == 404
                with engine.begin() as conn:
                    conn.execute(
                        delete(WorkspaceMembership).where(
                            WorkspaceMembership.id == binding.membership_id
                        )
                    )
                assert client.get("/tasks", headers=headers).status_code == 404
        finally:
            with engine.begin() as conn:
                conn.execute(
                    delete(AuditRecord).where(
                        AuditRecord.workspace_id == binding.workspace_id
                    )
                )
                conn.execute(
                    delete(WorkspaceMembership).where(
                        WorkspaceMembership.id == binding.membership_id
                    )
                )
                conn.execute(
                    delete(Workspace).where(Workspace.id == binding.workspace_id)
                )
                conn.execute(delete(User).where(User.id == binding.user_id))
    finally:
        engine.dispose()
