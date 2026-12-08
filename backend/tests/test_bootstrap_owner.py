"""Bootstrap authentication through synthetic verifier; rollback-bound pytest only."""

import hashlib
from datetime import UTC, datetime
from unittest.mock import Mock

import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from sqlalchemy import func, select

from app.cli.bootstrap_owner import (
    BootstrapExpectedIdentityMismatch,
    BootstrapTransactionRefused,
    bootstrap_owner,
)
from app.core.config import Settings
from app.core.errors import UnauthenticatedError
from app.core.preproduction_guard import POLICY_KEY, ExecutionPolicy, ScopeViolationError
from app.models import AuditRecord, User, Workspace, WorkspaceMembership
from tests.test_supabase_verifier import ISSUER, _claims, _entry, _json, _sign

LEGACY_EXPECTED = {"expected_issuer": "synthetic-issuer", "expected_subject": "synthetic-owner"}


def synthetic_credentials(tmp_path):
    now = int(datetime.now(UTC).timestamp())
    key = ec.generate_private_key(ec.SECP256R1())
    raw = _json({
        "issuer": ISSUER,
        "version": 1,
        "valid_from": now - 60,
        "valid_until": now + 600,
        "keys": [_entry(key, not_before=now - 60, retire_at=now + 600)],
        "revoked_kids": [],
    })
    path = tmp_path / "synthetic-bootstrap-bundle.json"
    path.write_bytes(raw)
    settings = Settings(
        _env_file=None, database_url="unused",
        identity_issuer=ISSUER, identity_audience="authenticated",
        identity_trust_bundle_path=path,
        identity_trust_bundle_sha256=hashlib.sha256(raw).hexdigest(),
    )

    def token(subject="synthetic-bootstrap-owner", **overrides):
        claims = {"sub": subject, "iat": now - 5, "exp": now + 300} | overrides
        return _sign(key, _claims(**claims))

    return settings, token


def _counts(db):
    return [
        db.scalar(select(func.count()).select_from(model))
        for model in (User, Workspace, WorkspaceMembership, AuditRecord)
    ]


def test_cli_wrapper_creates_verified_owner(identity_db, verifier):
    result = bootstrap_owner(
        identity_db, token="synthetic-test-token", verifier=verifier,
        workspace_name="Synthetic CLI", **LEGACY_EXPECTED,
    )
    user = identity_db.get(User, result.user_id)
    assert (user.auth_issuer, user.auth_subject) == ("synthetic-issuer", "synthetic-owner")
    assert _counts(identity_db) == [1, 1, 1, 3]


@pytest.mark.parametrize("token", [None, "", "invalid-token"])
def test_missing_or_invalid_token_writes_nothing(identity_db, verifier, token):
    with pytest.raises(UnauthenticatedError):
        bootstrap_owner(
            identity_db, token=token, verifier=verifier,
            workspace_name="Synthetic", **LEGACY_EXPECTED,
        )
    assert _counts(identity_db) == [0, 0, 0, 0]


@pytest.mark.parametrize(
    "field,value", [("exp", 0), ("iss", "wrong-issuer"), ("aud", "wrong-audience"), ("sub", "")]
)
def test_invalid_claims_write_nothing(identity_db, verifier, field, value):
    verifier.claims[field] = value
    with pytest.raises(UnauthenticatedError):
        bootstrap_owner(
            identity_db, token="synthetic-test-token", verifier=verifier,
            workspace_name="Synthetic", **LEGACY_EXPECTED,
        )
    assert _counts(identity_db) == [0, 0, 0, 0]


def test_default_verifier_rejects_without_writes(identity_db):
    with pytest.raises(UnauthenticatedError):
        bootstrap_owner(identity_db, token="synthetic-test-token", workspace_name="Synthetic")
    assert _counts(identity_db) == [0, 0, 0, 0]



@pytest.mark.parametrize("case", ["missing", "subject", "issuer", "wrong_audience", "expired",
                                  "invalid_trust", "revoked", "stale", "bad_signature", "tampered"])
