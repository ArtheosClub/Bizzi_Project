"""Parse pinned V1 product manifest fixtures into immutable configuration data."""

import json
import re
from dataclasses import dataclass
from hashlib import sha256
from hmac import compare_digest

_MAX_MANIFEST_BYTES = 16_384
_OPERATIONS = ("task_list", "bootstrap", "recovery")
_LOOPBACK = {"127.0.0.1", "::1"}
_SHA256 = re.compile(r"[0-9a-f]{64}")
_IDENTIFIER = re.compile(r"[a-z][a-z0-9_]{0,62}")
_ISSUER = re.compile(
    r"https://[a-z0-9]+(?:[.-][a-z0-9]+)+(?:/[A-Za-z0-9_-]+)*"
)


class ProductManifestError(ValueError):
    """Fixed refusal for missing pins or invalid manifest data."""

    def __init__(self) -> None:
        super().__init__("V1 product manifest refused")


@dataclass(frozen=True, slots=True)
class DatabaseDestination:
    driver: str
    address: str
    port: int
    name: str
    server_id: str
    volume_id: str


@dataclass(frozen=True, slots=True)
class DatabaseRoles:
    task_list: str
    bootstrap: str
    recovery: str


@dataclass(frozen=True, slots=True)
class IdentityPins:
    issuer: str
    audience: str
    verifier_bundle_path: str
    verifier_bundle_sha256: str


@dataclass(frozen=True, slots=True)
class Listener:
    address: str
    port: int


@dataclass(frozen=True, slots=True)
class V1ProductManifest:
    """Validated data. It carries no connection, session or operation authority."""

    version: int
    owner: str
    venue: str
    operations: tuple[str, ...]
    database: DatabaseDestination
    database_roles: DatabaseRoles
    identity: IdentityPins
    listener: Listener


def _unique_pairs(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ProductManifestError()
        result[key] = value
    return result


def _object(value: object, *fields: str) -> dict[str, object]:
    if not isinstance(value, dict) or set(value) != set(fields):
        raise ProductManifestError()
    return value


def _string(value: object) -> str:
    if (
        not isinstance(value, str) or not 1 <= len(value) <= 512
        or not value.isascii() or not value.isprintable() or value != value.strip()
    ):
        raise ProductManifestError()
    return value


def _matched(value: object, pattern: re.Pattern[str]) -> str:
    result = _string(value)
    if pattern.fullmatch(result) is None:
        raise ProductManifestError()
    return result


def _address(value: object) -> str:
    address = _string(value)
    if address not in _LOOPBACK:
        raise ProductManifestError()
    return address


def _port(value: object) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or not 1 <= value <= 65535:
        raise ProductManifestError()
    return value


def _database(
    data: dict[str, object], expected_destination: DatabaseDestination,
) -> tuple[DatabaseDestination, DatabaseRoles]:
    if data["driver"] != "postgresql+psycopg":
        raise ProductManifestError()
    name = _matched(data["name"], _IDENTIFIER)
    destination = DatabaseDestination(
        driver="postgresql+psycopg", address=_address(data["address"]),
        port=_port(data["port"]), name=name,
        server_id=_string(data["server_id"]), volume_id=_string(data["volume_id"]),
    )
    if name == "bizzi_test" or destination != expected_destination:
        raise ProductManifestError()
    roles = _object(data["roles"], *_OPERATIONS)
    task_list, bootstrap, recovery = (_matched(roles[op], _IDENTIFIER) for op in _OPERATIONS)
    if "bizzi" in (task_list, bootstrap, recovery) or len({task_list, bootstrap, recovery}) != 3:
        raise ProductManifestError()
    return destination, DatabaseRoles(task_list, bootstrap, recovery)


def parse_manifest(
    raw: bytes, *, expected_sha256: str, expected_destination: DatabaseDestination,
) -> V1ProductManifest:
    """Validate fixture bytes against an independently supplied digest and destination."""
    if (
        type(raw) is not bytes or not 1 <= len(raw) <= _MAX_MANIFEST_BYTES
        or type(expected_sha256) is not str or _SHA256.fullmatch(expected_sha256) is None
        or type(expected_destination) is not DatabaseDestination
        or not compare_digest(sha256(raw).hexdigest(), expected_sha256)
    ):
        raise ProductManifestError()
    try:
        decoded = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_pairs)
    except (ValueError, RecursionError):
        raise ProductManifestError() from None
    data = _object(decoded, "version", "owner", "venue", "operations", "database", "identity",
                   "listener")
    if type(data["version"]) is not int or data["version"] != 1:
        raise ProductManifestError()
    if data["operations"] != list(_OPERATIONS):
        raise ProductManifestError()
    destination, roles = _database(
        _object(data["database"], "driver", "address", "port", "name", "server_id", "volume_id",
                "roles"),
        expected_destination,
    )
    identity = _object(
        data["identity"], "issuer", "audience", "verifier_bundle_path", "verifier_bundle_sha256",
    )
    path = _string(identity["verifier_bundle_path"])
    if not path.startswith("/") or any(part in {"", ".", ".."} for part in path[1:].split("/")):
        raise ProductManifestError()
    identity_pins = IdentityPins(
        issuer=_matched(identity["issuer"], _ISSUER), audience=_string(identity["audience"]),
        verifier_bundle_path=path,
        verifier_bundle_sha256=_matched(identity["verifier_bundle_sha256"], _SHA256),
    )
    listener = _object(data["listener"], "address", "port")
    listen = Listener(_address(listener["address"]), _port(listener["port"]))
    if (listen.address, listen.port) == (destination.address, destination.port):
        raise ProductManifestError()
    return V1ProductManifest(
        version=1, owner=_string(data["owner"]), venue=_string(data["venue"]),
        operations=_OPERATIONS, database=destination, database_roles=roles,
        identity=identity_pins, listener=listen,
    )
