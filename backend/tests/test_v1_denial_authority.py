import ast
import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import Mock

import pytest

from app import v1_denial_authority as a
from app import v1_denial_evidence as e


def grant():
    start = "2030-01-01T10:00:00Z"
    end = "2030-01-01T10:15:00Z"
    release = dict.fromkeys(a.DIGESTS, "a" * 64)
    release.update(dict.fromkeys(a.NAMES, "demo"))
    release.update(
        b4=dict(
            version="B4-v1",
            t1=dict(
                method="T1",
                automatic=True,
                command=a.rec.SNTP_ID,
                observed_utc=start,
                stdout_sha256="b" * 64,
                offset_us=-1000000,
            ),
            p1=dict(method="P1", path_classes_sha256="c" * 64),
            n1=dict(method="N1", db_a_stopped=True, restart_excluded=True),
        ),
        proof_mode="enforcement-s",
        canary_spec_sha256=a.SPEC,
        profile_sha256=a.rec.PROFILE_PIN,
        commit="1" * 40,
        tree="2" * 40,
        revocation_generation=2,
        evidence_schema_sha256=e.digest(e.SCHEMA.encode()),
    )
    rights = {v: dict(verb=v, generation="demo", **{"from": start, "until": end}) for v in a.VERBS}
    return release, dict(
        a.FIXED,
        **release,
        rights=rights,
        valid_from_utc=start,
        valid_until_utc=end,
        latest_start_utc="2030-01-01T10:12:00Z",
        policy_sha256=e.digest(e.encode(release)),
    )


def pinned(release, raw):
    return e.encode(dict(release=release, grant_sha256=e.digest(raw)))


def test_d1():
    release, g = grant()
    raw = e.encode(g)
    policy = pinned(release, raw)
    assert a.authenticate(policy, raw) == g
    assert a.TRUST == Path("/Users/andrew/BizziV1/trust/p6/attempt_01")
    assert a.TRUST not in a.CONTROL.parents
    for bad in [raw + b"\n", raw.replace(b"demo", b"fake"), b"{}"]:
        with pytest.raises(ValueError):
            a.authenticate(policy, bad)
    with pytest.raises(ValueError):
        e.decode(b'{"x":1,"x":1}')


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("address", "0.0.0.0"),
        ("port", 8766),
        ("mode", "live"),
        ("uid", 0),
        ("max_attempts", True),
        ("rights", {}),
        ("extra", 1),
        ("boot_id", "old"),
        ("host_id", "other"),
        ("volume_id", "other"),
        ("policy_sha256", "0" * 64),
        ("valid_until_utc", "2029-01-01T10:15:00Z"),
        ("routes", []),
        ("generation", "stale"),
        ("revocation_generation", 1),
        ("tree", "b" * 40),
        ("inventory_sha256", "1" * 64),
    ],
)
def test_wrong_grant_even_if_pinned(key, value):
    release, g = grant()
    g[key] = value
    raw = e.encode(g)
    with pytest.raises(ValueError):
        a.authenticate(pinned(release, raw), raw)


@pytest.fixture
def private(tmp_path, monkeypatch):
    monkeypatch.setattr(e, "acl", lambda fd: None)
    original = os.fstat

    # Synthetic test directories run under arbitrary CI UIDs.
    def synthetic(st):
        attrs = {
            k: getattr(st, k)
            for k in (
                "st_dev",
                "st_ino",
                "st_mode",
                "st_nlink",
                "st_size",
                "st_ctime_ns",
                "st_mtime_ns",
            )
        }
        return Mock(st_uid=501, **attrs)

    stat = os.stat
    with monkeypatch.context() as m:
        m.setattr(e, "os", Mock(wraps=os))
        for key in (
            "O_DIRECTORY",
            "O_RDONLY",
            "O_WRONLY",
            "O_NONBLOCK",
            "O_CREAT",
            "O_EXCL",
            "O_NOFOLLOW",
        ):
            setattr(e.os, key, getattr(os, key))
        e.os.fstat.side_effect = lambda fd: synthetic(original(fd))
        e.os.stat.side_effect = lambda *args, **kw: synthetic(stat(*args, **kw))
        fd = os.open(tmp_path, os.O_RDONLY)
        try:
            yield fd
        finally:
            os.close(fd)


