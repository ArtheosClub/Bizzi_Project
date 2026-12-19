"""Owner-only migration admission and the single checked SCRAM checkout."""

import ast
import hashlib
import json
import logging
import math
import os
import re
import time
import types
import typing

import psycopg
import sqlalchemy

from app.v1_migration_custody import read_migrator_secret
from app.v1_migration_window import _WindowOutcome, _WorkerOutcome, run_window_once
from app.v1_product_policy import DatabaseDestination

_ROLE = "bizzi_v1_migrate"
_TARGET = "wp23_02"
_R15 = "c4b166769b9b038f8612a9521c88673f44cc38508fff6e34e76d97b16b43db74"
_REVISION_PINS = "e173769e3c33608fbf1d33713e46a2f713296cd3aae942605685d5bb2cbce21f"
_SOURCE = "4fd90a5f771d937734eb8651624f67d1804e5988"
_TREE = "e91a6907714cb426d530ab77cd50e1849d04e8a5"
_MAX_JSON = 65_536
_SHA = re.compile(r"[0-9a-f]{64}")
_NAME = re.compile(r"[a-z0-9_]+[.]py")
_REVISION = re.compile(r"[a-z0-9_]+")
_REFUSAL = "P5_ADMISSION_BLOCKED"
_PROFILES = {
    "DB_A": ("bizzi_v1", 5436, _ROLE),
    "NATIVE_REHEARSAL": ("bizzi_test", 5437, "bizzi_test_migrate"),
}
_COUNTS = {
    "migration_routines": 0,
    "migration_ordinary_types": 0,
    "migration_arrays": 0,
    "migration_table_rowtypes": 28,
    "migration_rowtype_arrays": 28,
    "migration_multiranges": 0,
}
_AUTHORITY = object()
_DESTINATION_FIELDS = ("driver", "address", "port", "name", "server_id", "volume_id")
_FIXED_FIELDS = {
    "schema_version": 1, "operation": "migrate", "role": _ROLE, "schema": "public",
    "source_commit": _SOURCE, "source_tree": _TREE, "target_revision": _TARGET,
    "r15_sha256": _R15, "revision_pins_sha256": _REVISION_PINS,
}


def _require(condition: object) -> None:
    if not condition:
        raise ValueError(_REFUSAL)


def _unique_pairs(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        _require(key not in result)
        result[key] = value
    return result


def _forbid_constant(_value: str) -> typing.NoReturn:
    raise ValueError(_REFUSAL)


def _exact(value: object, expected: object) -> bool:
    return type(value) is type(expected) and value == expected


def _bytes_pin(raw: bytes, expected: str) -> None:
    _require(type(raw) is bytes and type(expected) is str and _SHA.fullmatch(expected))
    _require(hashlib.sha256(raw).hexdigest() == expected)


def _json_pin(raw: bytes, expected: str) -> typing.Any:
    _require(type(raw) is bytes and 0 < len(raw) <= _MAX_JSON)
    _bytes_pin(raw, expected)
    return json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_pairs,
                      parse_constant=_forbid_constant)


def _destination(
    datum: typing.Any, expected: DatabaseDestination, pin: str, profile: str,
) -> None:
    _require(type(expected) is DatabaseDestination and type(datum) is dict)
    canonical = {key: getattr(expected, key) for key in _DESTINATION_FIELDS}
    for key, value in canonical.items():
        wanted = int if key == "port" else str
        _require(type(value) is wanted)
        if wanted is str:
            _require(0 < len(value) <= 512 and value.isascii() and value.isprintable())
    _require(expected.driver == "postgresql+psycopg" and expected.address == "127.0.0.1")
    _require((expected.name, expected.port) == _PROFILES[profile][:2])
    _require(re.fullmatch(r"[0-9]{1,20}", expected.server_id) is not None)
    _require(set(datum) == set(canonical))
    _require(all(_exact(datum[key], value) for key, value in canonical.items()))
    _bytes_pin(json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode(), pin)


def _migration_metadata(source: bytes) -> dict[str, object]:
    names = {"revision", "down_revision", "branch_labels", "depends_on"}
    values: dict[str, object] = {}
    for statement in ast.parse(source).body:
        if isinstance(statement, ast.AnnAssign):
            targets: typing.Sequence[ast.expr] = (statement.target,)
        elif isinstance(statement, ast.Assign):
            targets = statement.targets
        else:
            continue
        for target in targets:
            if isinstance(target, ast.Name) and target.id in names:
                _require(target.id not in values)
                if statement.value is None:
                    raise ValueError(_REFUSAL)
                values[target.id] = ast.literal_eval(statement.value)
    _require(set(values) == names)
    return values


