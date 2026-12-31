from unittest.mock import Mock

import pytest

from app import v1_denial_native as n
from app.v1_denial_process import Refused


@pytest.fixture
def native(monkeypatch):
    s = n.Native("one", lambda: True)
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