def test_racing_spends(private):
    def attempt(_):
        try:
            e.create(private, "spent.json", b"{}\n")
            return True
        except FileExistsError:
            return False

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sum(pool.map(attempt, range(2))) == 1


def test_acl_and_links(private, tmp_path, monkeypatch):
    e.create(private, "grant.json", b"{}\n")
    path = tmp_path / "grant.json"
    (tmp_path / "alias").symlink_to(path)
    with pytest.raises(OSError):
        e.read(private, "alias")
    path.chmod(0o644)
    with pytest.raises(ValueError):
        e.read(private, "grant.json")
    path.chmod(0o600)
    monkeypatch.setattr(e, "acl", Mock(side_effect=ValueError))
    with pytest.raises(ValueError):
        e.read(private, "grant.json")
    os.link(path, tmp_path / "other")
    with pytest.raises(ValueError):
        e.read(private, "grant.json")


def test_writer_chain_and_corruption(private, tmp_path):
    writer = e.Journal(private, dict(generation="test"), e.monotonic())
    writer.append("preflight", "preflight", "before", "START")
    writer.append("preflight", "preflight", "summary", "PASS")
    assert len(writer.chain()) == 2
    (tmp_path / "0000.json").write_bytes(b"{}\n")
    with pytest.raises((KeyError, ValueError)):
        writer.chain()


def test_writer_sync_failure(private):
    e.os.fsync.side_effect = OSError
    with pytest.raises(OSError):
        e.create(private, "spent.json", b"{}\n")
    with pytest.raises(FileExistsError):
        e.create(private, "spent.json", b"{}\n")


def test_payload():
    root = Path(__file__).parents[1]
    manifest = json.loads((root / "packaging/p6_manifest.json").read_text())
    assert manifest["verbs"] == list(a.VERBS)
    assert manifest["flags"] == ["-I", "-S", "-B"]
    assert {row["source"] for row in manifest["files"]} == {
        "bin/v1ctl",
        "app/__init__.py",
        "app/v1ctl.py",
        "app/v1_denial_process.py",
        "app/v1_denial.py",
        "app/v1_denial_native.py",
        "app/v1_denial_authority.py",
        "app/v1_denial_evidence.py",
        "app/v1_denial_recorder.py",
        "app/v1_denial_canary.py",
        "packaging/p6_child.sb",
    }
    for row in manifest["files"]:
        path = root / row["source"]
        assert not path.is_symlink() and e.digest(path.read_bytes()) == row["sha256"]
        assert (
            row["destination"] == ("lib/product/" if path.suffix == ".py" else "") + row["source"]
        )
    shim = (root / "bin/v1ctl").read_text()
    assert a.PYTHON + " -I -S -B" in shim and '"$@"' not in shim and "eval " not in shim


def test_denial_edges():
    allowed = {
        "v1ctl": {"v1_denial_process", "v1_denial_authority"},
        "v1_denial_process": {"v1_denial"},
        "v1_denial": set(),
        "v1_denial_recorder": set(),
        "v1_denial_canary": set(),
        "v1_denial_native": {
            "v1_denial_canary",
            "v1_denial",
            "v1_denial_evidence",
            "v1_denial_process",
        },
        "v1_denial_authority": {
            "v1ctl",
            "v1_denial_recorder",
            "v1_denial_process",
            "v1_denial_native",
            "v1_denial_evidence",
        },
        "v1_denial_evidence": set(),
    }
    for name, targets in allowed.items():
        path = Path(__file__).parents[1] / "app" / (name + ".py")
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.ImportFrom):
                assert node.level == 0
                modules = [node.module]
            elif isinstance(node, ast.Import):
                modules = [alias.name for alias in node.names]
            else:
                continue
            for mod in modules:
                if mod.startswith("app"):
                    assert mod in {"app." + target for target in targets}
                assert mod.split(".")[0] not in {"sqlalchemy", "psycopg", "alembic", "fastapi"}


