"""Contract tests with in-test P-256 keys and a single local trust file."""

import base64
import hashlib
import json
import socket
import subprocess
import sys
from copy import deepcopy
from pathlib import Path

import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from jwt.api_jws import encode

from app.core.authentication import TokenVerifier, VerifiedIdentity
from app.core.config import Settings
from app.core.errors import UnauthenticatedError
from app.core.supabase_verifier import SupabaseTokenVerifier, _epoch, _split_compact_token

NOW = 1_800_000_000
ISSUER = "https://synthetic.invalid/auth/v1"
KID = "synthetic-1"
DAY = 86_400
EPOCH_LIMIT = 4_102_444_800
SUBJECT = "synthetic-subject"
HEADER = {"alg": "ES256", "kid": KID, "typ": "JWT"}


def _json(obj):
    return json.dumps(obj, separators=(",", ":"), ensure_ascii=False).encode()


def _coordinate(number):
    return base64.urlsafe_b64encode(number.to_bytes(32, "big")).decode().rstrip("=")


def _claims(**overrides):
    return {
        "iss": ISSUER,
        "aud": "authenticated",
        "role": "authenticated",
        "is_anonymous": False,
        "sub": SUBJECT,
        "aal": "aal2",
        "amr": [{"method": "totp", "timestamp": overrides.get("iat", NOW - 5)}],
        "iat": NOW - 5,
        "exp": NOW + 60,
    } | overrides


def _entry(key, kid=KID, **overrides):
    point = key.public_key().public_numbers()
    return {
        "kid": kid,
        "alg": "ES256",
        "kty": "EC",
        "crv": "P-256",
        "use": "sig",
        "x": _coordinate(point.x),
        "y": _coordinate(point.y),
        "not_before": NOW,
        "retire_at": NOW + 600,
    } | overrides


def _sign(key, claims=None, headers=None, raw=None):
    if raw is None:
        raw = _json(_claims() if claims is None else claims)
    return encode(raw, key, algorithm="ES256", headers=HEADER if headers is None else headers)


def _sign_raw_header(key, header):
    return _sign_raw_header_with_payload(key, header, _json(_claims()))


def _sign_raw_header_with_payload(key, header, payload):
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature

    def segment(raw):
        return base64.urlsafe_b64encode(raw).rstrip(b"=")

    message = b".".join((segment(header), segment(payload)))
    der = key.sign(message, ec.ECDSA(hashes.SHA256()))
    r, s = decode_dss_signature(der)
    return b".".join((message, segment(r.to_bytes(32, "big") + s.to_bytes(32, "big")))).decode()


@pytest.fixture
def profile(tmp_path):
    key = ec.generate_private_key(ec.SECP256R1())
    bundle = {
        "issuer": ISSUER,
        "version": 1,
        "valid_from": NOW,
        "valid_until": NOW + 600,
        "keys": [_entry(key)],
        "revoked_kids": [],
    }

    def settings(raw=None, **options):
        if raw is None:
            raw = _json(bundle)
        path = tmp_path / "synthetic-bundle.json"
        path.write_bytes(raw)
        fields = {
            "database_url": "postgresql://unused.invalid/unused",
            "identity_issuer": ISSUER,
            "identity_audience": "authenticated",
            "identity_trust_bundle_path": path,
            "identity_trust_bundle_sha256": hashlib.sha256(raw).hexdigest(),
        } | options
        return Settings(_env_file=None, **fields)

    return key, bundle, settings


def test_default_and_incomplete_settings(profile):
    _, _, settings = profile
    default = Settings(_env_file=None, database_url="unused")
    for field in (
        "identity_issuer", "identity_audience", "identity_trust_bundle_path",
        "identity_trust_bundle_sha256",
    ):
        assert getattr(default, field) is None
        with pytest.raises(UnauthenticatedError):
            SupabaseTokenVerifier(settings(**{field: None}))


