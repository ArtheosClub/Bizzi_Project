"""Synthetic controls only. Never invoke Seatbelt, a probe, or a real service."""

import ctypes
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
    a.os.fstat.return_value.st_mode = 0o010600
    a.os.read.side_effect = [raw, b""]
    if raw == b"a" * 64 + b"\n":
        assert a.Provider.ticket(11.0) == "a" * 64
    else:
        with pytest.raises(ValueError):
            a.Provider.ticket(11.0)
    assert a.os.read.call_args_list[0].args == (0, 66)
    assert a.os.read.call_count == (2 if 0 < len(raw) < 66 else 1)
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


LSOF = "p42\nf3u\nn127.0.0.1:7777\nf4\nn[::1]:7777\np43\nf9r\nn*:7777\n"


def pcb(port=7777, flags=1, state=1, protocol=6, family=2, length=472):
    row = bytearray(472)
    struct.pack_into("<I", row, 0, length)
    struct.pack_into(">HH", row, 20, 18765, port)  # foreign port is irrelevant
    row[96] = flags
    struct.pack_into("<ii", row, 176, protocol, family)
    struct.pack_into("<I", row, 252, 501)
    struct.pack_into("<i", row, 292, state)
    return bytes(row)


def table(*rows, count=None):
    header = struct.pack("<IIQQ", 24, len(rows) if count is None else count, 10, 11)
    return header + b"".join(rows) + header


@pytest.mark.parametrize("flags,family", [(1, 2), (2, 30), (3, 30)])
@pytest.mark.parametrize("port", [5432, 5433, 5436, 5437, 8765, 18765])
def test_busy(flags, family, port):
    with pytest.raises(ValueError):
        r.survey(table(pcb(flags=3), pcb(port, flags, family=family)), {7777})
    with pytest.raises(ValueError):
        r._listeners(f"p1\nf2\nn*:{port}\n")


@pytest.mark.parametrize("n,total", [(47, 49), (40, 44), (2, 2)])
def test_filtered_table(n, total):
    rows = [pcb(), pcb(flags=2, family=30)] + [pcb(5432, state=4)] * (n - 2)
    raw = table(*rows, count=total)
    assert len(raw) == {47: 22232, 40: 18928, 2: 992}[n]
    r.survey(raw, r._listeners(LSOF))
    with pytest.raises(ValueError):
        r.survey(raw, {7777, 8888})


def bind_doubles(monkeypatch, fail=None, index=0):
    events = []
    managers = []
    monkeypatch.setattr(r, "monotonic_ns", lambda: 10**9)
    for i in range(12):
        manager = MagicMock()
        sock = manager.__enter__.return_value
        sock.family = (r.socket.AF_INET, r.socket.AF_INET6)[i % 2]
        sock.get_inheritable.return_value = False
        sock.getsockopt.side_effect = lambda level, opt: int(level == r.socket.IPPROTO_IPV6)
        sock.getsockname.side_effect = lambda s=sock: s.bind.call_args.args[0]
        sock.bind.side_effect = lambda addr: events.append(addr)
        manager.__exit__.side_effect = lambda *args, n=i: events.append(n)
        if i == index:
            if fail == "bind":
                sock.bind.side_effect = OSError(errno.EADDRINUSE, "busy")
            elif fail == "option":
                sock.getsockopt.side_effect = OSError
            elif fail == "reuse":
                sock.getsockopt.side_effect = lambda *_: 1
            elif fail == "address":
                sock.getsockname.side_effect = lambda: ("*", 1)
            elif fail == "close":
                manager.__exit__.side_effect = OSError
            elif fail == "v6":
                sock.getsockopt.side_effect = lambda *_: 0
            elif fail == "inheritable":
                sock.get_inheritable.return_value = True
        managers.append(manager)
    monkeypatch.setattr(r.socket, "socket", Mock(side_effect=managers))
    return events, managers


