"""Offline verifier for the pinned C2-1 Supabase user-token profile."""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import os
import re
import stat
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

from cryptography.hazmat.primitives.asymmetric import ec
from jwt.api_jws import decode_complete
from jwt.exceptions import InvalidTokenError

if TYPE_CHECKING:
    from app.core.authentication import VerifiedIdentity
    from app.core.config import Settings

_AUDIENCE = "authenticated"
_MAX_EPOCH = 4_102_444_800
_MAX_BUNDLE = 65_536
_MAX_TOKEN = 8_192
_MAX_HEADER = 1_024
_MAX_PAYLOAD = 4_096
_KID = re.compile(r"[A-Za-z0-9._-]{1,128}")
_BASE64URL = re.compile(r"[A-Za-z0-9_-]+")
_BUNDLE_FIELDS = {"issuer", "version", "valid_from", "valid_until", "keys", "revoked_kids"}
_KEY_FIELDS = {"kid", "kty", "crv", "x", "y", "alg", "use", "not_before", "retire_at"}


@dataclass(frozen=True, slots=True)
class _TrustKey:
    public_key: ec.EllipticCurvePublicKey
    not_before: int
    retire_at: int


@dataclass(frozen=True, slots=True)
class _TrustBundle:
    valid_from: int
    valid_until: int
    keys: dict[str, _TrustKey]
    revoked: frozenset[str]


def _unique_members(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError
        result[key] = value
    return result


def _reject_constant(_value: str) -> object:
    raise ValueError


def _json_object(raw: bytes) -> dict[str, object]:
    value = json.loads(
        raw.decode("utf-8"), object_pairs_hook=_unique_members, parse_constant=_reject_constant
    )
    if not isinstance(value, dict):
        raise ValueError
    return dict(value)


def _b64url(text: str) -> bytes:
    if not _BASE64URL.fullmatch(text):
        raise ValueError
    raw = base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))
    if base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=") != text:
        raise ValueError
    return raw


def _coordinate(value: object) -> int:
    if not isinstance(value, str) or len(value) != 43:
        raise ValueError
    raw = _b64url(value)
    if len(raw) != 32:
        raise ValueError
    return int.from_bytes(raw, "big")


def _int(value: object) -> int:
    if type(value) is not int:
        raise ValueError
    return value


def _epoch(value: object) -> int:
    number = _int(value)
    if not 0 < number < _MAX_EPOCH:
        raise ValueError
    return number


def _kid(value: object) -> str:
    if not isinstance(value, str) or not _KID.fullmatch(value):
        raise ValueError
    return value


def _parse_key(value: object) -> tuple[str, _TrustKey]:
    if not isinstance(value, dict) or set(value) != _KEY_FIELDS:
        raise ValueError
    if (value["kty"], value["crv"], value["alg"], value["use"]) != ("EC", "P-256", "ES256", "sig"):
        raise ValueError
    not_before, retire_at = _int(value["not_before"]), _int(value["retire_at"])
    if not_before >= retire_at:
        raise ValueError
    public_key = ec.EllipticCurvePublicNumbers(
        _coordinate(value["x"]), _coordinate(value["y"]), ec.SECP256R1()
    ).public_key()
    return _kid(value["kid"]), _TrustKey(public_key, not_before, retire_at)


def _read_regular_file(path: Path) -> bytes:
    def open_local(name: str, flags: int) -> int:
        return os.open(name, flags | os.O_NONBLOCK)

    with open(path, "rb", opener=open_local) as source:
        if not stat.S_ISREG(os.fstat(source.fileno()).st_mode):
            raise ValueError
        return source.read(_MAX_BUNDLE + 1)


def _read_bundle(path: Path, checksum: str, issuer: str) -> _TrustBundle:
    raw = _read_regular_file(path)
    if len(raw) > _MAX_BUNDLE or hashlib.sha256(raw).hexdigest() != checksum:
        raise ValueError
    bundle = _json_object(raw)
    if set(bundle) != _BUNDLE_FIELDS or bundle["issuer"] != issuer or _int(bundle["version"]) < 1:
        raise ValueError
    since, until = _int(bundle["valid_from"]), _int(bundle["valid_until"])
    if not 0 < until - since <= 366 * 86_400:
        raise ValueError
    keys, revoked = bundle["keys"], bundle["revoked_kids"]
    if not isinstance(keys, list) or not 1 <= len(keys) <= 4:
        raise ValueError
    if not isinstance(revoked, list) or len(revoked) > 64:
        raise ValueError
    public_keys: dict[str, _TrustKey] = {}
    for value in keys:
        kid, key = _parse_key(value)
        if kid in public_keys:
            raise ValueError
        public_keys[kid] = key
    return _TrustBundle(since, until, public_keys, frozenset(_kid(kid) for kid in revoked))