@pytest.mark.parametrize("issuer", [
    "http://synthetic.invalid/auth/v1", "https:///auth/v1", ISSUER + "?x=/auth/v1",
    ISSUER + "#/auth/v1", "https://user@synthetic.invalid/auth/v1",
    "https://synthetic.invalid:bad/auth/v1", "https://synthetic.invalid/auth/v2",
])
def test_bad_issuer_setting(profile, issuer):
    _, bundle, settings = profile
    bundle["issuer"] = issuer
    with pytest.raises(UnauthenticatedError):
        SupabaseTokenVerifier(settings(identity_issuer=issuer))


@pytest.mark.parametrize(("length", "accepted"), [(256, True), (257, False)])
def test_issuer_length(profile, length, accepted):
    key, bundle, settings = profile
    prefix = "https://synthetic.invalid/"
    issuer = prefix + "x" * (length - len(prefix) - len("/auth/v1")) + "/auth/v1"
    bundle["issuer"] = issuer
    settings_value = settings(identity_issuer=issuer)
    if accepted:
        verifier = SupabaseTokenVerifier(settings_value, clock=lambda: NOW)
        assert verifier.verify(_sign(key, _claims(iss=issuer))) == VerifiedIdentity(issuer, SUBJECT)
    else:
        with pytest.raises(UnauthenticatedError):
            SupabaseTokenVerifier(settings_value)


@pytest.mark.parametrize("options", [
    {"identity_audience": "other"},
    {"identity_trust_bundle_sha256": "0" * 64},
    {"identity_trust_bundle_sha256": "A" * 64},
    {"identity_trust_bundle_sha256": "a" * 63},
    {"identity_trust_bundle_sha256": "a" * 65},
    {"identity_issuer": "https://other.invalid/auth/v1"},
])
def test_invalid_settings_or_bundle_binding(profile, options):
    _, _, settings = profile
    with pytest.raises(UnauthenticatedError):
        SupabaseTokenVerifier(settings(**options))


def test_returns_only_verified_identity_and_ignores_remote_key_hints(profile):
    key, _, settings = profile
    verifier: TokenVerifier = SupabaseTokenVerifier(settings(), clock=lambda: NOW)
    signed = _sign(key, _claims(extra="ignored"), headers=HEADER | {
        "jku": "https://unused.invalid/jwks",
        "jwk": {"broken": True},
        "x5u": "https://unused.invalid/cert",
        "x5c": [42],
    })
    assert verifier.verify(signed) == VerifiedIdentity(ISSUER, SUBJECT)


@pytest.mark.parametrize("headers", [
    {"alg": "ES256"},
    {"alg": "ES256", "kid": "unknown"},
    {"alg": "ES256", "kid": 42},
    HEADER | {"typ": "not-JWT"},
    HEADER | {"typ": None},
    HEADER | {"crit": []},
])
def test_bad_headers(profile, headers):
    key, _, settings = profile
    verifier = SupabaseTokenVerifier(settings(), clock=lambda: NOW)
    with pytest.raises(UnauthenticatedError):
        verifier.verify(_sign_raw_header(key, _json(headers)))


@pytest.mark.parametrize("algorithm", ["RS256", "HS256", "none"])
def test_other_algorithms_rejected(profile, algorithm):
    key, _, settings = profile
    verifier = SupabaseTokenVerifier(settings(), clock=lambda: NOW)
    token = _sign_raw_header(key, _json(HEADER | {"alg": algorithm}))
    with pytest.raises(UnauthenticatedError):
        verifier.verify(token)


def test_tampered_signature_and_no_secret_echo(profile, caplog, capsys):
    key, _, settings = profile
    verifier = SupabaseTokenVerifier(settings(), clock=lambda: NOW)
    original = _sign(key)
    prefix, signature = original.rsplit(".", 1)
    token = prefix + "." + ("B" if signature[0] == "A" else "A") + signature[1:]
    with pytest.raises(UnauthenticatedError) as rejected:
        verifier.verify(token)
    output = capsys.readouterr()
    assert not caplog.text and not output.out and not output.err
    assert token not in str(rejected.value)
    assert SUBJECT not in str(rejected.value)


