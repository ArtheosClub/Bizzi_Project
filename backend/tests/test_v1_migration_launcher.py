import copy
import hashlib
import json
import logging
import os
import time
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import pytest

from app import v1_migration_launcher as launcher


def pin(data):
    return hashlib.sha256(data).hexdigest()


def raw(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


@pytest.fixture
def candidate(tmp_path, monkeypatch):
    destination = dict(driver="postgresql+psycopg", address="127.0.0.1", port=5436,
                       name="bizzi_v1", server_id="123", volume_id="synthetic-volume")
    revisions = [f"synthetic_{index}" for index in range(21)] + ["wp23_02"]
    previous = None
    entries, files = [], {}
    for index, revision in enumerate(revisions):
        name = f"synthetic_{index}.py"
        files[name] = (
            f"revision = {revision!r}\ndown_revision = {previous!r}\n"
            "branch_labels = None\ndepends_on = None\n"
        ).encode()
        entries.append(dict(revision=revision, filename=name, sha256=pin(files[name])))
        previous = revision
    pins = raw(dict(head=launcher._SOURCE, tree=launcher._TREE, r15=launcher._R15,
                    revisions=revisions, files={name: pin(data) for name, data in files.items()}))
    monkeypatch.setattr(launcher, "_REVISION_PINS", pin(pins))
    monkeypatch.setitem(launcher._FIXED_FIELDS, "revision_pins_sha256", pin(pins))
    stub = tmp_path / "synthetic_pinned_worker.py"
    stub.write_text(
        "def migrate(connection, pins, snapshot, acl_sql, exact_sql, cluster, end, **venue):\n"
        "    assert connection.exec_driver_sql('SELECT synthetic_q0m').scalar_one() == cluster\n"
        "    snapshot.append(connection)\n"
        "    connection.commit()\n"
        "    return {'outcome': 'COMMITTED_VERIFIED', 'revision_count': 22,\n"
        "            'r15_match': 'YES', 'acl_verified': 'YES', **"+repr(launcher._COUNTS)+"}\n"
    )
    manifest = {**launcher._FIXED_FIELDS, "revision_pins_sha256": pin(pins),
                "destination": destination, "revisions": entries}
    now = time.time()
    fields = dict(
        authority=launcher._AUTHORITY, uid=os.geteuid(),
        attempt=SimpleNamespace(slot_start=now - 1, slot_end=now + 300, expiry=now + 240,
                                role="bizzi_v1_migrate", attempt_id="unit-1", t0=now,
                                still_authorized=lambda: True),
        profile="DB_A",
        destination=launcher.DatabaseDestination(**destination),
        destination_pin=pin(raw(destination)),
        manifest_pin=pin(raw(manifest)), worker_pin=pin(stub.read_bytes()),
        custody_binding=SimpleNamespace(uid=os.geteuid()),
    )
    return SimpleNamespace(fields=fields, manifest=manifest, pins=pins, sources=files, stub=stub)


def prepare(candidate):
    grant = launcher._VerifiedMigrationGrant(**candidate.fields)
    return launcher._prepare(grant, raw(candidate.manifest), candidate.pins,
                             candidate.sources, candidate.stub.read_bytes())


def test_default_and_foreign_grant_refuse_before_io():
    controller = Mock()
    with pytest.raises(RuntimeError, match="^P5_ADMISSION_BLOCKED$"):
        launcher.admit()
    assert launcher._run_admitted(object(), None, controller).status == "REFUSED"
    assert not controller.mock_calls


@pytest.mark.parametrize(
    "change", ["operation", "role", "target", "number", "destination", "name", "extra", "mapping"],
)
def test_manifest_field_refusals_even_when_raw_hash_matches(candidate, change):
    data = candidate.manifest
    if change == "operation":
        data["operation"] = "bootstrap"
    if change == "role":
        data["role"] = "bizzi_v1_task_list"
    if change == "target":
        data["target_revision"] = "wp31_01"
    if change == "number":
        data["schema_version"] = True
    if change == "destination":
        data["destination"]["volume_id"] = "untrusted"
    if change == "name":
        data["revisions"][0]["filename"] = "../synthetic_0.py"
    if change == "extra":
        data["password"] = "synthetic"
    if change == "mapping":
        first, second = copy.deepcopy(data["revisions"][:2])
        for key in ("filename", "sha256"):
            data["revisions"][0][key], data["revisions"][1][key] = second[key], first[key]
    candidate.fields["manifest_pin"] = pin(raw(data))
    with pytest.raises(ValueError, match="^P5_ADMISSION_BLOCKED$"):
        prepare(candidate)


@pytest.mark.parametrize("data", [b'{"x":{"y":1,"y":2}}', b'{"a":NaN}', b"\xff", b" " * 65537])
def test_bad_json_rejected(data):
    with pytest.raises(ValueError):
        launcher._json_pin(data, pin(data))


@pytest.mark.parametrize("field", ["manifest_pin", "destination_pin", "worker_pin"])
def test_independent_pin_drift(candidate, field):
    candidate.fields[field] = "0" * 64
    with pytest.raises(ValueError, match="^P5_ADMISSION_BLOCKED$"):
        prepare(candidate)


def test_pinned_worker_entrypoint_is_exact(candidate):
    candidate.stub.write_bytes(b"def other(): pass\n")
    candidate.fields["worker_pin"] = pin(candidate.stub.read_bytes())
    worker, _pins = prepare(candidate)
    with pytest.raises(ValueError, match="^P5_ADMISSION_BLOCKED$"):
        launcher._load_worker(worker)


@pytest.mark.parametrize("fault", ["none", "commit-error", "bad-count", "extra-key", "no-commit"])
def test_worker_uses_one_scram_connection_for_q0m(candidate, monkeypatch, fault):
    if fault in {"bad-count", "extra-key", "no-commit"}:
        text = candidate.stub.read_text()
        if fault == "bad-count":
            text = text.replace("'migration_routines': 0", "'migration_routines': False")
        if fault == "extra-key":
            text = text.replace(
                "'migration_routines': 0", "'unexpected': 0, 'migration_routines': 0"
            )
        if fault == "no-commit":
            text = text.replace("    connection.commit()\n", "")
        candidate.stub.write_text(text)
        candidate.fields["worker_pin"] = pin(candidate.stub.read_bytes())
    worker, pins = prepare(candidate)
    grant = launcher._VerifiedMigrationGrant(**candidate.fields)
    for name in tuple(os.environ):
        if name.startswith("PG"):
            monkeypatch.delenv(name)
    driver = Mock()
    read = Mock(return_value=bytearray(b"a"*64))
    connection = MagicMock()
    connection.exec_driver_sql.return_value.scalar_one.return_value = "123"
    engine = Mock()
    lease = MagicMock()
    lease.__enter__.return_value = connection
    def create_engine(_url, *, creator, **_kwargs):
        def connect():
            creator()
            return lease
        engine.connect.side_effect = connect
        return engine
    monkeypatch.setattr(launcher, "read_migrator_secret", read)
    monkeypatch.setattr(launcher.psycopg, "connect", driver)
    monkeypatch.setattr(launcher.sqlalchemy, "create_engine", create_engine)
    def listen(target, event, callback):
        assert event == "commit"
        def commit():
            callback(target)
            if fault == "commit-error":
                raise TimeoutError()
        target.commit.side_effect = commit
    monkeypatch.setattr(launcher.sqlalchemy.event, "listen", listen)
    snapshot = []
    result = launcher._work_once(
        grant, worker, pins, snapshot, None, None, time.monotonic() + 30, None
    )
    assert result.attempt_id == "unit-1"
    if fault == "none":
        assert result.status == "COMMITTED_VERIFIED"
        assert dict(result.counts) == launcher._COUNTS
    else:
        assert result.status == "UNKNOWN"
        assert result.counts == ()
    assert snapshot == [connection]
    connection.exec_driver_sql.assert_called_once_with("SELECT synthetic_q0m")
    driver.assert_called_once()
    assert driver.call_args.kwargs["require_auth"] == "scram-sha-256"
    assert driver.call_args.kwargs["hostaddr"] == "127.0.0.1"
    assert not any(read.return_value)
    lease.__exit__.assert_called_once()
    engine.dispose.assert_called_once()


@pytest.mark.parametrize("drift", ["uid", "slot", "libpq-environment", "worker"])
def test_worker_refuses_drift_before_custody(candidate, monkeypatch, drift):
    worker, pins = prepare(candidate)
    if drift == "uid":
        candidate.fields["uid"] += 1
    if drift == "slot":
        candidate.fields["attempt"].slot_end = time.time() - 1
    if drift == "libpq-environment":
        monkeypatch.setenv("PGSERVICE", "synthetic")
    if drift == "worker":
        worker += b"\n"
    grant = launcher._VerifiedMigrationGrant(**candidate.fields)
    read = Mock()
    monkeypatch.setattr(launcher, "read_migrator_secret", read)
    outcome = launcher._work_once(grant, worker, pins, [], None, None, time.monotonic() + 30, None)
    assert outcome.status == "REFUSED"
    read.assert_not_called()


def test_driver_error_is_reduced_to_fixed_outcome(candidate, monkeypatch, caplog):
    worker, pins = prepare(candidate)
    grant = launcher._VerifiedMigrationGrant(**candidate.fields)
    for name in tuple(os.environ):
        if name.startswith("PG"):
            monkeypatch.delenv(name)
    secret = bytearray(b"f" * 64)
    marker = secret.decode("ascii")

    def driver_error(**kwargs):
        logging.getLogger("psycopg").debug("synthetic: %s", kwargs["password"])
        raise ValueError(kwargs["password"])

    def create_engine(_url, *, creator, **_kwargs):
        return SimpleNamespace(connect=creator, dispose=lambda: None)

    caplog.set_level(logging.DEBUG)
    monkeypatch.setattr(launcher, "read_migrator_secret", lambda *_: secret)
    monkeypatch.setattr(launcher.psycopg, "connect", driver_error)
    monkeypatch.setattr(launcher.sqlalchemy, "create_engine", create_engine)
    outcome = launcher._work_once(grant, worker, pins, [], None, None, time.monotonic() + 30, None)
    assert outcome.status == "UNKNOWN"
    assert marker not in caplog.text
    assert not any(secret)



def test_profile_cannot_change_target_or_role(candidate):
    candidate.fields["profile"] = "NATIVE_REHEARSAL"
    with pytest.raises(ValueError, match="P5_ADMISSION_BLOCKED"):
        launcher._VerifiedMigrationGrant(**candidate.fields)


def test_closed_native_profile_accepts_only_fixture_target(candidate):
    data = candidate.manifest
    data["role"] = "bizzi_test_migrate"
    data["destination"].update(port=5437, name="bizzi_test")
    candidate.fields.update(
        profile="NATIVE_REHEARSAL",
        destination=launcher.DatabaseDestination(**data["destination"]),
        destination_pin=pin(raw(data["destination"])),
        manifest_pin=pin(raw(data)),
    )
    candidate.fields["attempt"].role = "bizzi_test_migrate"
    prepare(candidate)
    candidate.fields["attempt"].role = "bizzi_v1_migrate"
    with pytest.raises(ValueError, match="P5_ADMISSION_BLOCKED"):
        prepare(candidate)
