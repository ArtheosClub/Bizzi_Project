from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import Mock, call

import pytest

from app import v1_migration_window as window


@pytest.fixture
def scenario(tmp_path, monkeypatch):
    monkeypatch.setattr(window.time, "time", lambda: 1000)
    attempt = SimpleNamespace(
        slot_start=999, slot_end=1300, expiry=1290, cleanup_seconds=60,
        output_path=tmp_path / "attempt", still_authorized=lambda: True,
    )
    controller = Mock()
    controller.preflight.return_value = True
    controller.verify_open.return_value = True
    controller.open.return_value = True
    controller.verify_closed.return_value = True
    controller.dispatch.return_value = SimpleNamespace(
        terminal=True, connection_closed=True, outcome="COMMITTED_VERIFIED",
    )
    return attempt, controller


def test_exact_order_and_no_retry(scenario):
    attempt, controller = scenario
    role = "bizzi_v1_migrate"
    assert window.run_window_once(attempt, controller) == "COMMITTED_VERIFIED"
    assert window.run_window_once(attempt, controller) == "REFUSED"
    assert controller.mock_calls == [
        call.preflight(role, 1230), call.open(role, 1290, 1230),
        call.verify_open(role, 1290, 1230), call.dispatch(1230),
        call.close(role, 1275), call.verify_closed(role, 1275),
    ]


@pytest.mark.parametrize("stage", ["open", "verify_open", "dispatch"])
def test_uncertainty_attempts_close_once(scenario, stage):
    attempt, controller = scenario
    getattr(controller, stage).side_effect = TimeoutError()
    assert window.run_window_once(attempt, controller) == "UNKNOWN"
    controller.close.assert_called_once()
    controller.verify_closed.assert_called_once()
    assert controller.fast_stop.call_count == (stage == "dispatch")


@pytest.mark.parametrize("outcome", ["ROLLED_BACK", "UNKNOWN"])
def test_preserves_worker_outcome_after_closed_catalogue(scenario, outcome):
    attempt, controller = scenario
    controller.dispatch.return_value.outcome = outcome
    assert window.run_window_once(attempt, controller) == outcome


@pytest.mark.parametrize("stage", ["close", "verify_closed"])
def test_close_always_proved_independently(scenario, stage):
    attempt, controller = scenario
    getattr(controller, stage).side_effect = TimeoutError()
    expected = "UNKNOWN" if stage == "verify_closed" else "COMMITTED_VERIFIED"
    assert window.run_window_once(attempt, controller) == expected
    controller.close.assert_called_once()
    controller.verify_closed.assert_called_once()


@pytest.mark.parametrize("field,value", [
    ("slot_start", 1001), ("expiry", 1060), ("expiry", 1601), ("cleanup_seconds", 59),
])
def test_pre_open_refusals_do_not_claim(scenario, field, value):
    attempt, controller = scenario
    setattr(attempt, field, value)
    assert window.run_window_once(attempt, controller) == "REFUSED"
    assert not attempt.output_path.exists()
    assert not controller.mock_calls


def test_concurrent_claim_has_one_owner(scenario):
    attempt, controller = scenario
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: window.run_window_once(attempt, controller), range(2)))
    assert sorted(results) == ["COMMITTED_VERIFIED", "REFUSED"]
    controller.open.assert_called_once()
    controller.close.assert_called_once()
