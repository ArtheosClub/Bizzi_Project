"""Synthetic controls only. Never invoke Seatbelt, a probe, or a real service."""

import errno
import json
import struct
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock

import pytest

from app import v1_denial_authority as a
from app import v1_denial_canary as c
from app import v1_denial_evidence as e
from app import v1_denial_recorder as r


def test_recipe():
    root = Path(__file__).parents[1]
    profile = (root / r.PROFILE).read_bytes()
    assert e.digest(profile) == r.PROFILE_PIN
    lines = profile.decode("ascii").splitlines()
    assert lines[:2] == ["(version 1)", "(deny default)"]
    assert [line.split()[1] for line in lines if line.startswith(";")] == [
        f"S0{i}" for i in range(1, 9)
    ]
    assert lines[-1] == '(allow network-inbound (local tcp "localhost:8765"))'
    for forbidden in ("network-outbound", "network-bind", "file-write", "process-fork", "(import"):
        assert forbidden not in profile.decode()
    recipe = json.loads((root / "packaging/p6_manifest.json").read_bytes())
    assert len(recipe["wheels"]) == 6 and len(recipe["files"]) == 11
    assert all(item["mode"] == "0444" for item in recipe["files"][-3:])
    assert set(e.BASIS) == set(
        "custody_reads product_writes checkouts sql sessions "
        "provider_calls unauthorized_children violations".split()
    )


@pytest.fixture
def exchange():
    q = dict(
        pid=20,
        group=20,
        birth=123,
        generation="test",
        nonce="1" * 64,
        module="2" * 64,
        profile=r.PROFILE_PIN,
        spec=c.SPEC,
        end=45.0,
        work=120.0,
    )
    rows = [
        dict(
            id=name,
            index=i,
            errno=errno.EPERM if i else 0,
            outcome="positive" if not i else "diagnostic" if name == "C10" else "denied",
        )
        for i, (name, _, _) in enumerate(c.ROWS)
    ]
    return q, dict(binding=c.pin(q), rows=rows, rows_sha256=c.pin(rows))


def test_exact_rows(exchange):
    assert {row[0] for row in c.ROWS} == {f"C{i:02}" for i in range(11)}
    assert len(c.ROWS) == 25
    q, b = exchange
    c.validate(q, b)
    b["rows"][-1]["errno"] = errno.ENOENT
    b["rows_sha256"] = c.pin(b["rows"])
    c.validate(q, b)


@pytest.mark.parametrize(
    "bad",
    [
        0,
        True,
        errno.EACCES,
        errno.ECONNREFUSED,
        errno.ENOENT,
        errno.EADDRINUSE,
        errno.ETIMEDOUT,
        errno.ENETUNREACH,
    ],
)
def test_every_denial(exchange, bad):
    q, b = exchange
    for row in b["rows"][1:-1]:
        row["errno"] = bad
        b["rows_sha256"] = c.pin(b["rows"])
        with pytest.raises(ValueError):
            c.validate(q, b)
        row["errno"] = errno.EPERM


@pytest.mark.parametrize(
    "change",
    [
        "duplicate",
        "missing",
        "extra",
        "reverse",
        "nonce",
        "generation",
        "pid",
        "group",
        "birth",
        "spec",
        "profile",
        "work",
        "module",
        "end",
        "digest",
        "stage",
    ],
)
def test_wrong_exchange(exchange, change):
    q, b = exchange
    rows = b["rows"]
    if change == "duplicate":
        rows[2] = rows[1]
    elif change == "missing":
        rows.pop()
    elif change == "extra":
        rows.append(rows[-1])
    elif change == "reverse":
        rows.reverse()
    elif change == "stage":
        rows[1]["outcome"] = "positive"
    elif change != "digest":
        q[change] = 99 if not isinstance(q[change], str) else "f" * 64
    b["rows_sha256"] = c.pin(rows) if change != "digest" else "a" * 64
    with pytest.raises(ValueError):
        c.validate(q, b)


def test_r2(monkeypatch):
    sock = Mock()
    monkeypatch.setattr(c, "socket", sock)
    for i, (code, _, _) in enumerate(c.ROWS):
        if code in {"C03", "C04", "C06"}:
            with pytest.raises(ValueError, match="unqualified"):
                c.probe(i)
    sock.socket.assert_not_called()
    with pytest.raises(ValueError):
        r.reference()
    with pytest.raises(ValueError):
        r.controls()


@pytest.mark.parametrize(
    "raw", [b"", b"f" * 64, b"A" * 64 + b"\n", b"a" * 64 + b"\nX", b"a" * 64 + b"\n"]
)
def test_external_stdin(monkeypatch, raw):
    monkeypatch.setattr(a, "monotonic", lambda: 10.0)
    monkeypatch.setattr(a, "select", Mock())
    a.select.select.return_value = ([0], [], [])
    monkeypatch.setattr(a, "os", Mock())
    a.os.read.return_value = raw
    if raw == b"a" * 64 + b"\n":
        assert a.Provider.ticket(11.0) == "a" * 64
    else:
        with pytest.raises(ValueError):
            a.Provider.ticket(11.0)
    a.os.read.assert_called_once_with(0, 66)
    with pytest.raises(ValueError):
        a.Provider.ticket(10.0)


def test_limits(monkeypatch):
    monkeypatch.setattr(c, "monotonic", lambda: 10.0)
    channel = Mock()
    for size in (0, c.LIMIT + 1):
        channel.recv.return_value = struct.pack("!I", size)
        with pytest.raises(ValueError):
            c.receive(channel, 11.0)
    channel.recv.side_effect = [b"\0", b"\0\0\2", b"{", b"}"]
    assert c.receive(channel, 11.0) == {}
    with pytest.raises(ValueError):
        c.send(channel, {}, 10.0)
    with pytest.raises(ValueError):
        c.send(channel, dict(blob="x" * c.LIMIT), 11.0)


def test_sample():
    s = r.Sample("x", "y", r.PROFILE_PIN, None, None, 10**9, 1000, -490, 10, True, 0, 0, "os", 0)
    r.validate(s, 10**9, 1000)
    for change in (
        dict(awake=1),
        dict(processes=False),
        dict(listeners=2),
        dict(offset_ms=491),
        dict(uncertainty_ms=11),
        dict(utc_ms=1001),
        dict(sample_monotonic_ns=10**9 + 1),
    ):
        with pytest.raises(ValueError):
            r.validate(replace(s, **change), 10**9, 1000)
    with pytest.raises(ValueError):
        r.validate(s, 3 * 10**9, 3000)


def test_denied_release(monkeypatch):
    monkeypatch.setattr(a, "read", Mock(return_value=b"untrusted"))
    with pytest.raises(ValueError):
        a.Provider(4, 5, 6, "preflight", 1.0, "0" * 64)
    a.read.assert_called_once_with(6, "policy.json", trusted=True)


def test_clock_not_wall_echo(monkeypatch):
    monkeypatch.setattr(r, "reference", lambda: r.Reference(1000, 10**9, 5))
    monkeypatch.setattr(r, "time_ns", lambda: 10**9)
    monkeypatch.setattr(r, "monotonic_ns", lambda: 10**9)
    monkeypatch.setattr(r, "uptime", lambda: 0)
    cmd = Mock(side_effect=["PreventSystemSleep 1", "1 init\n2 example"])
    s = r.measure(
        dict(generation="test", boot_id="boot", profile_sha256=r.PROFILE_PIN),
        r.Release(b"x", "a", "os"),
        None,
        None,
        5.0,
        cmd,
        0,
    )
    assert s.offset_ms == 0 and s.uncertainty_ms == 5
