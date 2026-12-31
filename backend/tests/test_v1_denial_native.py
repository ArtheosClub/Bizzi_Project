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