@pytest.mark.parametrize(("field", "value"), [
    ("iss", 3), ("iss", ISSUER.upper()), ("aud", ["authenticated"]), ("aud", "other"),
    ("sub", ""), ("sub", False), ("role", "service_role"), ("role", True),
    ("is_anonymous", True), ("is_anonymous", 0), ("is_anonymous", "false"),
    ("iat", True), ("iat", float(NOW)), ("iat", 0), ("iat", EPOCH_LIMIT),
    ("exp", False), ("exp", float(NOW)), ("exp", 0), ("exp", EPOCH_LIMIT),
    ("nbf", True), ("nbf", 0), ("nbf", EPOCH_LIMIT), ("nbf", None), ("nbf", float(NOW)),
])
def test_claim_wrong_type_or_value(profile, field, value):
    key, _, settings = profile
    verifier = SupabaseTokenVerifier(settings(), clock=lambda: NOW)
    with pytest.raises(UnauthenticatedError):
        verifier.verify(_sign(key, _claims(**{field: value})))


@pytest.mark.parametrize("entries", [
    None, [], {}, [None], [{}], [{"timestamp": NOW}], [{"method": "totp"}],
    [{"method": "totp", "timestamp": True}], [{"method": "totp", "timestamp": float(NOW)}],
    [{"method": "totp", "timestamp": NOW - 3601}], [{"method": "totp", "timestamp": NOW + 1}],
    [{"method": "mfa/totp", "timestamp": NOW}], [{"method": "phone", "timestamp": NOW}],
    [{"method": "totp", "timestamp": NOW}, {"method": 1, "timestamp": NOW}],
    [{"method": "totp", "timestamp": NOW}, None],
])
def test_bad_amr(profile, entries):
    key, _, settings = profile
    with pytest.raises(UnauthenticatedError):
        verifier = SupabaseTokenVerifier(settings(), clock=lambda: NOW)
        verifier.verify(_sign(key, _claims(amr=entries)))


def test_fresh_totp_inclusive_boundary_single_clock(profile):
    key, _, settings = profile
    times = iter([NOW])
    verifier = SupabaseTokenVerifier(settings(), clock=lambda: next(times))
    entries = [{"method": "password", "timestamp": NOW}, {"method": "totp", "timestamp": NOW-3600}]
    assert verifier.verify(_sign(key, _claims(amr=entries))) == VerifiedIdentity(ISSUER, SUBJECT)


@pytest.mark.parametrize("field", [
    "iss", "aud", "sub", "role", "is_anonymous", "iat", "exp", "aal", "amr",
])
def test_required_claim_missing(profile, field):
    key, _, settings = profile
    verifier = SupabaseTokenVerifier(settings(), clock=lambda: NOW)
    claims = _claims()
    del claims[field]
    with pytest.raises(UnauthenticatedError):
        verifier.verify(_sign(key, claims))


@pytest.mark.parametrize(("patch", "accepted"), [
    ({"sub": "a"}, True), ({"sub": "а" * 255}, True), ({"sub": "а" * 256}, False),
    ({"iat": NOW, "exp": NOW + 3600}, True), ({"iat": NOW, "exp": NOW + 3601}, False),
    ({"aal": "aal1"}, False), ({"aal": ["aal2"]}, False),
    ({"iat": NOW + 30}, False), ({"iat": NOW + 1}, False),
    ({"nbf": NOW + 30}, False), ({"nbf": NOW + 1}, False), ({"nbf": NOW}, True),
    ({"exp": NOW + 1}, True), ({"exp": NOW, "nbf": NOW + 30}, False),
    ({"exp": NOW - 1}, False), ({"iat": NOW + 1, "exp": NOW + 1}, False),
    ({"iat": NOW + 2, "exp": NOW + 1}, False),
])
def test_claim_boundaries(profile, patch, accepted):
    key, _, settings = profile
    verifier = SupabaseTokenVerifier(settings(), clock=lambda: NOW)
    token = _sign(key, _claims(**patch))
    if accepted:
        assert verifier.verify(token) == VerifiedIdentity(ISSUER, patch.get("sub", SUBJECT))
    else:
        with pytest.raises(UnauthenticatedError):
            verifier.verify(token)


