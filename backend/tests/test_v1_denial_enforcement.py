"""Synthetic controls only. Never invoke Seatbelt, a probe, or a real service."""

import errno
import json
import struct
from dataclasses import replace
from pathlib import Path
from unittest.mock import MagicMock, Mock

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


@pytest.mark.parametrize(
    "i", [i for i, row in enumerate(c.ROWS) if row[0] in {"C03", "C04", "C06"}]
)
def test_network_rows_only_on_doubles(monkeypatch, i):
    factory = MagicMock()
    monkeypatch.setattr(c.socket, "socket", factory)
    sock = factory.return_value.__enter__.return_value
    _, op, target = c.ROWS[i]
    host, port = target.rsplit(":", 1)
    addr = (host.strip("[]"), int(port))
    call = sock.sendto if op == "udp" else sock.connect
    call.side_effect = PermissionError(errno.EPERM, "denied")
    assert c.probe(i) == errno.EPERM
    factory.assert_called_once_with(
        c.socket.AF_INET6 if host.startswith("[") else c.socket.AF_INET,
        c.socket.SOCK_DGRAM if op == "udp" else c.socket.SOCK_STREAM,
    )
    if op == "udp":
        call.assert_called_once_with(bytes(1), addr)
    else:
        call.assert_called_once_with(addr)
    for err in (errno.EACCES, errno.ECONNREFUSED, errno.ETIMEDOUT, errno.ENETUNREACH):
        call.side_effect = OSError(err, "wrong errno")
        with pytest.raises(OSError):
            c.probe(i)
    call.side_effect = None
    call.return_value = 1
    with pytest.raises(ValueError):
        c.probe(i)
    sock.settimeout.side_effect = PermissionError(errno.EPERM, "setup")
    with pytest.raises(PermissionError):
        c.probe(i)
    factory.side_effect = PermissionError(errno.EPERM, "create")
    with pytest.raises(PermissionError):
        c.probe(i)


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
    s = r.Sample(
        "x", "y", r.PROFILE_PIN, None, None, 10**9, 1000, -1000000, "a" * 64, True, 0, 0, "os", 0
    )
    r.validate(s, 10**9, 1000)
    for change in (
        dict(awake=1),
        dict(processes=False),
        dict(listeners=2),
        dict(precheck_offset_us=-1000001),
        dict(precheck_sha256="bad"),
        dict(utc_ms=2000),
        dict(sample_monotonic_ns=10**9 + 1),
    ):
        with pytest.raises(ValueError):
            r.validate(replace(s, **change), 10**9, 1000)
    r.validate(s, 3 * 10**9, 3000)


def test_denied_release(monkeypatch):
    monkeypatch.setattr(a, "read", Mock(return_value=b"untrusted"))
    with pytest.raises(ValueError):
        a.Provider(4, 5, 6, "preflight", 1.0, "0" * 64)
    a.read.assert_called_once_with(6, "policy.json", trusted=True)


def test_precheck_distinct_from_wall(monkeypatch):
    monkeypatch.setattr(r, "reference", lambda g: r.Reference("b" * 64, 800000))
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
    assert s.precheck_offset_us == 800000 and s.precheck_sha256 == "b" * 64


@pytest.mark.parametrize("sign", ["-", "+"])
def test_sntp_bound(sign):
    raw = (sign + "1.000000 +/- 0.000123 time.apple.com 192.0.2.10\n").encode()
    assert r.parse_sntp(raw, b"", 0) == (
        e.digest(raw),
        -1000000 if sign == "-" else 1000000,
        "0.000123",
    )
    for bad in (
        raw + raw,
        raw.rstrip(),
        raw.replace(b"1.000000", b"1.000001"),
        raw.replace(b"1.000000", b"NaN"),
        raw.replace(b"apple", b"other"),
        raw.replace(b"192.", b"999."),
        raw + b"error",
    ):
        with pytest.raises(ValueError):
            r.parse_sntp(bad, b"", 0)
    with pytest.raises(ValueError):
        r.parse_sntp(raw, b"error", 0)
    with pytest.raises(ValueError):
        r.parse_sntp(raw, b"", 1)


def test_profile_classes():
    profile = (Path(__file__).parents[1] / r.PROFILE).read_bytes()
    base = str(r.ROOT)
    custody = [dict(kind="subtree", path="/synthetic/closed")]
    product = [dict(kind="file", path=base + "/runtime-neighbor")]
    expected = dict(version="P1", profile_sha256=r.PROFILE_PIN, custody=custody, product=product)
    assert r.path_classes(profile, custody, product) == e.digest(e.encode(expected))
    for target in (
        base,
        base + "/runtime/sub",
        base + "/RUNTIME",
        "/usr",
        "/dev/null",
        "/synthetic/../allowed",
        base + "/lib/product/app/v1_denial_canary.py",
    ):
        with pytest.raises(ValueError):
            r.path_classes(profile, custody, [dict(kind="subtree", path=target)])
    with pytest.raises(ValueError):
        r.path_classes(profile + b" ", custody, product)
    with pytest.raises(ValueError):
        r.path_classes(profile, [], product)


