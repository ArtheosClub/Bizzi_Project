from unittest.mock import Mock

import pytest

from app import v1_denial_native as n
from app.v1_denial_process import Refused


@pytest.fixture
def native(monkeypatch):
    monkeypatch.setattr(n, "image", Mock())
    s = n.Native("one", lambda: True)
    s.controls = Mock(return_value={"binding": "mock"})
    s.owner = n.Owner(222, 222, 901, "one")
    s.proc = Mock(pid=222)
    s.proc.poll.return_value = None
    s.channel = Mock()
    monkeypatch.setattr(n, "identity", Mock(return_value=s.owner))
    monkeypatch.setattr(n, "monotonic", lambda: 100.0)
    monkeypatch.setattr("app.v1_denial_process.monotonic", lambda: 100.0)
    monkeypatch.setattr(n, "listeners", Mock(return_value=[(222, 8, "127.0.0.1:8765")]))
    monkeypatch.setattr(n, "sockets", Mock(return_value={8: (8765, 0, 1)}))
    monkeypatch.setattr(n.os, "kill", Mock())
    return s


@pytest.mark.parametrize("change", ["birth", "pid", "group", "generation", "reaped", "late"])
def test_no_foreign_signal(native, change):
    from dataclasses import replace

    if change == "reaped":
        native.proc.poll.return_value = 1
    elif change != "late":
        n.identity.return_value = replace(native.owner, **{change: 99})
    with pytest.raises((ValueError, Refused)):
        native.terminate_group(native.owner, 100.0 if change == "late" else 140.0)
    n.os.kill.assert_not_called()


def test_listener_identity(native):
    assert native.observe(130.0).listeners == (n.ADDRESS,)
    n.sockets.return_value = {8: (8765, 0, 2)}
    with pytest.raises(ValueError):
        native.observe(130.0)


@pytest.mark.parametrize(
    "rows",
    [
        [(111, 8, "127.0.0.1:8765")],
        [(222, 8, "*:8765")],
        [(222, 8, "127.0.0.1:8765"), (223, 8, "[::]:8765")],
    ],
)
def test_wrong_sockets(native, rows):
    n.listeners.return_value = rows
    with pytest.raises(ValueError):
        native.observe(130.0)


def test_peer(native):
    native.observe(130.0)
    client = Mock()
    client.sock.getpeername.return_value = n.ADDRESS
    client.sock.getsockname.return_value = (n.HOST, 55555)
    n.sockets.return_value[9] = (8765, 55555, 2)
    native.peer(native.owner, client, 130.0)
    client.sock.getpeername.return_value = ("10.0.0.1", 8765)
    with pytest.raises(ValueError):
        native.peer(native.owner, client, 130.0)


def test_revocation_watch(native):
    native.active = lambda: False
    native.watch(120.0)
    native.channel.close.assert_called_once()


def test_lsof(monkeypatch):
    monkeypatch.setattr(n, "command", lambda *_: "p123\nf8\nn*:8765\np44\nf4\nn[::]:8765\n")
    assert n.listeners(140.0) == [(123, 8, "*:8765"), (44, 4, "[::]:8765")]


def test_busy_no_spawn(native, monkeypatch):
    native.proc = None
    monkeypatch.setattr(n.subprocess, "Popen", Mock())
    with pytest.raises(ValueError):
        native.spawn(n.create_denial_app(), *n.ADDRESS, 130.0)
    n.subprocess.Popen.assert_not_called()