@pytest.mark.parametrize("value", [1, EPOCH_LIMIT - 1])
def test_epoch_parser_accepts_inclusive_endpoints(value):
    assert _epoch(value) == value


@pytest.mark.parametrize(("field", "value"), [
    ("iat", 1), ("iat", EPOCH_LIMIT - 2),
    ("exp", 2), ("exp", EPOCH_LIMIT - 1),
    ("nbf", 1), ("nbf", EPOCH_LIMIT - 1),
])
def test_claim_epoch_reachable_endpoints(profile, field, value):
    key, bundle, settings = profile
    now = max(1, value - (field == "exp" or value == EPOCH_LIMIT - 1))
    bundle.update(valid_from=now, valid_until=now + 5)
    bundle["keys"] = [_entry(key, not_before=now, retire_at=now + 5)]
    verifier = SupabaseTokenVerifier(settings(), clock=lambda: now)
    claims = _claims(iat=now, exp=min(now + 2, EPOCH_LIMIT - 1))
    claims[field] = value
    if field == "nbf" and value > now:
        with pytest.raises(UnauthenticatedError):
            verifier.verify(_sign(key, claims))
        return
    assert verifier.verify(_sign(key, claims)) == VerifiedIdentity(ISSUER, SUBJECT)


@pytest.mark.parametrize("value", [True, float(NOW), None, 0, EPOCH_LIMIT])
def test_unreliable_clock(profile, value):
    key, _, settings = profile
    verifier = SupabaseTokenVerifier(settings(), clock=lambda: value)
    with pytest.raises(UnauthenticatedError):
        verifier.verify(_sign(key))


def test_clock_exception_is_sanitized(profile):
    key, _, settings = profile

    def fail():
        raise OSError("private clock detail")

    verifier = SupabaseTokenVerifier(settings(), clock=fail)
    with pytest.raises(UnauthenticatedError) as exc:
        verifier.verify(_sign(key))
    assert "private clock detail" not in str(exc.value)


@pytest.mark.parametrize(("header_len", "payload_len", "accepted"), [
    (1024, 4096, True), (1025, 4096, False), (1024, 4097, False),
])
def test_decoded_component_limits(profile, header_len, payload_len, accepted):
    key, _, settings = profile
    raw_header = _json(HEADER).ljust(header_len, b" ")
    raw_payload = _json(_claims()).ljust(payload_len, b" ")
    # Reuse the raw-header signing helper while providing the exact raw payload.
    token = _sign_raw_header_with_payload(key, raw_header, raw_payload)
    verifier = SupabaseTokenVerifier(settings(), clock=lambda: NOW)
    if accepted:
        assert len(token) == 6916
        assert verifier.verify(token) == VerifiedIdentity(ISSUER, SUBJECT)
    else:
        with pytest.raises(UnauthenticatedError):
            verifier.verify(token)


def test_outer_wire_size_guard_before_es256_component_guards(profile):
    _, _, settings = profile
    # ES256 and the decoded component caps limit valid tokens to 6916 bytes.
    # Test the 8192-byte outer guard at its stage, then fail closed downstream.
    prefix = "A.A."
    at_limit = prefix + "A" * (8192 - len(prefix))
    assert len(_split_compact_token(at_limit)) == 3
    with pytest.raises(ValueError):
        _split_compact_token(at_limit + "A")
    verifier = SupabaseTokenVerifier(settings(), clock=lambda: NOW)
    for token in (at_limit, at_limit + "A"):
        with pytest.raises(UnauthenticatedError):
            verifier.verify(token)


@pytest.mark.parametrize("token", [None, b"a.b.c", "", "é.b.c", "a.b", "a.b.c.d", "a..c", "a.b.c="])
def test_compact_format_rejected(profile, token):
    _, _, settings = profile
    with pytest.raises(UnauthenticatedError):
        SupabaseTokenVerifier(settings(), clock=lambda: NOW).verify(token)


