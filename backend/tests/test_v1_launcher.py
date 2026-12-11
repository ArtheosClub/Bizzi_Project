import builtins
import os
import socket
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from app import v1_launcher
from app.core.config import Settings
from app.core.errors import AccessDeniedError
from app.schemas.task_journey import InvalidTaskPageToken
from app.v1_product_connection import ProductConnectionError
from tests.test_bootstrap_owner import synthetic_credentials
from tests.test_v1_product_policy import DESTINATION, encode, fixture_data

PINS = {
    "EXPECTED_MANIFEST_SHA256": "a" * 64,
    "EXPECTED_DESTINATION": DESTINATION,
    "MANIFEST_PATH": "/synthetic-fixture/manifest.json",
    "TASK_LIST_CREDENTIAL_PATH": "/synthetic-fixture/credential",
    "EXPECTED_UID": 501,
}


def _deny(*args, **kwargs):
    raise AssertionError("Unexpected I/O")


@pytest.mark.parametrize("missing", [*PINS, None])
def test_admit_refuses_even_with_all_pins(monkeypatch, missing):
    assert all(getattr(v1_launcher, name) is None for name in PINS)
    for name, value in PINS.items():
        monkeypatch.setattr(v1_launcher, name, None if name == missing else value)
    with monkeypatch.context() as patch:
        for obj, attr in (
            (builtins, "open"), (os, "open"), (os, "getenv"), (socket, "socket"),
            (Engine, "connect"), (v1_launcher, "create_task_list_engine"),
            (v1_launcher, "read_credential"),
        ):
            patch.setattr(obj, attr, _deny)
        patch.setattr(os, "environ", Mock(spec_set=[]))
        with pytest.raises(v1_launcher.LaunchRefused, match="^V1 launch refused$"):
            v1_launcher.admit()


def test_admission_cannot_be_constructed_without_sentinel():
    with pytest.raises(v1_launcher.LaunchRefused):
        v1_launcher._Admission(None, None, None)
    with pytest.raises(v1_launcher.LaunchRefused):
        v1_launcher._create_fixture_application(object())


@pytest.fixture
def artifact():
    effective_uid = os.geteuid()
    assert effective_uid > 0
    with TemporaryDirectory(prefix="bizzi-launcher-fixture-", dir=Path.home().resolve()) as temp:
        path = Path(temp)
        settings, sign = synthetic_credentials(path)
        fixture = fixture_data()
        fixture["identity"] = {
            "issuer": settings.identity_issuer,
            "audience": settings.identity_audience,
            "verifier_bundle_path": str(settings.identity_trust_bundle_path),
            "verifier_bundle_sha256": settings.identity_trust_bundle_sha256,
        }
        manifest = path / "manifest.json"
        manifest.write_bytes(encode(fixture))
        raw = manifest.read_bytes()
        credential = path / "fixture-credential"
        credential.write_bytes(b"synthetic-route-value\n")
        credential.chmod(0o600)
        yield raw, {
            "expected_sha256": sha256(raw).hexdigest(),
            "expected_destination": DESTINATION,
            "credential_path": str(credential),
            "expected_uid": effective_uid,
        }, sign


def test_bad_manifest_refuses_before_credential(artifact, monkeypatch):
    raw, pins, _ = artifact
    mark = Mock(side_effect=_deny)
    monkeypatch.setattr(v1_launcher, "read_credential", mark)
    with pytest.raises(v1_launcher.LaunchRefused) as refused:
        v1_launcher._assemble_fixture(raw + b" ", **pins)
    assert refused.value.__cause__ is refused.value.__context__ is None
    mark.assert_not_called()


def test_verifier_refusal_disposes_the_lazy_engine(artifact, monkeypatch):
    raw, pins, _ = artifact
    engine = Mock()
    monkeypatch.setattr(v1_launcher, "create_task_list_engine", Mock(return_value=engine))
    monkeypatch.setattr(v1_launcher, "SupabaseTokenVerifier",
                        Mock(side_effect=ValueError("synthetic private detail")))
    with pytest.raises(v1_launcher.LaunchRefused, match="^V1 launch refused$") as caught:
        v1_launcher._assemble_fixture(raw, **pins)
    assert caught.value.__cause__ is caught.value.__context__ is None
    engine.dispose.assert_called_once_with()


@pytest.fixture
def fixture_client(artifact, monkeypatch):
    raw, pins, sign = artifact
    with monkeypatch.context() as patch:
        patch.setattr(Settings, "__init__", _deny)
        patch.setattr(Settings, "_settings_build_values", _deny)
        patch.setattr(Engine, "connect", _deny)
        admission = v1_launcher._assemble_fixture(raw, **pins)
    monkeypatch.setattr(Engine, "connect", _deny)
    try:
        composed = v1_launcher._create_fixture_application(admission)
        with TestClient(composed) as client:
            yield composed, client, {"Authorization": f"Bearer {sign()}"}
    finally:
        admission.engine.dispose()


def test_app_contains_only_the_two_fixture_routes(fixture_client):
    composed, client, _ = fixture_client
    routes = []
    for route in composed.app.routes:
        group = getattr(route, "original_router", None)
        routes.extend(group.routes if group is not None else [route])
    assert len(routes) == 2
    assert {(route.path, tuple(sorted(route.methods))) for route in routes} == {
        ("/health", ("GET",)), ("/tasks", ("GET",)),
    }
    health = client.get("/health")
    assert health.json() == {"status": "ok"}
    assert len(health.headers["X-Request-Id"]) == 32
    for target in ("/docs", "/redoc", "/openapi.json", "/tasks/"):
        assert client.get(target, follow_redirects=False).status_code == 404


@pytest.mark.parametrize(("query", "field"), [
    ("?page_size=051", "page_size"),
    ("?page_size=51", "page_size"),
    ("?page_token=", "page_token"),
    ("?page_size=2&page_size=3", "parameters"),
    ("?workspace_id=fixture", "parameters"),
])
def test_http_authentication_precedes_query_validation(fixture_client, query, field):
    _, client, headers = fixture_client
    assert client.get(f"/tasks{query}").status_code == 401
    validation = client.get(f"/tasks{query}", headers=headers)
    assert validation.status_code == 422
    assert validation.json()["error"]["details"][0]["field"] == field
    assert len(validation.headers["X-Request-Id"]) == 32


@pytest.mark.parametrize(("problem", "status", "code"), [
    (AccessDeniedError, 404, "not_found"),
    (ProductConnectionError, 500, "internal_error"),
    (InvalidTaskPageToken, 422, "validation_error"),
])
def test_http_errors_preserve_fixed_envelopes(
    fixture_client, monkeypatch, caplog, problem, status, code,
):
    _, client, headers = fixture_client
    call = Mock(side_effect=problem)
    monkeypatch.setattr(v1_launcher, "list_tasks", call)
    response = client.get("/tasks?page_token=fixture", headers=headers)
    assert response.status_code == status
    assert response.json()["error"]["code"] == code
    assert call.call_args.kwargs["page_size"] == 20
    assert call.call_args.kwargs["request_id"] == response.headers["X-Request-Id"]
    assert "Unhandled exception" not in caplog.text
    if status == 500:
        assert response.json() == {
            "error": {"code": "internal_error", "message": "Unexpected server error."},
        }