@pytest.mark.parametrize("reason", ["rejected", "revoked", "recorder", "timeout", "parent"])
def test_blocked_handoff(native, monkeypatch, reason):
    parent = Mock()
    parent.recv.return_value = b"R"
    monkeypatch.setattr(n, "send", Mock())
    monkeypatch.setattr(n, "receive", Mock(return_value={"binding": "mock"}))
    monkeypatch.setattr(n, "validate", Mock())
    monkeypatch.setattr(n, "startup_fds", Mock())
    monkeypatch.setattr(n, "socket", Mock())
    n.sockets.return_value = {}
    native.persist = Mock()
    if reason == "rejected":
        n.validate.side_effect = ValueError
    if reason == "timeout":
        n.receive.side_effect = TimeoutError
    if reason == "parent":
        n.receive.side_effect = EOFError
    if reason == "revoked":
        native.active = Mock(side_effect=[True, False])
    if reason == "recorder":
        native.persist.side_effect = OSError
    with pytest.raises((ValueError, OSError, EOFError)):
        native.handshake(parent, native.owner, 130.0, 200.0)
    n.socket.send_fds.assert_not_called()
    n.socket.socket.assert_not_called()


def test_confined_argv(native, monkeypatch):
    from unittest.mock import MagicMock

    native.proc = None
    native.startup = 145.0
    native.profile = b"(deny default)\\n"
    native.persist = Mock()
    parent, endpoint = Mock(), MagicMock()
    n.listeners.return_value = []
    monkeypatch.setattr(n, "socket", Mock())
    n.socket.socketpair.return_value = (parent, endpoint)
    monkeypatch.setattr(n, "threading", Mock())
    monkeypatch.setattr(n, "subprocess", Mock())
    n.subprocess.Popen.return_value.pid = 222
    monkeypatch.setattr(native, "handshake", Mock(side_effect=ValueError))
    with pytest.raises(ValueError):
        native.spawn(n.create_denial_app(), *n.ADDRESS, 200.0)
    args, kwargs = n.subprocess.Popen.call_args
    assert args[0] == [
        "/usr/bin/sandbox-exec",
        "-p",
        native.profile.decode(),
        n.PYTHON,
        "-I",
        "-S",
        "-B",
        "-c",
        n.BOOT,
    ]
    assert kwargs["env"] == {} and kwargs["cwd"] == n.ROOT and kwargs["close_fds"]
    assert kwargs["stdin"] == endpoint.fileno.return_value
    parent.close.assert_called_once()
    native.proc.wait.assert_called_once()
    n.socket.send_fds.assert_not_called()


def test_commit_before_bind(native, monkeypatch):
    from unittest.mock import MagicMock

    sequence = []
    parent = Mock()
    parent.recv.side_effect = [b"R", b"OK"]
    for name in ("send", "receive", "validate", "startup_fds"):
        monkeypatch.setattr(n, name, Mock())
    monkeypatch.setattr(n, "socket", MagicMock())
    n.sockets.return_value = {}
    n.listeners.return_value = []
    native.persist = lambda proof: sequence.append("proof")
    listener = n.socket.socket.return_value.__enter__.return_value
    listener.bind.side_effect = lambda addr: sequence.append(addr)
    listener.getsockname.return_value = n.ADDRESS
    listener.getsockopt.return_value = 0
    native.controls = lambda phase, end: sequence.append(phase) or {}
    n.receive.return_value = {"binding": "mock"}
    n.send.side_effect = lambda *_: sequence.append("challenge")
    n.socket.send_fds.side_effect = lambda *_: sequence.append("transfer") or 32
    native.handshake(parent, native.owner, 130.0, 200.0)
    assert sequence == ["before", "challenge", "after", "proof", n.ADDRESS, "transfer"]
    n.socket.send_fds.assert_called_once()


@pytest.mark.parametrize("reason", ["missing", "busy", "late", "after", "marker", "cancelled"])
def test_gate_failures(native, monkeypatch, reason):
    parent = Mock()
    parent.recv.return_value = b"" if reason == "marker" else b"R"
    for name in ("send", "receive", "validate", "startup_fds", "socket"):
        monkeypatch.setattr(n, name, Mock())
    n.sockets.return_value = {}
    native.persist = Mock()
    if reason == "missing":
        native.controls = None
    if reason == "busy":
        native.controls.side_effect = ValueError
    if reason == "after":
        native.controls.side_effect = [{}, ValueError]
    if reason == "cancelled":
        native.active = lambda: False
    with pytest.raises((ValueError, Refused)):
        native.handshake(parent, native.owner, 100.0 if reason == "late" else 130.0, 200.0)
    assert n.send.call_count == int(reason == "after")
    native.persist.assert_not_called()
    n.socket.send_fds.assert_not_called()