@pytest.mark.parametrize(("header", "raw"), [
    (b'{"alg":"ES256","kid":"synthetic-1","kid":"synthetic-1"}', None),
    (b'{"alg":"ES256","kid":"synthetic-1","extra":{"x":1,"x":2}}', None),
    (None, b'{"a":1,"a":2}'),
    (None, b'{"a":{"b":1,"b":2}}'),
    (None, b'[]'),
    (b'[]', None),
])
def test_duplicate_or_non_object_token_json(profile, header, raw):
    key, _, settings = profile
    token = _sign_raw_header_with_payload(key, header or _json(HEADER), raw or _json(_claims()))
    with pytest.raises(UnauthenticatedError):
        SupabaseTokenVerifier(settings(), clock=lambda: NOW).verify(token)


@pytest.mark.parametrize(("length", "accepted"), [(65_536, True), (65_537, False)])
def test_bundle_byte_limit(profile, length, accepted):
    key, bundle, settings = profile
    value = settings(_json(bundle).ljust(length, b" "))
    if accepted:
        assert SupabaseTokenVerifier(value, clock=lambda: NOW).verify(_sign(key))
    else:
        with pytest.raises(UnauthenticatedError):
            SupabaseTokenVerifier(value)


@pytest.mark.parametrize(("patch", "accepted"), [
    ({"keys": 0}, False), ({"keys": 1}, True), ({"keys": 4}, True), ({"keys": 5}, False),
    ({"revoked": 0}, True), ({"revoked": 64}, True), ({"revoked": 65}, False),
    ({"days": 366}, True), ({"days": 366, "extra_seconds": 1}, False),
])
def test_bundle_collection_and_duration_limits(profile, patch, accepted):
    key, bundle, settings = profile
    if "keys" in patch:
        bundle["keys"] = [_entry(key, KID if i == 0 else f"k-{i}") for i in range(patch["keys"])]
    if "revoked" in patch:
        bundle["revoked_kids"] = [f"revoked-{i}" for i in range(patch["revoked"])]
    if "days" in patch:
        bundle["valid_until"] = NOW + patch["days"] * DAY + patch.get("extra_seconds", 0)
    if accepted:
        assert SupabaseTokenVerifier(settings(), clock=lambda: NOW).verify(_sign(key))
    else:
        with pytest.raises(UnauthenticatedError):
            SupabaseTokenVerifier(settings())


@pytest.mark.parametrize(("kid", "accepted"), [
    ("a", True), ("a" * 128, True), ("a" * 129, False), ("", False), ("ø", False), ("x/y", False),
])
def test_key_id_boundaries(profile, kid, accepted):
    key, bundle, settings = profile
    verifier = SupabaseTokenVerifier(settings(), clock=lambda: NOW)
    token = _sign(key, headers=HEADER | {"kid": kid})
    if accepted:
        bundle["keys"][0]["kid"] = kid
        assert SupabaseTokenVerifier(settings(), clock=lambda: NOW).verify(token)
    else:
        with pytest.raises(UnauthenticatedError):
            verifier.verify(token)
        bundle["keys"][0]["kid"] = kid
        with pytest.raises(UnauthenticatedError):
            SupabaseTokenVerifier(settings())
        bundle["keys"][0]["kid"] = KID
        bundle["revoked_kids"] = [kid]
        with pytest.raises(UnauthenticatedError):
            SupabaseTokenVerifier(settings())


@pytest.mark.parametrize(("field", "value"), [
    ("d", "secret"), ("unused", 1), ("kty", "RSA"), ("crv", "P-384"), ("alg", "RS256"),
    ("use", "enc"), ("not_before", True), ("retire_at", float(NOW)), ("retire_at", NOW),
    ("x", "A" * 42), ("x", "A" * 44), ("y", "A" * 42 + "="), ("y", 1),
])
def test_invalid_bundle_key_members(profile, field, value):
    _, bundle, settings = profile
    bundle["keys"][0][field] = value
    with pytest.raises(UnauthenticatedError):
        SupabaseTokenVerifier(settings())