def test_real_verifier_refusals_precede_session_begin(identity_db, tmp_path, monkeypatch, case):
    from sqlalchemy.orm import Session

    original = identity_db.get_bind().engine
    with Session(original, info=identity_db.info) as fresh:
        begin = Mock(side_effect=AssertionError("unexpected transaction"))
        monkeypatch.setattr(fresh, "begin", begin)
        settings, token = synthetic_credentials(tmp_path)
        subject = "synthetic-bootstrap-owner"
        expected = {"expected_issuer": ISSUER, "expected_subject": subject}
        claims = {}
        expected_error = UnauthenticatedError
        if case in {"missing", "subject", "issuer"}:
            expected_error = BootstrapExpectedIdentityMismatch
            if case == "missing":
                del expected["expected_issuer"]
            elif case == "subject":
                expected["expected_subject"] = "other"
            else:
                expected["expected_issuer"] = "https://other.invalid/auth/v1"
        elif case == "wrong_audience":
            claims["aud"] = "wrong"
        elif case == "expired":
            claims["exp"] = int(datetime.now(UTC).timestamp()) - 1
        elif case == "invalid_trust":
            settings.identity_trust_bundle_sha256 = "0" * 64
        elif case in {"stale", "revoked"}:
            import json

            path = settings.identity_trust_bundle_path
            raw_bundle = json.loads(path.read_bytes())
            if case == "stale":
                raw_bundle["valid_until"] = int(datetime.now(UTC).timestamp()) - 1
            else:
                raw_bundle["revoked_kids"] = [raw_bundle["keys"][0]["kid"]]
            raw = _json(raw_bundle)
            path.write_bytes(raw)
            settings.identity_trust_bundle_sha256 = hashlib.sha256(raw).hexdigest()
        compact = token(subject, **claims)
        if case == "bad_signature":
            compact = _sign(ec.generate_private_key(ec.SECP256R1()))
        elif case == "tampered":
            head, payload, signature = compact.split(".")
            signature = ("A" if signature[0] != "A" else "B") + signature[1:]
            compact = ".".join((head, payload, signature))
        with pytest.raises(expected_error):
            bootstrap_owner(fresh, token=compact, settings=settings, workspace_name="Synthetic",
                            **expected)
        begin.assert_not_called()


def test_venue_refuses_before_loading_trust(identity_db, tmp_path, monkeypatch):
    settings, token = synthetic_credentials(tmp_path)
    identity_db.info[POLICY_KEY] = ExecutionPolicy("disabled")
    verifier = Mock(side_effect=AssertionError("unexpected verifier load"))
    monkeypatch.setattr("app.cli.bootstrap_owner.SupabaseTokenVerifier", verifier)
    with pytest.raises(ScopeViolationError):
        bootstrap_owner(identity_db, token=token(), workspace_name="Synthetic", settings=settings)
    verifier.assert_not_called()


def test_real_verifier_refuses_externally_owned_connection(identity_db, tmp_path):
    settings, token = synthetic_credentials(tmp_path)
    with pytest.raises(BootstrapTransactionRefused, match="own database transaction"):
        bootstrap_owner(identity_db, token=token(), workspace_name="Synthetic", settings=settings)


@pytest.mark.parametrize("session_state", ["begun", "nested", "pending"])
def test_real_verifier_refuses_preexisting_session_work(identity_db, tmp_path, session_state):
    from sqlalchemy.orm import Session

    settings, token = synthetic_credentials(tmp_path)
    with Session(identity_db.get_bind().engine, info=identity_db.info) as fresh:
        if session_state == "begun":
            fresh.begin()
        elif session_state == "nested":
            fresh.begin_nested()
        else:
            fresh.add(User())
        with pytest.raises(BootstrapTransactionRefused, match="fresh session transaction"):
            bootstrap_owner(fresh, token=token(), workspace_name="Synthetic", settings=settings)



def test_fresh_session_refuses_legacy_test_double(identity_db, verifier):
    from sqlalchemy.orm import Session

    with Session(identity_db.get_bind().engine, info=identity_db.info) as fresh:
        with pytest.raises(UnauthenticatedError):
            bootstrap_owner(
                fresh, token="synthetic-test-token", verifier=verifier, workspace_name="Synthetic",
                **LEGACY_EXPECTED,
            )
        assert not fresh.in_transaction()



def test_wrapper_refuses_split_session_binds(identity_db, tmp_path):
    from sqlalchemy.orm import Session

    settings, token = synthetic_credentials(tmp_path)
    engine = identity_db.get_bind().engine
    with Session(engine, binds={AuditRecord: engine.execution_options()},
                 info=identity_db.info) as fresh:
        with pytest.raises(BootstrapTransactionRefused, match="one database binding"):
            bootstrap_owner(fresh, token=token(), workspace_name="Synthetic", settings=settings)
        assert not fresh.in_transaction()