_WITNESS = b"101 9 10\n"
_PS = ("/bin/ps", "-axo", "pid=,ppid=,pgid=")


@pytest.fixture
def closure(native, monkeypatch):
    native.proc.poll.return_value = native.proc.returncode = 0
    controller = Mock(kill=n.os.kill)
    controller.getpid.return_value = 101
    controller.getppid.return_value = 9
    controller.getpgrp.return_value = 10
    monkeypatch.setattr(n, "os", controller)
    run = Mock(return_value=Mock(stdout=_WITNESS, stderr=b""))
    monkeypatch.setattr(n, "subprocess", Mock(wraps=n.subprocess, run=run, DEVNULL=-3))
    n.listeners.return_value = []
    yield run
    controller.kill.assert_not_called()


@pytest.mark.parametrize(
    ("code", "table"),
    [
        (0, _WITNESS + b"1222 9 10\n"),
        (2, b"0 0 0\n\t101  9\t10 \n102 101 10\n"),
        (-n.signal.SIGKILL, b"1 0 1\n2147483647 1 1\n" + _WITNESS),
    ],
)
def test_closure_witness(native, closure, code, table):
    native.proc.poll.return_value = native.proc.returncode = code

    def capture(*args, **kwargs):
        native.channel.close.assert_called_once()
        return Mock(stdout=table, stderr=b"")

    closure.side_effect = capture
    assert native.closed(100.5) is True
    closure.assert_called_once_with(
        _PS, timeout=0.5, check=True, env={}, stdin=-3, capture_output=True, text=False
    )
    n.listeners.assert_called_once_with(100.5)
    for read in (n.os.getpid, n.os.getppid, n.os.getpgrp):
        assert read.call_count == 2


@pytest.mark.parametrize(
    "table",
    [
        b"",
        b"   \t",
        b" \t\n",
        b"\n" + _WITNESS,
        _WITNESS + b"\n",
        _WITNESS.rstrip(),
        _WITNESS.replace(b"\n", b"\r\n"),
        _WITNESS + b"4 5\r6\n",
        _WITNESS + b"4 5",
        _WITNESS + b"4 5\n",
        _WITNESS + b"4 5 6 7\n",
        b"PID PPID PGID\n" + _WITNESS,
        _WITNESS + b"4 5 6x\n",
        _WITNESS + b"4 +5 6\n",
        _WITNESS + b"4 5 -6\n",
        _WITNESS + b"4 5 \xd9\xa6\n",
        _WITNESS + b"4 5 6\x00\n",
        _WITNESS + b"4 5 2147483648\n",
        _WITNESS + b"4 5 00000000001\n",
        _WITNESS + b"4\v5 6\n",
        b"1 0 1\n",
        b"101 8 10\n",
        b"101 9 11\n",
        _WITNESS * 2,
        _WITNESS + b"4 5 6\n04 5 6\n",
        _WITNESS + b"222 101 222\n",
        _WITNESS + b"223 222 44\n",
        _WITNESS + b"224 1 222\n",
        _WITNESS + b"0222 77 88\n",
    ],
)
def test_closure_rejects_bad_evidence(native, closure, table):
    closure.return_value.stdout = table
    with pytest.raises(ValueError):
        native.closed(120.0)
    closure.assert_called_once()
    n.listeners.assert_not_called()


