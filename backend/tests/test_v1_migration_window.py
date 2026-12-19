from concurrent.futures import ThreadPoolExecutor
from threading import Lock
from types import SimpleNamespace
from unittest.mock import Mock, call

import pytest

from app import v1_migration_window as window


@pytest.fixture
def scenario(monkeypatch):
    monkeypatch.setattr(window.time, "time", lambda: 1000)
    monkeypatch.setattr(window.time, "monotonic", lambda: 10)
    lock = Lock()
    claimed = False

    def consume_claim(_pid, attempt_id):
        nonlocal claimed
        with lock:
            if claimed or attempt_id != "one":
                return False
            claimed = True
            return True

    attempt = SimpleNamespace(
        slot_start=999, slot_end=1300, t0=1000, monotonic_t0=10, expiry=1240,
        role="bizzi_v1_migrate", attempt_id="one", still_authorized=lambda: True,
        consume_claim=consume_claim,
    )
    controller = Mock()
    controller.preflight.return_value = True
    controller.verify_open.return_value = True
    controller.open.return_value = True
    controller.verify_closed.return_value = True
    controller.cancel_and_reap.return_value = False
    controller.dispatch.return_value = SimpleNamespace(
        terminal=True, connection_closed=True, worker=window._WorkerOutcome(
            "COMMITTED_VERIFIED", "one", 22, True, True,
        ),
    )
    return attempt, controller


def test_exact_order_and_no_retry(scenario):
    attempt, controller = scenario
    role = "bizzi_v1_migrate"
    result = window.run_window_once(attempt, controller)
    assert result.status == "COMMITTED_VERIFIED"
    assert result.worker is controller.dispatch.return_value.worker
    assert result.terminal and result.catalogue_closed
    assert window.run_window_once(attempt, controller).status == "REFUSED"
    assert controller.mock_calls == [
        call.preflight(role, 235), call.open(role, 1240, 235),
        call.verify_open(role, 1240, 235), call.dispatch(235),
        call.close(role, 295), call.verify_closed(role, 295),
    ]


@pytest.mark.parametrize("stage", ["open", "verify_open", "dispatch"])
def test_uncertainty_attempts_close_once(scenario, stage):
    attempt, controller = scenario
    getattr(controller, stage).side_effect = TimeoutError()
    assert window.run_window_once(attempt, controller).status == "UNKNOWN"
    controller.close.assert_called_once()
    controller.verify_closed.assert_called_once()
    assert controller.fast_stop.call_count == (stage == "dispatch")


@pytest.mark.parametrize("status", ["ROLLED_BACK", "UNKNOWN"])
def test_preserves_worker_outcome_after_closed_catalogue(scenario, status):
    attempt, controller = scenario
    controller.dispatch.return_value.worker = window._WorkerOutcome(status, "one")
    assert window.run_window_once(attempt, controller).status == status


@pytest.mark.parametrize("stage", ["close", "verify_closed"])
def test_close_always_proved_independently(scenario, stage):
    attempt, controller = scenario
    getattr(controller, stage).side_effect = TimeoutError()
    expect = "UNKNOWN" if stage == "verify_closed" else "COMMITTED_VERIFIED"
    assert window.run_window_once(attempt, controller).status == expect
    controller.close.assert_called_once()
    controller.verify_closed.assert_called_once()


@pytest.mark.parametrize("field,value", [
    ("slot_start", 1001), ("expiry", 1241), ("slot_end", 1299),
    ("role", "bizzi_v1_dba"), ("monotonic_t0", -100),
])
def test_pre_open_refusals_do_not_claim(scenario, field, value):
    attempt, controller = scenario
    setattr(attempt, field, value)
    original_consume = attempt.consume_claim
    attempt.consume_claim = Mock(wraps=original_consume)
    assert window.run_window_once(attempt, controller).status == "REFUSED"
    attempt.consume_claim.assert_not_called()
    assert not controller.mock_calls


@pytest.mark.parametrize("fault", ["wrong-attempt", "bare-string", "live", "late"])
def test_dispatched_proof_must_be_exact(scenario, monkeypatch, fault):
    attempt, controller = scenario
    observation = controller.dispatch.return_value
    if fault == "wrong-attempt":
        observation.worker = observation.worker._replace(attempt_id="other")
    elif fault == "bare-string":
        observation.worker = "COMMITTED_VERIFIED"
    elif fault == "live":
        observation.terminal = False
    else:
        def expired(_deadline):
            monkeypatch.setattr(window.time, "monotonic", lambda: 236)
            return observation

        controller.dispatch.side_effect = expired
    result = window.run_window_once(attempt, controller)
    assert result.status == "UNKNOWN" and result.worker is None
    controller.close.assert_called_once()
    assert controller.cancel_and_reap.call_count == (fault == "live")


def test_concurrent_claim_has_one_owner(scenario):
    attempt, controller = scenario
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: window.run_window_once(attempt, controller), range(2)))
    assert sorted(result.status for result in results) == ["COMMITTED_VERIFIED", "REFUSED"]
    controller.open.assert_called_once()
    controller.close.assert_called_once()