def test_cross_invocation_state(private, tmp_path, monkeypatch):
    from app import v1_denial_process as proc
    from app import v1ctl as ctl

    release, g = grant()
    raw = e.encode(g)
    now = a.epoch(g["valid_from_utc"]) + 1
    control = tmp_path.parent / (tmp_path.name + "-control")
    control.mkdir(mode=0o700)
    fd = os.open(control, os.O_RDONLY)
    e.create(fd, "grant.json", raw)
    monkeypatch.setattr(a, "time", lambda: now)
    for module in (a, ctl, e, proc):
        monkeypatch.setattr(module, "monotonic", lambda: 10.0)
    monkeypatch.setattr(a, "listeners", lambda end: [])
    monkeypatch.setattr(a, "os", Mock(wraps=os))
    a.os.getuid.return_value = a.os.geteuid.return_value = 501

    def snapshot(file, name, **kw):
        if file != -1:
            return e.read(file, name)
        if name == "policy.json":
            return pinned(release, raw)
        raise AssertionError(name)

    from app import v1_denial_canary as c

    def controls(g, live, end, command, phase):
        return dict(
            phase=phase,
            start_ns=10**10,
            end_ns=10**10,
            ports=list(a.rec.PORTS),
            families=[4, 6],
            listeners="clear",
            dual_bind=phase != "passive",
        )

    monkeypatch.setattr(a.rec, "controls", controls)
    monkeypatch.setattr(a.rec, "fixtures", lambda *_: "d" * 64)
    monkeypatch.setattr(a.rec, "release", lambda *_: a.rec.Release(b"profile", "b" * 64, "test"))

    def measure(g, live, clock, spent, *_):
        alive = int(not supervisor.closed.return_value)
        return a.rec.Sample(
            "demo",
            "demo",
            g["profile_sha256"],
            clock,
            spent,
            10**10,
            int(now * 1000),
            -1000000,
            "b" * 64,
            True,
            alive,
            int(alive and supervisor.bound),
            "test",
            0,
        )

    monkeypatch.setattr(a.rec, "measure", measure)
    monkeypatch.setattr(a, "read", snapshot)
    owner = proc.Owner(99, 99, 110, "demo")
    supervisor = Mock(owner=owner)
    supervisor.registered.return_value = owner
    supervisor.observe.return_value = proc.Observation(
        owner, ((proc.HOST, proc.PORT),), proc.SURFACE, 0
    )
    supervisor.closed.return_value = True
    supervisor.proc.returncode = 0

    def spawn(*_):
        supervisor.closed.return_value = False
        supervisor.bound = False
        q = dict(
            pid=99,
            birth=110,
            group=99,
            nonce="1" * 64,
            generation="demo",
            end=55.0,
            work=130.0,
            profile=g["profile_sha256"],
            spec=c.SPEC,
            module="b" * 64,
        )
        with monkeypatch.context() as m:
            m.setattr(c, "os", Mock())
            c.os.getpid.return_value = c.os.getsid.return_value = 99
            m.setattr(c, "monotonic", lambda: 10.0)
            m.setattr(c, "probe", lambda i: 1)
            m.setattr(c, "Path", Mock())
            m.setattr(
                c,
                "sha256",
                Mock(
                    wraps=e.sha256,
                    side_effect=lambda b: (
                        e.sha256(b) if isinstance(b, bytes) else Mock(hexdigest=lambda: "b" * 64)
                    ),
                ),
            )
            reply = c.respond(q)
        supervisor.persist(
            dict(
                challenge=q,
                reply=reply,
                controls=dict(
                    binding=reply["binding"],
                    before=supervisor.controls("before", 55.0),
                    after=supervisor.controls("after", 55.0),
                ),
                owner_sha256=e.digest(repr(owner).encode()),
            )
        )
        supervisor.bound = True

    supervisor.spawn.side_effect = spawn
    supervisor.drain.side_effect = lambda *_: setattr(supervisor.closed, "return_value", True)
    monkeypatch.setattr(a, "Native", lambda *_: supervisor)
    client = Mock()
    monkeypatch.setattr(proc, "HTTPConnection", lambda *args, **kw: client)
    responses = iter(proc.MATRIX)

    def respond():
        _, _, status, body = next(responses)
        response = Mock(status=status)
        response.read.return_value = body
        response.getheader.side_effect = lambda k: str(len(body)) if k == "Content-Length" else None
        return response

    client.getresponse.side_effect = respond
    pin = e.digest(pinned(release, raw))
    try:
        for verb in ("preflight", "deny-check", "stop", "stop"):
            provider = a.Provider(fd, private, -1, verb, 10.0, pin)
            assert ctl._execute((verb,), provider) == 0
        assert provider.journal.chain()[-1]["stage"] == "result"
        assert provider.journal.detail()["labels"]["sql"]["value"] == "ENFORCED_ZERO"
        assert supervisor.spawn.call_count == 1
        assert client.request.call_count == 28
        with pytest.raises(ValueError):
            a.Provider(fd, private, -1, "deny-check", 10.0, pin)
        (control / "spent.json").unlink()
        with pytest.raises(ValueError):
            a.Provider(fd, private, -1, "deny-check", 10.0, pin)
        (tmp_path / "proof" / "extra").touch()
        with pytest.raises(ValueError):
            provider.journal.chain()
    finally:
        os.close(fd)


