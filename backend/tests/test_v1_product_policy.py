"""Validation-only coverage using fixture bytes and non-connecting spies."""

import builtins
import json
from hashlib import sha256
from unittest.mock import Mock

import pytest

from app.core.preproduction_guard import (
    LOCAL_TEST_POLICY,
    POLICY_KEY,
    ScopeViolationError,
    require_business_policy,
    require_engine,
    require_policy,
    require_session,
    require_test_destination,
    resolve_policy,
)
from app.v1_product_policy import DatabaseDestination, ProductManifestError, parse_manifest

DESTINATION = DatabaseDestination(
    "postgresql+psycopg", "127.0.0.1", 5544, "fixture_product", "synthetic-instance",
    "synthetic-volume",
)


def fixture_data():
    return {
        "version": 1,
        "owner": "Fixture Owner",
        "venue": "Fixture Mac",
        "operations": ["task_list", "bootstrap", "recovery"],
        "database": {
            "driver": DESTINATION.driver,
            "address": DESTINATION.address,
            "port": DESTINATION.port,
            "name": DESTINATION.name,
            "server_id": DESTINATION.server_id,
            "volume_id": DESTINATION.volume_id,
            "roles": {"task_list": "fixture_read", "bootstrap": "fixture_write",
                      "recovery": "fixture_recover"},
        },
        "identity": {
            "issuer": "https://fixture.invalid/auth/v1",
            "audience": "fixture-audience",
            "verifier_bundle_path": "/fixture/public-keys.json",
            "verifier_bundle_sha256": "a" * 64,
        },
        "listener": {"address": "127.0.0.1", "port": 8181},
    }


def encode(data):
    return json.dumps(data, ensure_ascii=False).encode()


def parse_fixture(raw):
    return parse_manifest(
        raw, expected_sha256=sha256(raw).hexdigest(), expected_destination=DESTINATION
    )


def test_validated_configuration_is_data_and_does_not_read(monkeypatch):
    raw = encode(fixture_data())
    forbidden = Mock(side_effect=AssertionError("unexpected file access"))
    with monkeypatch.context() as patch:
        patch.setattr(builtins, "open", forbidden)
        model = parse_fixture(raw)
    forbidden.assert_not_called()
    assert model.database == DESTINATION
    assert model.database_roles.bootstrap == "fixture_write"
    assert model.identity.verifier_bundle_path == "/fixture/public-keys.json"
    assert model.operations == ("task_list", "bootstrap", "recovery")
    assert model.owner == "Fixture Owner"


def test_digest_is_independent_and_exact_bytes():
    raw = encode(fixture_data())
    digest = sha256(raw).hexdigest()
    for payload, pin in ((raw, None), (raw, ""), (raw, digest.upper()), (raw+b" ", digest)):
        with pytest.raises(ProductManifestError, match="^V1 product manifest refused$"):
            parse_manifest(payload, expected_sha256=pin, expected_destination=DESTINATION)
    with pytest.raises(TypeError):
        parse_manifest(raw, expected_destination=DESTINATION)
    with pytest.raises(ProductManifestError):
        parse_manifest(raw, expected_sha256=digest, expected_destination=None)


@pytest.mark.parametrize("raw", [
    b"", b"[" * 16_385, b"[" * 1500 + b"]" * 1500, b"null",
    b'{"version":1,"version":1}', b'{"x":{"role":1,"role":1}}', b'"\xff"',
])
def test_bad_bytes_are_refused(raw):
    with pytest.raises(ProductManifestError):
        parse_fixture(raw)


@pytest.mark.parametrize(("section", "key", "supplied"), [
    (None, "version", True),
    (None, "version", 2),
    (None, "operations", ["task_list", "bootstrap", "provider"]),
    (None, "owner", " Fixture Owner"),
    (None, "venue", "Fixture\nMac"),
    (None, "unknown", "synthetic"),
    ("database", "address", "localhost"),
    ("database", "address", "127.0.0.2"),
    ("database", "name", "bizzi_test"),
    ("database", "port", True),
    ("database", "port", 65536),
    ("database", "port", 5545),
    ("database", "driver", "postgresql"),
    ("database", "server_id", "other-instance"),
    ("database", "volume_id", "other-volume"),
    ("database", "options", "?service=test"),
    ("database", "roles", {"task_list": "read", "bootstrap": "read", "recovery": "read"}),
    ("database", "roles", {"task_list": "read", "bootstrap": "write", "recovery": "read"}),
    ("database", "roles", {"task_list": "read", "bootstrap": "read", "recovery": "recover"}),
    ("database", "roles", {"task_list": "read", "bootstrap": "write", "recovery": "write"}),
    ("database", "roles", {"task_list": "read", "bootstrap": "read", "recovery": "read"}),
    ("database", "roles", {"task_list": "bizzi", "bootstrap": "write", "recovery": "read"}),
    ("identity", "issuer", "https://fixture.invalid/auth/v1?alias=1"),
    ("identity", "verifier_bundle_path", "/fixture/../keys.json"),
    ("identity", "verifier_bundle_sha256", "Z" * 64),
    ("listener", "address", "0.0.0.0"),
    ("listener", "port", DESTINATION.port),
])
def test_strict_scope_or_destination_refusal(section, key, supplied):
    data = fixture_data()
    (data if section is None else data[section])[key] = supplied
    with pytest.raises(ProductManifestError) as error:
        parse_fixture(encode(data))
    assert str(error.value) == "V1 product manifest refused"


def test_missing_field_and_inline_digest_are_refused():
    data = fixture_data()
    del data["listener"]
    with pytest.raises(ProductManifestError):
        parse_fixture(encode(data))
    data = fixture_data()
    data["expected_sha256"] = "a" * 64
    with pytest.raises(ProductManifestError):
        parse_fixture(encode(data))


def test_generic_guards_refuse_product_data_before_checkout_or_session_bind():
    manifest = parse_fixture(encode(fixture_data()))
    engine = Mock()
    engine.url = "postgresql+psycopg://bizzi@localhost:5433/bizzi_test"
    session = Mock(info={POLICY_KEY: manifest})
    for guard in (require_policy, require_business_policy):
        with pytest.raises(ScopeViolationError):
            guard(manifest)
    with pytest.raises(ScopeViolationError):
        resolve_policy("product_v1")
    with pytest.raises(ScopeViolationError):
        require_engine(engine, manifest)
    with pytest.raises(ScopeViolationError):
        require_session(session)
    engine.connect.assert_not_called()
    session.get_bind.assert_not_called()
    session.execute.assert_not_called()
    session.add.assert_not_called()
    session.flush.assert_not_called()


def test_existing_local_profile_still_accepts_test_destination(monkeypatch):
    from app.core.preproduction_guard import PG_OVERRIDES

    for name in PG_OVERRIDES:
        monkeypatch.delenv(name, raising=False)
    assert resolve_policy("local_test") == LOCAL_TEST_POLICY
    require_test_destination("postgresql+psycopg://bizzi@localhost:5433/bizzi_test")