def _revision_graph(
    raw: bytes, expected_pins: str, manifest: typing.Any, sources: dict[str, bytes],
) -> dict[str, typing.Any]:
    pins = _json_pin(raw, expected_pins)
    _require(type(pins) is dict and pins["head"] == _SOURCE and pins["tree"] == _TREE)
    _require(pins["r15"] == _R15)
    revisions, files = pins["revisions"], pins["files"]
    _require(type(revisions) is list and type(files) is dict and len(revisions) == len(files) == 22)
    _require(type(manifest) is list and len(manifest) == 22 and type(sources) is dict)
    _require(set(sources) == set(files))
    observed_ids, observed_files = set(), set()
    previous = None
    for entry, revision in zip(manifest, revisions, strict=True):
        _require(type(revision) is str and _REVISION.fullmatch(revision))
        _require(revision not in observed_ids)
        _require(type(entry) is dict and set(entry) == {"revision", "filename", "sha256"})
        name = entry["filename"]
        _require(_exact(entry["revision"], revision))
        _require(type(name) is str and _NAME.fullmatch(name) and name not in observed_files)
        _require(name in files and _exact(entry["sha256"], files[name]))
        _bytes_pin(sources[name], files[name])
        _require(_migration_metadata(sources[name]) == {
            "revision": revision, "down_revision": previous,
            "branch_labels": None, "depends_on": None,
        })
        previous = revision
        observed_ids.add(revision)
        observed_files.add(name)
    _require(revisions[-1] == _TARGET)
    return typing.cast("dict[str, typing.Any]", pins)