def _valid_issuer(issuer: str) -> bool:
    if not issuer.startswith("https://") or len(issuer) > 256:
        return False
    if not issuer.isascii() or any(ord(char) <= 32 or ord(char) == 127 for char in issuer):
        return False
    url = urlsplit(issuer)
    _ = url.port  # Validate the optional port.
    return bool(
        url.hostname
        and url.path.endswith("/auth/v1")
        and url.username is None
        and not any(delimiter in issuer for delimiter in ("?", "#", "\\"))
    )


def _system_clock() -> int:
    return time.time_ns() // 1_000_000_000


def _split_compact_token(token: str) -> list[str]:
    if not isinstance(token, str) or len(token) > _MAX_TOKEN or not token.isascii():
        raise ValueError
    return token.split(".")


def _token_segments(token: str) -> tuple[bytes, bytes]:
    header, payload, signature = _split_compact_token(token)
    raw_header, raw_payload = _b64url(header), _b64url(payload)
    if len(raw_header) > _MAX_HEADER or len(raw_payload) > _MAX_PAYLOAD:
        raise ValueError
    if len(_b64url(signature)) != 64:
        raise ValueError
    return raw_header, raw_payload


def _validate_claims(claims: dict[str, object], issuer: str, now: int) -> VerifiedIdentity:
    subject = claims.get("sub")
    if (
        claims.get("iss") != issuer
        or claims.get("aud") != _AUDIENCE
        or claims.get("role") != _AUDIENCE
        or claims.get("is_anonymous") is not False
        or not isinstance(subject, str)
        or not 1 <= len(subject) <= 255
    ):
        raise ValueError
    issued, expiry = _epoch(claims.get("iat")), _epoch(claims.get("exp"))
    if not 0 < expiry - issued <= 3600 or now >= expiry or issued > now:
        raise ValueError
    if "nbf" in claims and _epoch(claims["nbf"]) > now:
        raise ValueError
    methods = claims.get("amr")
    if claims.get("aal") != "aal2" or not isinstance(methods, list) or not methods:
        raise ValueError
    fresh_totp = False
    for entry in methods:
        if not isinstance(entry, dict) or not isinstance(entry.get("method"), str):
            raise ValueError
        stamp = _int(entry.get("timestamp"))
        if entry["method"] == "totp" and 0 <= now - stamp <= 3600:
            fresh_totp = True
    if not fresh_totp:
        raise ValueError
    from app.core.authentication import VerifiedIdentity

    return VerifiedIdentity(issuer, subject)


class SupabaseTokenVerifier:
    """Load one pinned bundle explicitly, then verify tokens without I/O."""

    def __init__(self, settings: Settings, *, clock: Callable[[], int] = _system_clock) -> None:
        issuer = settings.identity_issuer
        checksum = settings.identity_trust_bundle_sha256
        path = settings.identity_trust_bundle_path
        try:
            if (
                issuer is None
                or not _valid_issuer(issuer)
                or settings.identity_audience != _AUDIENCE
                or checksum is None
                or not re.fullmatch(r"[a-f0-9]{64}", checksum)
                or path is None
            ):
                raise ValueError
            self._bundle = _read_bundle(path, checksum, issuer)
        except (OSError, ValueError, RecursionError, binascii.Error):
            from app.core.errors import UnauthenticatedError

            raise UnauthenticatedError() from None
        self._issuer = issuer
        self._clock = clock

    def _now(self) -> int:
        try:
            return _epoch(self._clock())
        except Exception:
            from app.core.errors import UnauthenticatedError

            raise UnauthenticatedError() from None

    def verify(self, token: str) -> VerifiedIdentity:
        now = self._now()
        try:
            bundle = self._bundle
            if not bundle.valid_from <= now < bundle.valid_until:
                raise ValueError
            raw_header, raw_payload = _token_segments(token)
            header, claims = _json_object(raw_header), _json_object(raw_payload)
            if (
                header.get("alg") != "ES256"
                or header.get("typ", "JWT") != "JWT"
                or "crit" in header
            ):
                raise ValueError
            kid = _kid(header.get("kid"))
            key = bundle.keys.get(kid)
            if key is None or kid in bundle.revoked or not key.not_before <= now < key.retire_at:
                raise ValueError
            decode_complete(token, key=key.public_key, algorithms=["ES256"])
            return _validate_claims(claims, self._issuer, now)
        except (ValueError, RecursionError, InvalidTokenError, binascii.Error):
            from app.core.errors import UnauthenticatedError

            raise UnauthenticatedError() from None
