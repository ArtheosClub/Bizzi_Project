"""Closed V1 product schema migration operator."""

import json
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from typing import Literal, NoReturn

from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext, MigrationStep
from alembic.script import ScriptDirectory
from sqlalchemy import Connection, Engine, text

from app.core.errors import AppError
from app.v1_product_policy import DatabaseDestination

TARGET_REVISION = "wp23_02"
SCHEMA_SHA256 = "c4b166769b9b038f8612a9521c88673f44cc38508fff6e34e76d97b16b43db74"
CHAIN = (
    "e0aa881262f5",
    "b1c4f7a2e9d3",
    "c3e8b5d1f704",
    "d21a6f4c9e8b",
    "f7c3a92e1d5b",
    "a4d9c2e7b1f6",
    "ea58e0c4ee4d",
    "adw02_01",
    "adw02_02",
    "wp18_01",
    "wp21_01",
    "wp19_02",
    "wp23_01",
    "wp25_01",
    "wp27_01",
    "wp28_01",
    "wp28_02",
    "wp29_01",
    "wp30_01",
    "wp30_02",
    "wp31_01",
    "wp23_02",
)
REVISION_FILES = {
    "a4d9c2e7b1f6_agent_definition.py": (
        "173d33f55902d75740b869f916f31b94942a3cf9bcdeb827de55dca1712aeb35"
    ),
    "adw02_01_identity_auth_binding.py": (
        "c198a1a5cb1596708d633499f1919bf4423906ec24301409e88e06a3cb0fb218"
    ),
    "adw02_02_audit_actor_attribution.py": (
        "890086cc7b86f5c3a1197eec6f4f45be1344bf86b96cbfd4f6904b6654479eca"
    ),
    "b1c4f7a2e9d3_workspace.py": (
        "b388e7fa649188c2ba65200236b6c624d2496dc0ed42772d58c311b98f8d7bec"
    ),
    "c3e8b5d1f704_enterprise_object.py": (
        "3b7725d7f47a55aaa835cf7d89ceac307a04170dc986017418eb0e423a9bd374"
    ),
    "d21a6f4c9e8b_identity_and_membership.py": (
        "c4d348847c0427ed4f6f63e47220ea336ccf1301de87cfcb6e2769dbccf80738"
    ),
    "e0aa881262f5_baseline.py": (
        "81fb19e26532ede23b735aa21e91e5c53675b73e9dce1139064f317a26f63b97"
    ),
    "ea58e0c4ee4d_audit_record.py": (
        "9f67499c6dcf57af8d27e355d91bcf628c19c55bee8fda13ca2dd5bc205f6cd9"
    ),
    "f7c3a92e1d5b_task.py": (
        "e3b06ce6e439b8029bf3758cbfd56352bbcd82dd20d79284b1f8be7d50fc5006"
    ),
    "wp18_01_minimal_event_core.py": (
        "ad9efa780dbaf0fca1de08a1fff5992668af1b92886bb0a2cf5e731b6a266050"
    ),
    "wp19_02_audit_subject_paths.py": (
        "1c6a8396cc4aeff68793efd8640e5262e7cb66f2605f8753ebba349b928bf053"
    ),
    "wp21_01_runtime_session_foundation.py": (
        "b3f580308f9be62cade089cbe5aa2cbbe93efaa543423f867935470ee750aa04"
    ),
    "wp23_01_intake_request_content.py": (
        "b23fb62c2dcd87bde0c90dcccdf12efb18dae20df70903693f6b4fff5e1670f8"
    ),
    "wp23_02_business_request_idempotency.py": (
        "3fb113f3f16cbf205214329d50aba45b9bc68b1bf35bf16f7ada98a8790858bf"
    ),
    "wp25_01_bounded_p1_start.py": (
        "deee75f305fd167b530878027151ce2272819df3a16d717deb31020afdca95aa"
    ),
    "wp27_01_bounded_slice2a.py": (
        "af9b372cafc2a816e199f8a757932d4f4f3df16e1ab62f3abdd60b5afbad075e"
    ),
    "wp28_01_bounded_slice2b.py": (
        "e9c75d5e7b8d3b015481487b93f6d0a41fce894d814817a8ecc6cd3e3fb2999a"
    ),
    "wp28_02_bounded_slice3a.py": (
        "d874acb6454494642b28a8bb5699c567e19fc493ac99ab4024d328a7cbec61c5"
    ),
    "wp29_01_bounded_slice3b.py": (
        "b3af25c6bb93792d252a5769ba3b9687db599e687302e0fbdd29ad8719d36669"
    ),
    "wp30_01_d2_p1_catalog_ledger.py": (
        "224b938c4a078c9813d1f69b34e2e0526f2e6f0a0d99180973d875433f1b7ccd"
    ),
    "wp30_02_d2_2_catalog_writers_audit.py": (
        "b40d0059d259617ba4386c5e224aafdd61e77beb6bd4d1df0b7aa76b08dccc47"
    ),
    "wp31_01_provider_dispatch_fence.py": (
        "a46fd7f6e53f79545ca4ad4996db1c0674e836144cd9132e92449fccb89df78a"
    ),
}
_IDENTITY = text(
    "SELECT pg_catalog.current_database(), session_user, current_user, "
    "pg_catalog.host(pg_catalog.inet_server_addr()), pg_catalog.inet_server_port(), "
    "pg_catalog.pg_is_in_recovery(), "
    "(SELECT system_identifier::text FROM pg_catalog.pg_control_system()), "
    "pg_catalog.current_schema(), "
    "(SELECT rolsuper FROM pg_catalog.pg_roles WHERE rolname = current_user)"
)
_IDENTITY_TYPES = (str, str, str, str, int, bool, str, str, bool)
_SET_PATH = text(
    "SELECT pg_catalog.set_config('search_path', "
    "pg_catalog.format('%I, pg_temp', CAST(:schema AS text)), true)"
)
_PATH_STATE = text(
    "SELECT pg_catalog.current_schema(), pg_catalog.current_schemas(true), "
    "pg_catalog.pg_my_temp_schema()::bigint"
)
_VERSION_RELATION = text(
    "SELECT c.oid::bigint, c.relkind::text, c.relpersistence::text, "
    "EXISTS (SELECT 1 FROM pg_catalog.pg_inherits i "
    "WHERE c.oid IN (i.inhparent, i.inhrelid)) "
    "FROM pg_catalog.pg_class c JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace "
    "WHERE n.nspname = :schema AND c.relname = 'alembic_version'"
)
_VISIBLE_VERSION = text("SELECT pg_catalog.to_regclass('alembic_version')::oid::bigint")
_NAMESPACE = text(
    "SELECT pg_catalog.pg_get_userbyid(nspowner) FROM pg_catalog.pg_namespace "
    "WHERE nspname = :schema"
)
# Relations, routines and types are checked directly. Namespace dependencies
# also cover other user objects, for example collations, operators and text searches.
_EMPTY = text(
    "SELECT NOT ("
    "EXISTS (SELECT 1 FROM pg_catalog.pg_class WHERE relnamespace = n.oid) OR "
    "EXISTS (SELECT 1 FROM pg_catalog.pg_proc WHERE pronamespace = n.oid) OR "
    "EXISTS (SELECT 1 FROM pg_catalog.pg_type WHERE typnamespace = n.oid) OR "
    "EXISTS (SELECT 1 FROM pg_catalog.pg_extension WHERE extnamespace = n.oid) OR "
    "EXISTS (SELECT 1 FROM pg_catalog.pg_depend WHERE refobjid = n.oid "
    "AND refclassid = 'pg_catalog.pg_namespace'::pg_catalog.regclass)) "
    "FROM pg_catalog.pg_namespace n WHERE n.nspname = :schema"
)
_LOCK = text("SELECT pg_catalog.pg_try_advisory_xact_lock(424242, 3)")
_DIGEST = {
    "tables": (
        "SELECT tablename FROM pg_catalog.pg_tables WHERE schemaname=:schema ORDER BY tablename"
    ),
    "revisions": "SELECT version_num FROM {version_table} ORDER BY version_num",
    "columns": (
        "SELECT table_name,column_name,data_type FROM information_schema.columns "
        "WHERE table_schema=:schema ORDER BY table_name,ordinal_position"
    ),
    "indexes": (
        "SELECT tablename,indexname,indexdef FROM pg_catalog.pg_indexes "
        "WHERE schemaname=:schema ORDER BY tablename,indexname"
    ),
    "foreign_keys": (
        "SELECT conname,conrelid::pg_catalog.regclass::text,confrelid::pg_catalog.regclass::text "
        "FROM pg_catalog.pg_constraint WHERE contype='f' "
        "AND connamespace=CAST(pg_catalog.quote_ident(:schema) AS pg_catalog.regnamespace) "
        "ORDER BY conname"
    ),
}