@pytest.mark.parametrize("mode", [0o400, 0o444, 0o600])
def test_uid_ticket_mode(private, tmp_path, mode):
    path = tmp_path / "policy.json"
    path.write_bytes(b"{}\n")
    path.chmod(mode)
    if mode == 0o400:
        assert e.read(private, path.name, trusted=True) == b"{}\n"
    else:
        with pytest.raises(ValueError):
            e.read(private, path.name, trusted=True)


def test_revoke_sticky(monkeypatch):
    provider = object.__new__(a.Provider)
    provider.control = 4
    provider.cancelled = False
    provider.spent = True
    provider.generation = "one"
    monkeypatch.setattr(a, "os", Mock())
    a.os.listdir.return_value = ["fast-stop.json"]
    assert provider.active("one") is False
    a.os.listdir.return_value = []
    assert provider.active("one") is False


@pytest.mark.parametrize(
    "section,key,value",
    [
        ("t1", "automatic", False),
        ("t1", "offset_us", True),
        ("t1", "offset_us", 1000001),
        ("t1", "offset_us", -1000001),
        ("t1", "stdout_sha256", "x" * 64),
        ("t1", "observed_utc", "yesterday"),
        ("t1", "command", "other"),
        ("n1", "db_a_stopped", False),
        ("n1", "restart_excluded", False),
        ("p1", "path_classes_sha256", ""),
        ("p1", "extra", True),
    ],
)
def test_bad_b4_even_if_reissued(section, key, value):
    release, g = grant()
    release["b4"][section][key] = value
    g["policy_sha256"] = e.digest(e.encode(release))
    raw = e.encode(g)
    with pytest.raises(ValueError):
        a.authenticate(pinned(release, raw), raw)


@pytest.mark.parametrize("key", ["valid_from_utc", "latest_start_utc", "valid_until_utc", "right"])
def test_minutes_only(key):
    release, g = grant()
    if key == "right":
        g["rights"]["health"]["from"] = "2030-01-01T10:00:01Z"
    else:
        g[key] = g[key][:-3] + "01Z"
    raw = e.encode(g)
    with pytest.raises(ValueError):
        a.authenticate(pinned(release, raw), raw)


def test_replay_time_and_deadline():
    p = object.__new__(a.Provider)
    p.t0 = 10.0
    p.wall = 100.0
    p.precheck = a.rec.Reference("a" * 64, 10)
    s = a.rec.Sample(
        "g", "b", "p", None, None, 11 * 10**9, 101999, 10, "a" * 64, True, 0, 0, "os", 0
    )
    p.check_time(s)
    from dataclasses import replace

    for changes in (
        dict(utc_ms=102000),
        dict(utc_ms=100000),
        dict(precheck_sha256="b" * 64),
        dict(sample_monotonic_ns=9 * 10**9),
        dict(precheck_offset_us=11),
    ):
        with pytest.raises(ValueError):
            p.check_time(replace(s, **changes))
    assert p.t0 == 10.0


def test_wrong_prior_observation():
    release, g = grant()
    raw = e.encode(g)
    g["b4"]["t1"]["stdout_sha256"] = "d" * 64
    with pytest.raises(ValueError):
        a.authenticate(pinned(release, raw), raw)