TABLE = (
    "Active Internet connections (including servers)\n"
    "Proto Recv-Q Send-Q Local Address Foreign Address (state)\n"
    "tcp4 0 0 127.0.0.1.7777 *.* LISTEN\n"
    "tcp6 0 0 ::1.7777 *.* LISTEN\n"
)


@pytest.mark.parametrize(
    "proto,addr",
    [("tcp4", "127.0.0.1"), ("tcp6", "::1"), ("tcp46", "*"), ("tcp6", "::ffff:127.0.0.1")],
)
@pytest.mark.parametrize("port", [5432, 5433, 5436, 5437, 8765, 18765])
def test_busy(proto, addr, port):
    with pytest.raises(ValueError):
        r.survey(TABLE + f"{proto} 0 0 {addr}.{port} *.* LISTEN\n")


def test_table_integrity():
    r.survey(TABLE)
    for bad in (
        "",
        TABLE.rstrip(),
        TABLE.split("tcp6")[0],
        TABLE + "changed\n",
        TABLE.replace("tcp6", "udp6"),
        TABLE + "tcp4 0 0 *.18765 *.* CLOSED\n",
    ):
        with pytest.raises(ValueError):
            r.survey(bad)


@pytest.mark.parametrize("fail", ["ipv4", "ipv6", "reuse", "none"])
def test_dual_close(monkeypatch, fail):
    managers = [MagicMock(), MagicMock()]
    monkeypatch.setattr(r.socket, "socket", Mock(side_effect=managers))
    for i, manager in enumerate(managers):
        sock = manager.__enter__.return_value
        sock.family = (r.socket.AF_INET, r.socket.AF_INET6)[i]
        sock.get_inheritable.return_value = False
        sock.getsockopt.side_effect = lambda level, opt: int(
            level == r.socket.IPPROTO_IPV6 or fail == "reuse"
        )
        sock.getsockname.return_value = (("127.0.0.1", "::1")[i], 18765)
        if fail == ("ipv4", "ipv6")[i]:
            sock.bind.side_effect = OSError
    if fail == "none":
        r.vacancy()
    else:
        with pytest.raises((OSError, ValueError)):
            r.vacancy()
    for manager in managers:
        manager.__exit__.assert_called_once()


def test_passive_then_busy(monkeypatch):
    profile = (Path(__file__).parents[1] / r.PROFILE).read_bytes()
    live = r.Release(profile, "x", "os")
    cmd = Mock(side_effect=[TABLE, TABLE.replace("7777", "5436")])
    monkeypatch.setattr(r, "reference", Mock())
    monkeypatch.setattr(r, "vacancy", Mock())
    monkeypatch.setattr(r, "monotonic_ns", lambda: 10**9)
    g = dict(profile_sha256=r.PROFILE_PIN)
    r.controls(g, live, 2.0, cmd)
    r.vacancy.assert_not_called()
    with pytest.raises(ValueError):
        r.controls(g, live, 2.0, cmd, "before")
    r.vacancy.assert_called_once()


def test_network_evidence_replay():
    row = dict(
        phase="before",
        start_ns=1,
        end_ns=2,
        ports=list(r.PORTS),
        families=[4, 6],
        listeners="clear",
        dual_bind=True,
    )
    assert r.check_controls(row, "before", 1, 1.0) == 2
    for changes in (
        dict(phase="after"),
        dict(families=[4]),
        dict(ports=[8765]),
        dict(start_ns=0),
        dict(end_ns=10**9),
        dict(dual_bind=1),
        dict(start_ns=True),
        dict(extra=1),
    ):
        with pytest.raises(ValueError):
            r.check_controls(dict(row, **changes), "before", 1, 1.0)


def test_table_unknown_columns():
    for malformed in (
        TABLE.replace("(state)", "(state) extra"),
        TABLE.replace("LISTEN", "LISTEN changed"),
        TABLE.replace("tcp6", "tcp4"),
        TABLE.replace("7777", "70000"),
    ):
        with pytest.raises(ValueError):
            r.survey(malformed)


def test_deny_on_close_error(monkeypatch):
    context = MagicMock()
    monkeypatch.setattr(c.socket, "socket", context)
    context.return_value.__enter__.return_value.connect.side_effect = PermissionError(
        errno.EPERM, "deny"
    )
    context.return_value.__exit__.side_effect = OSError(errno.EPERM, "close")
    with pytest.raises(PermissionError, match="close"):
        c.probe(4)