_Status = Literal["refused", "unknown"]


class ProductMigrationError(AppError):
    def __init__(self, status: _Status = "refused") -> None:
        super().__init__("V1 product migration refused")
        self.status = status


@dataclass(frozen=True, slots=True)
class _Expected:
    destination: DatabaseDestination
    role: str
    schema: str
    superuser: bool
    schema_sha256: str


def _refuse(status: _Status = "refused") -> NoReturn:
    try:
        raise ProductMigrationError(status) from None
    except ProductMigrationError as refusal:
        refusal.__context__ = None
        raise


def admit() -> NoReturn:
    _refuse()


def _check_fixture(engine: Engine, expected: _Expected) -> None:
    url = engine.url
    prefix = "v1mig_"
    suffix = expected.schema.removeprefix(prefix)
    if (
        url.drivername != "postgresql+psycopg"
        or url.host != "localhost"
        or url.port not in (5432, 5433)
        or url.database != "bizzi_test"
        or url.username != "bizzi"
        or url.query
        or expected.destination.driver != url.drivername
        or expected.destination.name != url.database
        or expected.role != url.username
        or not expected.schema.startswith(prefix)
        or len(suffix) != 32
        or any(char not in "0123456789abcdef" for char in suffix)
    ):
        _refuse()


def _snapshot(source: Path, target: Path) -> ScriptDirectory:
    if (
        source.is_symlink()
        or target.is_symlink()
        or not target.is_dir()
        or target.stat().st_mode & 0o777 != 0o700
        or any(target.iterdir())
    ):
        _refuse()
    entries = {}
    for path in source.iterdir():
        if path.name == "__pycache__" and path.is_dir() and not path.is_symlink():
            continue
        entries[path.name] = path
    if entries.keys() != REVISION_FILES.keys():
        _refuse()
    verified = {}
    for name, digest in REVISION_FILES.items():
        path = entries[name]
        if path.is_symlink() or not path.is_file():
            _refuse()
        raw = path.read_bytes()
        if sha256(raw).hexdigest() != digest:
            _refuse()
        verified[name] = raw

    versions = target / "versions"
    versions.mkdir(mode=0o700)
    for name, raw in verified.items():
        (versions / name).write_bytes(raw)
    script = ScriptDirectory(str(target))
    if script.get_heads() != [TARGET_REVISION] or script.get_bases() != [CHAIN[0]]:
        _refuse()
    revisions = tuple(reversed(list(script.walk_revisions())))
    if tuple(revision.revision for revision in revisions) != CHAIN:
        _refuse()
    for previous, revision in zip((None, *CHAIN[:-1]), revisions, strict=True):
        if revision.down_revision != previous or revision.dependencies or revision.branch_labels:
            _refuse()
    return script


