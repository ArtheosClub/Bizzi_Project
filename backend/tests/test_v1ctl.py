from dataclasses import replace
from unittest.mock import Mock

import pytest

from app import v1_denial_process as proc
from app import v1ctl as ctl


@pytest.fixture
def rig(monkeypatch):
    clock = Mock(return_value=100.0)
    monkeypatch.setattr(ctl, "monotonic", clock)
    monkeypatch.setattr(proc, "monotonic", clock)
    owner = proc.Owner(42, 42, 11, "generation")
    state = proc.Observation(owner, ((proc.HOST, proc.PORT),), proc.SURFACE, 0)
    supervisor = Mock()
    supervisor.registered.return_value = owner
    supervisor.observe.return_value = state
    supervisor.closed.return_value = True

    def spawn(app, host, port, deadline):
        assert app.routes == proc.SURFACE
        assert (host, port, deadline) == ("127.0.0.1", 8765, 220.0)
        supervisor.closed.return_value = False

    def close(*args):
        supervisor.closed.return_value = True

    supervisor.spawn.side_effect = spawn
    supervisor.drain.side_effect = close
    supervisor.terminate_group.side_effect = close
    auth = Mock()
    auth.inspect.side_effect = lambda verb: ctl.Seal(
        "generation", verb, 300.0, **{k: True for k in list(ctl.Seal.__dataclass_fields__)[3:]}
    )
    auth.supervisor.return_value = supervisor
    auth.consume_attempt.return_value = True
    auth.active.return_value = True
    auth.record.return_value = True
    http = Mock()
    monkeypatch.setattr(proc, "HTTPConnection", http)
    client = http.return_value

    def request(method, path, headers):
        assert method == "GET"
        response = client.getresponse.return_value
        response.status = 200 if path == "/health" else 401
        response.read.return_value = proc.HEALTH if path == "/health" else b""

    client.request.side_effect = request
    return auth, supervisor, client, clock


def test_default_refusal_and_no_live_mode(rig):
    auth, supervisor, _, _ = rig
    for verb in ctl.VERBS:
        assert ctl._execute((verb,), None) == 2
    for args in ((), ("start",), ("bootstrap-once",), ("health", "host"), ("owner-smoke",)):
        assert ctl._execute(args, auth) == 2
    auth.inspect.assert_not_called()
    supervisor.spawn.assert_not_called()


def test_single_denial_attempt(rig):
    auth, supervisor, client, _ = rig
    assert ctl._execute(("preflight",), auth) == 0
    auth.consume_attempt.assert_not_called()
    supervisor.spawn.assert_not_called()
    assert ctl._execute(("deny-check",), auth) == 0
    assert client.request.call_count == client.close.call_count == 3
    supervisor.deny.assert_called_once()
    supervisor.drain.assert_called_once()
    supervisor.terminate_group.assert_not_called()
    auth.consume_attempt.return_value = False
    assert ctl._execute(("deny-check",), auth) == 2
    supervisor.spawn.assert_called_once()


@pytest.mark.parametrize("field", list(ctl.Seal.__dataclass_fields__)[3:])
def test_missing_proof(rig, field):
    auth, supervisor, _, _ = rig
    original = auth.inspect.side_effect
    auth.inspect.side_effect = lambda verb: replace(original(verb), **{field: False})
    assert ctl._execute(("deny-check",), auth) == 2
    supervisor.spawn.assert_not_called()
    auth.consume_attempt.assert_not_called()


@pytest.mark.parametrize("change", [
    {"sessions": 1}, {"listeners": (("0.0.0.0", 8765),)},
    {"routes": proc.SURFACE + (("GET", "/docs"),)},
])
def test_bad_launch_still_closes(rig, change):
    auth, supervisor, _, _ = rig
    supervisor.observe.return_value = replace(supervisor.observe.return_value, **change)
    assert ctl._execute(("deny-check",), auth) == 2
    supervisor.terminate_group.assert_called_once()
    auth.record.assert_called_once_with("deny-check", "UNKNOWN", 0)


def test_reused_pid_never_signalled(rig):
    auth, supervisor, _, _ = rig
    supervisor.closed.return_value = False
    owner = replace(supervisor.registered.return_value, birth=12)
    supervisor.observe.return_value = replace(supervisor.observe.return_value, owner=owner)
    assert ctl._execute(("fast-stop",), auth) == 2
    supervisor.deny.assert_not_called()
    supervisor.terminate_group.assert_not_called()


def test_revoked_after_health(rig):
    auth, supervisor, client, _ = rig
    auth.active.side_effect = [True, False]
    assert ctl._execute(("deny-check",), auth) == 2
    assert client.request.call_count == 1
    supervisor.terminate_group.assert_called_once()


def test_drain_timeout_rechecks_emergency_authority(rig):
    auth, supervisor, _, _ = rig
    supervisor.drain.side_effect = TimeoutError
    assert ctl._execute(("deny-check",), auth) == 2
    assert auth.inspect.call_args.args == ("fast-stop",)
    supervisor.terminate_group.assert_called_once()


def test_failed_cleanup_unknown(rig):
    auth, supervisor, client, _ = rig
    client.request.side_effect = TimeoutError
    supervisor.terminate_group.side_effect = None
    assert ctl._execute(("deny-check",), auth) == 2
    supervisor.terminate_group.assert_called_once()
    assert supervisor.closed.return_value is False


def test_grant_expiry_and_shutdown_reserve(rig):
    auth, supervisor, client, clock = rig
    clock.return_value = 301.0
    assert ctl._execute(("preflight",), auth) == 2
    clock.return_value = 100.0
    client.request.side_effect = lambda *a, **kw: setattr(clock, "return_value", 221.0)
    assert ctl._execute(("deny-check",), auth) == 2
    supervisor.terminate_group.assert_called_once_with(supervisor.registered.return_value, 280.0)


def test_health_and_independent_shutdown(rig):
    auth, supervisor, client, _ = rig
    supervisor.closed.return_value = False
    assert ctl._execute(("health",), auth) == 0
    client.request.side_effect = None
    client.getresponse.return_value.status = 302
    assert ctl._execute(("health",), auth) == 2
    assert ctl._execute(("stop",), auth) == 0
    assert ctl._execute(("fast-stop",), auth) == 0
    supervisor.deny.assert_called_once()
    auth.record.return_value = False
    assert ctl._execute(("preflight",), auth) == 2