@pytest.mark.parametrize("index", range(12))
@pytest.mark.parametrize("fail", ["bind", "option", "reuse", "address", "close", "inheritable"])
def test_dual_close(monkeypatch, index, fail):
    _, managers = bind_doubles(monkeypatch, fail, index)
    with pytest.raises((OSError, ValueError)):
        r.vacancy(2.0)
    opened = 2 * (1 + index // 2)
    assert r.socket.socket.call_count == opened
    for manager in managers[:opened]:
        manager.__exit__.assert_called_once()


def test_passive_then_busy(monkeypatch):
    profile = (Path(__file__).parents[1] / r.PROFILE).read_bytes()
    live = r.Release(profile, "x", "26C91")
    cmd = Mock(return_value=LSOF)
    monkeypatch.setattr(r, "reference", Mock())
    monkeypatch.setattr(r, "_tcp_snapshot", Mock(return_value=table(pcb(flags=3))))
    g = dict(profile_sha256=r.PROFILE_PIN)
    events, _ = bind_doubles(monkeypatch)
    assert r.controls(g, live, 2.0, cmd)["dual_bind"] is False
    assert cmd.call_count == r._tcp_snapshot.call_count == 1
    r.socket.socket.assert_not_called()

    def record_order(label, log, calls, value):
        def observe(*args):
            log.append((label, len(calls)))
            return value

        return observe

    for phase in ("before", "after"):
        events, managers = bind_doubles(monkeypatch)
        observed = []
        cmd.side_effect = record_order("lsof", observed, events, LSOF)
        r._tcp_snapshot.side_effect = record_order("kernel", observed, events, table(pcb(flags=3)))
        result = r.controls(g, live, 2.0, cmd, phase)
        assert r.check_controls(result, phase, 0, 2.0) == 10**9
        assert observed == [("lsof", 24), ("kernel", 24)]
        assert events == [
            event
            for i, port in enumerate((5432, 5433, 5436, 5437, 8765, 18765))
            for event in (("127.0.0.1", port), ("::1", port), 2 * i + 1, 2 * i)
        ]
        for i, manager in enumerate(managers):
            sock = manager.__enter__.return_value
            sock.listen.assert_not_called()
            sock.connect.assert_not_called()
            if i % 2:
                sock.setsockopt.assert_called_once_with(
                    r.socket.IPPROTO_IPV6, r.socket.IPV6_V6ONLY, 1
                )
    bind_doubles(monkeypatch)
    r._tcp_snapshot.side_effect = None
    r._tcp_snapshot.return_value = table(pcb(flags=3), pcb(5436))
    with pytest.raises(ValueError):
        r.controls(g, live, 2.0, cmd, "before")
    assert cmd.call_args.args[1:] == ("/usr/sbin/lsof", "-nP", "-iTCP", "-sTCP:LISTEN", "-Fpfn")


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


def test_table_integrity():
    good = table(pcb(flags=3))
    for malformed in (
        b"",
        good[:-1],
        good + b"x",
        good[:-1] + b"\x01",
        table(count=1),
        table(pcb(flags=3), count=0),
        table(pcb(), pcb(flags=2), count=1),
        table(pcb(flags=3, length=0)),
        table(pcb(flags=3, length=471)),
        table(pcb()),
        table(pcb(flags=3), pcb(flags=4)),
        table(pcb(flags=3, state=11)),
        table(pcb(flags=3, protocol=17)),
        table(pcb(flags=3, family=1)),
        table(pcb(flags=3), pcb(18765, state=0)),
        table(pcb(0, flags=3)),
        table(pcb(0x611E, flags=3)),
    ):
        with pytest.raises(ValueError):
            r.survey(malformed, {7777})
    with pytest.raises(ValueError):
        r.survey(good, set())


@pytest.mark.parametrize(
    "bad",
    [
        "",
        LSOF.rstrip(),
        LSOF + "p2\n",
        "p1\np2\nf1\nn*:7\n",
        "f1\nn*:7\n",
        "p1\nn*:7\n",
        "p1\nf2\nf3\nn*:7\n",
        LSOF + "?\n",
        LSOF + "f9\n",
        LSOF.replace("*:", "bad:"),
        LSOF.replace("::1", "::1%en0->peer"),
        LSOF.replace("*:", "127.0.0.1:7->*:"),
        LSOF.replace("7777", "65536"),
        LSOF.replace("7777", "0"),
    ],
)
def test_incomplete_lsof(bad):
    with pytest.raises(ValueError):
        r._listeners(bad)


def test_deny_on_close_error(monkeypatch):
    context = MagicMock()
    monkeypatch.setattr(c.socket, "socket", context)
    context.return_value.__enter__.return_value.connect.side_effect = PermissionError(
        errno.EPERM, "deny"
    )
    context.return_value.__exit__.side_effect = OSError(errno.EPERM, "close")
    with pytest.raises(PermissionError, match="close"):
        c.probe(4)


def test_vacancy_partial_creation_and_v6(monkeypatch):
    _, managers = bind_doubles(monkeypatch, "v6", 1)
    with pytest.raises(ValueError):
        r.vacancy(2.0)
    managers[0].__exit__.assert_called_once()
    managers[1].__exit__.assert_called_once()
    _, managers = bind_doubles(monkeypatch)
    r.socket.socket.side_effect = [managers[0], OSError()]
    with pytest.raises(OSError):
        r.vacancy(2.0)
    managers[0].__exit__.assert_called_once()


def test_limits_during_survey(monkeypatch):
    monkeypatch.setattr(r, "reference", Mock())
    monkeypatch.setattr(r, "monotonic_ns", lambda: 10**9)
    profile = (Path(__file__).parents[1] / r.PROFILE).read_bytes()
    live = r.Release(profile, "x", "26C91")
    g = dict(profile_sha256=r.PROFILE_PIN)
    cmd = Mock(return_value=LSOF)

    def slow():
        monkeypatch.setattr(r, "monotonic_ns", lambda: 2 * 10**9)
        return table(pcb(flags=3))

    monkeypatch.setattr(r, "_tcp_snapshot", slow)
    with pytest.raises(ValueError):
        r.controls(g, live, 5.0, cmd)
    assert cmd.call_args.args[0] == 2.0


@pytest.mark.parametrize("rc,size", [(1, 520), (0, 0), (0, 4000000), (0, 520)])
def test_kernel_read(monkeypatch, rc, size):
    lib = Mock()

    def read(name, buf, length, new, n):
        assert name == b"net.inet.tcp.pcblist64" and new is None and n == 0
        raw = table(pcb(flags=3))
        buf[: len(raw)] = raw
        ctypes.cast(length, ctypes.POINTER(ctypes.c_size_t))[0] = size
        return rc

    lib.sysctlbyname.side_effect = read
    monkeypatch.setattr(r, "sys", Mock(platform="darwin"))
    monkeypatch.setattr(r, "os", Mock())
    r.os.uname.return_value.machine = "arm64"
    r.os.getuid.return_value = r.os.geteuid.return_value = 501
    monkeypatch.setattr(ctypes, "CDLL", Mock(return_value=lib))
    if rc or size != 520:
        with pytest.raises(ValueError):
            r._tcp_snapshot()
    else:
        assert r._tcp_snapshot() == table(pcb(flags=3))
    lib.sysctlbyname.assert_called_once()


@pytest.mark.parametrize("error", [0, errno.ENOENT, errno.EPERM, errno.EBADF])
def test_acl_null(monkeypatch, error):
    lib = Mock()

    def get(fd, kind):
        assert (fd, kind, ctypes.get_errno()) == (7, 0x100, 0)
        ctypes.set_errno(error)
        return None

    lib.acl_get_fd_np.side_effect = get
    monkeypatch.setattr(e, "sys", Mock(platform="darwin"))
    monkeypatch.setattr(ctypes, "CDLL", Mock(return_value=lib))
    previous = ctypes.set_errno(errno.ENOENT)
    try:
        if error == errno.ENOENT:
            e.acl(7)
        else:
            with pytest.raises(ValueError):
                e.acl(7)
    finally:
        ctypes.set_errno(previous)
    lib.acl_free.assert_not_called()
    lib.acl_to_text.assert_not_called()


@pytest.mark.parametrize("value", [b"", b"!#acl 1\n", b"entry", None, b"free error"])
def test_acl_handles(monkeypatch, value):
    lib = Mock()
    lib.acl_get_fd_np.return_value = 12
    lib.acl_to_text.return_value = 34 if value is not None else None
    lib.acl_free.side_effect = [1 if value == b"free error" else 0, 0]
    monkeypatch.setattr(e, "sys", Mock(platform="darwin"))
    monkeypatch.setattr(ctypes, "CDLL", Mock(return_value=lib))
    monkeypatch.setattr(ctypes, "string_at", Mock(return_value=value))
    if value in (b"", b"!#acl 1\n"):
        e.acl(7)
    else:
        with pytest.raises(ValueError):
            e.acl(7)
    assert [a.args[0].value for a in lib.acl_free.call_args_list] == (
        [12] if value is None else [34, 12]
    )
    monkeypatch.setattr(e, "sys", Mock(platform="linux"))
    with pytest.raises(ValueError):
        e.acl(7)


@pytest.mark.parametrize(
    "case",
    [
        "valid",
        "missing",
        "extra",
        "device",
        "node",
        "mount",
        "uuid",
        "mismatch",
        "moved",
        "otherfs",
        "timeout",
        "plist",
    ],
)
def test_volume_identity(monkeypatch, case):
    root = Mock()
    info = Mock(st_dev=3, st_uid=501, st_mode=0o40700, st_ino=10)
    root.lstat.side_effect = [info, Mock(st_ino=11, st_dev=3) if case == "moved" else info]
    root.parent.lstat.return_value = info
    monkeypatch.setattr(r, "ROOT", root)
    mount = Mock()
    mount.lstat.return_value = Mock(st_dev=4 if case == "otherfs" else 3, st_mode=0o40700)
    monkeypatch.setattr(r, "Path", Mock(return_value=mount))
    monkeypatch.setattr(r, "inventory", Mock(return_value=(b"profile", "module")))
    dev = "/dev/disk3s5"
    point = "/System/Volumes/Data Store"
    volume = "00000000-1111-2222-3333-444444444444"
    df = f"Filesystem 512-blocks Used Available Capacity Mounted on\n{dev} 9 2 7 22% {point}\n"
    df = {"missing": "", "extra": df + "extra\n", "device": df.replace(dev, "foo")}.get(case, df)
    meta = dict(DeviceNode=dev, MountPoint=point, VolumeUUID=volume)
    if case in ("node", "mount", "uuid"):
        meta[{"node": "DeviceNode", "mount": "MountPoint", "uuid": "VolumeUUID"}[case]] = "bad"
    replies = {
        ("/usr/sbin/sysctl", "-n", "kern.bootsessionuuid"): "boot",
        ("/usr/sbin/ioreg", "-rd1", "-c", "IOPlatformExpertDevice"): '"IOPlatformUUID" = "id"',
        ("/bin/df", "-P", str(root)): df,
        ("/usr/sbin/diskutil", "info", "-plist", dev): (
            "bad" if case == "plist" else r.plistlib.dumps(meta).decode()
        ),
        ("/usr/bin/sw_vers", "-buildVersion"): "26C91",
    }

    def cmd(end, *args):
        assert end == 12
        if case == "timeout" and args[0] == "/usr/sbin/diskutil":
            raise TimeoutError
        return replies[args]

    g = dict(
        boot_id="boot",
        host_id=r.sha256(b"id").hexdigest(),
        volume_id="different" if case == "mismatch" else volume,
    )
    if case == "valid":
        assert r.release(g, 12, cmd, Mock()).build == "26C91"
    else:
        with pytest.raises((ValueError, TimeoutError, r.plistlib.InvalidFileException)):
            r.release(g, 12, cmd, Mock())


def frame_pipe(monkeypatch, chunks):
    monkeypatch.setattr(a, "monotonic", lambda: 10.0)
    monkeypatch.setattr(a, "select", Mock())
    a.select.select.return_value = ([0], [], [])
    monkeypatch.setattr(a, "os", Mock())
    a.os.fstat.return_value.st_mode = 0o010600
    a.os.read.side_effect = chunks


FRAME = b"f" * 64 + b"\n"


@pytest.mark.parametrize("cut", range(1, 65))
def test_b7_ticket_split(monkeypatch, cut):
    frame_pipe(monkeypatch, [FRAME[:cut], FRAME[cut:], b""])
    assert a.Provider.ticket(11) == "f" * 64
    assert [c.args for c in a.os.read.call_args_list] == [(0, 66), (0, 66 - cut), (0, 1)]


@pytest.mark.parametrize("cut", range(65))
def test_b7_short_eof(monkeypatch, cut):
    frame_pipe(monkeypatch, [FRAME[:cut], b""])
    with pytest.raises(ValueError):
        a.Provider.ticket(11)


def test_b7_interrupts(monkeypatch):
    frame_pipe(monkeypatch, [BlockingIOError(), *[bytes([b]) for b in FRAME], b""])
    a.select.select.side_effect = [InterruptedError()] + [([0], [], [])] * 67
    assert a.Provider.ticket(11) == "f" * 64
    assert all(c.args[-1] == 1 for c in a.select.select.call_args_list)


@pytest.mark.parametrize(
    "chunks",
    [
        [FRAME, b"x"],
        [FRAME, b"a"],
        [FRAME[:-1] + b"\r\n"],
        [b"\xff" + FRAME[1:], b""],
        [b" " + FRAME[1:], b""],
        [FRAME[:-1] + b" ", b""],
    ],
)
def test_b7_bad_frame(monkeypatch, chunks):
    frame_pipe(monkeypatch, chunks)
    with pytest.raises(ValueError):
        a.Provider.ticket(11)


def test_b7_deadline_and_nonpipe(monkeypatch):
    frame_pipe(monkeypatch, [FRAME, b""])
    a.os.fstat.return_value.st_mode = 0o100600
    with pytest.raises(ValueError):
        a.Provider.ticket(11)
    a.os.read.assert_not_called()
    a.os.fstat.return_value.st_mode = 0o010600
    a.select.select.side_effect = [([0], [], []), ([], [], [])]
    with pytest.raises(ValueError):
        a.Provider.ticket(11)
    frame_pipe(monkeypatch, [FRAME, b""])
    a.monotonic = Mock(side_effect=[10, 10, 10, 10, 10, 11])
    with pytest.raises(ValueError):
        a.Provider.ticket(11)


def pair_fixture(monkeypatch, outputs, snapshots):
    monkeypatch.setattr(r, "reference", Mock())
    monkeypatch.setattr(r, "monotonic_ns", lambda: 10**9)
    monkeypatch.setattr(r, "vacancy", Mock())
    monkeypatch.setattr(r, "_tcp_snapshot", Mock(side_effect=snapshots))
    profile = (Path(__file__).parents[1] / r.PROFILE).read_bytes()
    live = r.Release(profile, "x", "26C91")
    return dict(profile_sha256=r.PROFILE_PIN), live, Mock(side_effect=outputs)


@pytest.mark.parametrize("phase", ["passive", "before", "after"])
@pytest.mark.parametrize("second_ok", [True, False])
def test_b7_fresh_pair(monkeypatch, phase, second_ok):
    # The second observation has a different listener. Neither side may be reused.
    g, live, cmd = pair_fixture(
        monkeypatch,
        [LSOF, LSOF.replace("7777", "8888")],
        [table(pcb(9999, 3)), table(pcb(8888 if second_ok else 7777, 3))],
    )
    if second_ok:
        assert r.controls(g, live, 1.8, cmd, phase)["phase"] == phase
    else:
        with pytest.raises(ValueError):
            r.controls(g, live, 1.8, cmd, phase)
    assert cmd.call_count == r._tcp_snapshot.call_count == 2
    assert [call.args[0] for call in cmd.call_args_list] == [1.8, 1.8]
    assert r.vacancy.call_count == int(phase != "passive")


@pytest.mark.parametrize(
    "output,data",
    [
        ("", None),
        (LSOF[:-1], None),
        (TimeoutError(), None),
        (LSOF, OSError()),
        (LSOF, table(pcb(8888, 1))),
        (LSOF, table(pcb(8888, 2))),
        (LSOF, table(pcb(8888, 3))[:-1]),
        (LSOF, table(pcb(18765, 3, state=4))),
        *((LSOF, table(pcb(port, 3))) for port in r.PORTS),
        *((LSOF.replace("7777", str(port)), None) for port in r.PORTS),
    ],
)
def test_b7_no_danger_retry(monkeypatch, output, data):
    g, live, cmd = pair_fixture(monkeypatch, [output, LSOF], [data, table(pcb(flags=3))])
    with pytest.raises((ValueError, OSError)):
        r.controls(g, live, 5, cmd)
    assert cmd.call_count == 1
    assert r._tcp_snapshot.call_count == int(data is not None)


def test_b7_pair_deadline(monkeypatch):
    g, live, cmd = pair_fixture(
        monkeypatch, [LSOF, LSOF], [table(pcb(8888, 3)), table(pcb(flags=3))]
    )

    def observations():
        yield table(pcb(8888, 3))
        monkeypatch.setattr(r, "monotonic_ns", lambda: 2 * 10**9)
        yield table(pcb(flags=3))

    r._tcp_snapshot.side_effect = observations()
    with pytest.raises(ValueError):
        r.controls(g, live, 5, cmd)
    assert [call.args[0] for call in cmd.call_args_list] == [2, 2]