def test_invalid_point_and_duplicate_kid(profile):
    _, bundle, settings = profile
    bundle["keys"] += deepcopy(bundle["keys"])
    with pytest.raises(UnauthenticatedError):
        SupabaseTokenVerifier(settings())
    bundle["keys"].pop()
    bundle["keys"][0].update(x="A" * 43, y="A" * 43)
    with pytest.raises(UnauthenticatedError):
        SupabaseTokenVerifier(settings())


@pytest.mark.parametrize("patch", [
    {"version": 0}, {"version": True}, {"valid_from": False}, {"valid_until": NOW},
    {"valid_until": float(NOW + 100)}, {"unknown": "unadmitted"},
])
def test_invalid_bundle_members(profile, patch):
    _, bundle, settings = profile
    bundle.update(patch)
    with pytest.raises(UnauthenticatedError):
        SupabaseTokenVerifier(settings())


@pytest.mark.parametrize("raw", [b'{', b'\xff', b'[]', b'{"version":1,"version":2}'])
def test_bad_bundle_json(profile, raw):
    _, _, settings = profile
    with pytest.raises(UnauthenticatedError):
        SupabaseTokenVerifier(settings(raw))


def test_bundle_and_key_deadlines_are_checked_on_every_verify(profile):
    key, bundle, settings = profile
    next_key = ec.generate_private_key(ec.SECP256R1())
    bundle["keys"][0]["retire_at"] = NOW + 10
    bundle["keys"].append(_entry(next_key, "next", not_before=NOW + 5))
    clock = [NOW - 1]
    verifier = SupabaseTokenVerifier(settings(), clock=lambda: clock[0])
    old = _sign(key, _claims(exp=NOW + 1000))
    new = _sign(next_key, _claims(exp=NOW + 1000), HEADER | {"kid": "next"})
    for now, expected in [
        (NOW - 1, (False, False)), (NOW, (True, False)), (NOW + 4, (True, False)),
        (NOW + 5, (True, True)), (NOW + 9, (True, True)), (NOW + 10, (False, True)),
        (NOW + 599, (False, True)), (NOW + 600, (False, False)),
    ]:
        clock[0] = now
        for token, accepted in zip((old, new), expected, strict=True):
            if accepted:
                assert verifier.verify(token)
            else:
                with pytest.raises(UnauthenticatedError):
                    verifier.verify(token)


def test_revocation_overrides_an_active_key(profile):
    key, bundle, settings = profile
    bundle["revoked_kids"] = [KID]
    verifier = SupabaseTokenVerifier(settings(), clock=lambda: NOW)
    with pytest.raises(UnauthenticatedError):
        verifier.verify(_sign(key))


def test_import_without_data_io_or_network():
    script = """
import builtins, io, os, socket
def forbidden(*args, **kwargs):
    raise AssertionError('data I/O during import')
builtins.open = io.open = os.open = forbidden
socket.create_connection = socket.getaddrinfo = forbidden
import app.core.supabase_verifier
"""
    subprocess.run([sys.executable, "-B", "-c", script], check=True, cwd=Path(__file__).parents[1])


def test_construct_reads_one_file_verification_reuses_pinned_keys(profile, monkeypatch):
    key, _, settings = profile
    config = settings()
    real_open = open
    reads = []

    def spy(path, mode, **kwargs):
        assert path == config.identity_trust_bundle_path and mode == "rb"
        reads.append(path)
        return real_open(path, mode, **kwargs)

    def forbidden(*args, **kwargs):
        raise AssertionError("network on offline verifier path")

    monkeypatch.setattr("app.core.supabase_verifier.open", spy, raising=False)
    monkeypatch.setattr(socket, "create_connection", forbidden)
    monkeypatch.setattr(socket, "getaddrinfo", forbidden)
    monkeypatch.setattr(socket, "socket", forbidden)
    verifier = SupabaseTokenVerifier(config, clock=lambda: NOW)
    config.identity_trust_bundle_path.unlink()
    token = _sign(key, headers=HEADER | {"jku": "https://unused.invalid"})
    assert verifier.verify(token) == VerifiedIdentity(ISSUER, SUBJECT)
    assert verifier.verify(token) == VerifiedIdentity(ISSUER, SUBJECT)
    assert reads == [config.identity_trust_bundle_path]