def test_closure_size_limits(native, closure):
    row = _WITNESS[:-1].ljust(128) + b"\n"
    closure.return_value.stdout = row
    assert native.closed(130.0)
    closure.return_value.stdout = b" " + row
    with pytest.raises(ValueError):
        native.closed(130.0)
    table = b"".join(f"{pid} 1 1".ljust(124).encode() + b"\n" for pid in range(1000, 32999))
    table += _WITNESS[:-1].ljust(124) + b"\n"
    assert len(table) == 4_000_000
    closure.return_value.stdout = table
    assert native.closed(130.0)
    closure.return_value.stdout = b" " + table
    with pytest.raises(ValueError):
        native.closed(130.0)


@pytest.mark.parametrize("name", ["getpid", "getppid", "getpgrp"])
def test_closure_unstable_witness(native, closure, name):
    read = getattr(n.os, name)
    read.side_effect = [read.return_value, 99]
    with pytest.raises(ValueError):
        native.closed(130.0)
    n.listeners.assert_not_called()


@pytest.mark.parametrize(
    "error",
    [n.subprocess.CalledProcessError(1, _PS), n.subprocess.TimeoutExpired(_PS, 1)],
)
def test_closure_command_failure(native, closure, error):
    closure.side_effect = error
    with pytest.raises(type(error)):
        native.closed(130.0)
    closure.assert_called_once()
    n.listeners.assert_not_called()


def test_closure_stderr(native, closure):
    closure.return_value.stderr = b"warning"
    with pytest.raises(ValueError):
        native.closed(130.0)
    n.listeners.assert_not_called()


@pytest.mark.parametrize("when", ["before", "parsing", "listener"])
def test_closure_expiry(native, closure, monkeypatch, when):
    times = {"before": [101], "parsing": [100, 101], "listener": [100, 100, 101]}
    monkeypatch.setattr("app.v1_denial_process.monotonic", Mock(side_effect=times[when]))
    with pytest.raises(Refused):
        native.closed(101.0)
    assert closure.call_count == int(when != "before")
    assert n.listeners.call_count == int(when == "listener")


def test_closure_no_handle(native, closure):
    native.proc = None
    assert native.closed(110.0)
    closure.assert_not_called()
    n.listeners.assert_called_once_with(110.0)


def test_closure_before_reap(native, closure):
    native.proc.poll.return_value = None
    assert native.closed(110.0) is False
    native.channel.close.assert_not_called()
    n.listeners.assert_not_called()
    closure.assert_not_called()


def test_closure_reap_errors(native, closure):
    native.proc.returncode = 1
    with pytest.raises(ValueError):
        native.closed(110.0)
    native.proc.returncode = 0
    native.channel.close.side_effect = OSError
    with pytest.raises(OSError):
        native.closed(110.0)
    closure.assert_not_called()


def test_closure_listener_required(native, closure):
    n.listeners.return_value = [(333, 7, "127.0.0.1:8765")]
    assert native.closed(130.0) is False
    n.listeners.side_effect = OSError
    with pytest.raises(OSError):
        native.closed(130.0)


@pytest.mark.parametrize("args", [_PS, ("/usr/sbin/lsof", "-nP", "-iTCP", "-sTCP:LISTEN", "-Fpfn")])
def test_nonclosure_command_text(closure, args):
    closure.return_value.stdout = "unchanged\n"
    assert n.command(110.0, *args) == "unchanged\n"
    assert closure.call_args.kwargs["text"] is True


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "p1\n",
        "p1\nf2\n",
        "p1\nf2\nn*:7777\np2\n",
        "p1\nf2\nn*:7777",
        "p1\nf2\nn*:0\n",
        "p1\nf2\nnxx:7777\n",
        "p1\nf2\nn*:7777\nf3\n",
    ],
)
def test_b7_native_lsof_incomplete(monkeypatch, raw):
    monkeypatch.setattr(n, "command", lambda *_: raw)
    with pytest.raises(ValueError):
        n.listeners(100.0)