class _VerifiedMigrationGrant:
    """Process-local capability created only after the external P5 verification."""

    __slots__ = ("_authority", "uid", "attempt", "destination", "destination_pin",
                 "manifest_pin", "worker_pin", "custody_binding", "profile")

    _authority: object
    uid: int
    attempt: typing.Any
    destination: DatabaseDestination
    destination_pin: str
    manifest_pin: str
    worker_pin: str
    custody_binding: typing.Any
    profile: str

    def __init__(
        self, *, authority: object, uid: int, attempt: typing.Any,
        destination: DatabaseDestination, destination_pin: str, manifest_pin: str,
        worker_pin: str, custody_binding: typing.Any, profile: str,
    ) -> None:
        _require(authority is _AUTHORITY and type(profile) is str and profile in _PROFILES)
        database, port, role = _PROFILES[profile]
        _require(type(destination) is DatabaseDestination and
                 (destination.name, destination.port, attempt.role) == (database, port, role)
                 and destination.address == "127.0.0.1"
                 and destination.driver == "postgresql+psycopg")
        _require(re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", attempt.attempt_id) is not None)
        _require(type(uid) is int and uid > 0)
        for key, value in (
            ("_authority", authority), ("uid", uid), ("attempt", attempt),
            ("destination", destination), ("destination_pin", destination_pin),
            ("manifest_pin", manifest_pin), ("worker_pin", worker_pin),
            ("custody_binding", custody_binding), ("profile", profile),
        ):
            object.__setattr__(self, key, value)

    def __setattr__(self, _name: str, _value: object) -> None:
        raise AttributeError(_REFUSAL)

    def __delattr__(self, _name: str) -> None:
        raise AttributeError(_REFUSAL)


def _active(grant: object, deadline: float) -> bool:
    if type(grant) is not _VerifiedMigrationGrant or grant._authority is not _AUTHORITY:
        return False
    now = time.time()
    return (
        type(grant.uid) is int and grant.uid > 0 and grant.uid == os.geteuid()
        and grant.custody_binding.uid == grant.uid
        and grant.attempt.role == _PROFILES[grant.profile][2]
        and grant.attempt.slot_start <= now
        and time.monotonic() < deadline
        and now < min(grant.attempt.slot_end, grant.attempt.expiry, grant.attempt.t0 + 225)
        and grant.attempt.still_authorized() is True
    )


def _prepare(
    grant: _VerifiedMigrationGrant, manifest_raw: bytes, revision_pins_raw: bytes,
    sources: dict[str, bytes], worker_raw: bytes,
) -> tuple[bytes, dict[str, typing.Any]]:
    manifest = _json_pin(manifest_raw, grant.manifest_pin)
    _require(type(manifest) is dict)
    _require(set(manifest) == {*_FIXED_FIELDS, "destination", "revisions"})
    fields = {**_FIXED_FIELDS, "role": _PROFILES[grant.profile][2]}
    _require(all(_exact(manifest[key], value) for key, value in fields.items()))
    _destination(manifest["destination"], grant.destination, grant.destination_pin, grant.profile)
    pins = _revision_graph(revision_pins_raw, _REVISION_PINS, manifest["revisions"], sources)
    _bytes_pin(worker_raw, grant.worker_pin)
    return worker_raw, pins


def _load_worker(worker_raw: bytes) -> types.FunctionType:
    namespace: dict[str, object] = {"__name__": "_p5_pinned_worker"}
    exec(compile(worker_raw, "<p5-pinned-worker>", "exec", dont_inherit=True), namespace)
    worker = namespace.get("migrate")
    if type(worker) is not types.FunctionType:
        raise ValueError(_REFUSAL)
    _require(worker.__globals__ is namespace and worker.__name__ == "migrate")
    return worker


def admit() -> typing.NoReturn:
    """Repository builds have no public granting entrypoint."""
    raise RuntimeError("P5_ADMISSION_BLOCKED")


def _run_admitted(
    grant: object, candidate: tuple[bytes, bytes, dict[str, bytes], bytes],
    controller: typing.Any,
) -> _WindowOutcome:
    refused = _WindowOutcome("REFUSED", "")
    try:
        if type(grant) is not _VerifiedMigrationGrant or not _active(grant, math.inf):
            return refused
        prepared = _prepare(grant, *candidate)
        bound_controller = controller.with_verified_worker(prepared)
    except Exception:
        return refused
    return run_window_once(grant.attempt, bound_controller)


def _work_once(
    grant: _VerifiedMigrationGrant, worker_raw: bytes, pins: dict[str, typing.Any],
    snapshot: object, acl_sql: str, exact_sql: str, deadline: float,
    verify_acl: typing.Callable[[int, str], bool],
) -> _WorkerOutcome:
    """Call inside the isolated worker after verified OPEN, once per dispatch."""
    attempt_id = grant.attempt.attempt_id
    unknown = _WorkerOutcome("UNKNOWN", attempt_id)
    refused = _WorkerOutcome("REFUSED", attempt_id)
    try:
        if not _active(grant, deadline) or any(key.startswith("PG") for key in os.environ):
            return refused
        _bytes_pin(worker_raw, grant.worker_pin)
        worker = _load_worker(worker_raw)
    except Exception:
        return refused
    opened = False
    commit_requested = False
    secret: bytearray | None = None
    engine: sqlalchemy.Engine | None = None
    dest = grant.destination

    def connect() -> psycopg.Connection[tuple[typing.Any, ...]]:
        nonlocal opened, secret
        _require(not opened and _active(grant, deadline))
        timeout = min(5, int(deadline - time.monotonic()))
        _require(timeout >= 2)
        opened = True
        secret = read_migrator_secret(grant.custody_binding, verify_acl)
        try:
            return psycopg.connect(
                host=dest.address, hostaddr=dest.address, port=dest.port, dbname=dest.name,
                user=_PROFILES[grant.profile][2], password=secret.decode("ascii"),
                require_auth="scram-sha-256",
                passfile="/dev/null", connect_timeout=timeout, sslmode="disable",
                gssencmode="disable",
                target_session_attrs="read-write",
            )
        finally:
            secret[:] = b"\0" * len(secret)
            secret = None

    # This isolated child returns fixed outcomes only. Driver DEBUG logging
    # can otherwise include a server's raw diagnostic before connect returns.
    previous_log_threshold = logging.root.manager.disable
    logging.disable(logging.CRITICAL)
    try:
        engine = sqlalchemy.create_engine(
            "postgresql+psycopg://", creator=connect, poolclass=sqlalchemy.pool.NullPool,
            hide_parameters=True, echo=False,
        )
        with engine.connect() as connection:
            _require(_active(grant, deadline))
            slot_end = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(grant.attempt.t0 + 225))

            def check_commit(_connection: sqlalchemy.Connection) -> None:
                nonlocal commit_requested
                _require(not commit_requested and _active(grant, deadline))
                commit_requested = True

            sqlalchemy.event.listen(connection, "commit", check_commit)
            # The pinned worker owns Q0M and the single transaction.
            result = worker(
                connection, pins, snapshot, acl_sql, exact_sql, dest.server_id, slot_end,
                database=dest.name, role=_PROFILES[grant.profile][2], port=dest.port,
            )
        if type(result) is dict:
            if result == {"outcome": "ROLLED_BACK"} and not commit_requested:
                return _WorkerOutcome("ROLLED_BACK", attempt_id)
            expected = {"outcome", "revision_count", "r15_match", "acl_verified", *_COUNTS}
            if (
                commit_requested and set(result) == expected
                and result["outcome"] == "COMMITTED_VERIFIED"
                and _exact(result["revision_count"], 22)
                and result["r15_match"] == result["acl_verified"] == "YES"
                and all(_exact(result[key], value) for key, value in _COUNTS.items())
                and _active(grant, deadline)
            ):
                counts = tuple((key, result[key]) for key in _COUNTS)
                return _WorkerOutcome("COMMITTED_VERIFIED", attempt_id, 22, True, True, counts)
    except Exception:
        return unknown
    finally:
        try:
            if engine is not None:
                engine.dispose()
        except Exception:
            return unknown
        finally:
            logging.disable(previous_log_threshold)
    return unknown