def _verify_identity(connection: Connection, expected: _Expected) -> None:
    dest = expected.destination
    row = tuple(connection.execute(_IDENTITY).one())
    if tuple(type(value) for value in row) != _IDENTITY_TYPES or row != (
        dest.name,
        expected.role,
        expected.role,
        dest.address,
        dest.port,
        False,
        dest.server_id,
        expected.schema,
        expected.superuser,
    ):
        _refuse()


def _projection(connection: Connection, schema: str) -> dict[str, object]:
    quoted_schema = connection.dialect.identifier_preparer.quote_identifier(schema)
    payload: dict[str, object] = {}
    for key, query in _DIGEST.items():
        sql = query.format(version_table=f'{quoted_schema}."alembic_version"')
        rows = connection.execute(text(sql), {"schema": schema})
        payload[key] = (
            [row[0] for row in rows]
            if key in {"tables", "revisions"}
            else [list(row) for row in rows]
        )
    return payload


def _digest(connection: Connection, schema: str) -> str:
    payload = _projection(connection, schema)
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    return sha256(raw).hexdigest()


def _apply(connection: Connection, expected: _Expected, script: ScriptDirectory) -> None:
    connection.execute(text("SET TRANSACTION ISOLATION LEVEL READ COMMITTED"))
    connection.execute(text("SET LOCAL lock_timeout = '2s'"))
    _verify_identity(connection, expected)
    initial_version = connection.execute(_VISIBLE_VERSION).scalar_one()
    connection.execute(_SET_PATH, {"schema": expected.schema})
    current, schemas, temp = connection.execute(_PATH_STATE).one()
    if current != expected.schema or schemas != ["pg_catalog", expected.schema] or temp != 0:
        _refuse()
    params = {"schema": expected.schema}
    if connection.execute(_NAMESPACE, params).scalar_one() != expected.role:
        _refuse()
    if connection.execute(_LOCK).scalar_one() is not True:
        _refuse()
    version = connection.execute(_VERSION_RELATION, params).one_or_none()
    if initial_version is not None and (version is None or initial_version != version[0]):
        _refuse()
    options = {"version_table_schema": expected.schema, "transaction_per_migration": False}
    if version is None:
        if connection.execute(_EMPTY, params).scalar_one() is not True:
            _refuse()
        steps = [
            MigrationStep.upgrade_from_script(script.revision_map, rev)
            for rev in reversed(list(script.walk_revisions()))
        ]
        context = MigrationContext.configure(
            connection, opts={**options, "fn": lambda _h, _c: steps}
        )
        with Operations.context(context):
            context.run_migrations()
    elif tuple(version[1:]) != ("r", "p", False):
        _refuse()
    context = MigrationContext.configure(connection, opts=options)
    if context.get_current_heads() != (TARGET_REVISION,) or _digest(
        connection, expected.schema
    ) != (expected.schema_sha256):
        _refuse()


def _migrate_fixture(engine: Engine, expected: _Expected, source: Path, snapshot: Path) -> str:
    status: _Status | None = "refused"
    connection = None
    try:
        _check_fixture(engine, expected)
        script = _snapshot(source, snapshot)
        connection = engine.connect()
        transaction = connection.begin()
        try:
            _apply(connection, expected, script)
            if not transaction.is_active or connection.get_transaction() is not transaction:
                status = "unknown"
                _refuse("unknown")
        except BaseException:
            try:
                transaction.rollback()
            except Exception:
                status = "unknown"
            raise
        # Once COMMIT is submitted, a lost response cannot establish rollback.
        status = "unknown"
        transaction.commit()
        status = None
    except Exception:
        # Translate expected DB, loader, filesystem and check failures at the boundary.
        pass
    finally:
        if connection is not None:
            try:
                connection.close()
            except Exception:
                status = "unknown"
    if status is not None:
        _refuse(status)
    return "committed"
