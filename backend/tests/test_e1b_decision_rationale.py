"""Decision rationale is a read projection within existing lineage and scope."""

from uuid import UUID, uuid4

import pytest
from sqlalchemy import update

from app.models import Decision, ResultReview
from tests.test_b_journey_api import (
    TOKEN,
    _assert_code,
    _run,
    _snapshot,
    _view,
    foreign_task,  # noqa: F401
    journey,  # noqa: F401
)  # noqa: F401
from tests.test_slice1_runtime_start import scenario  # noqa: F401
from tests.test_slice2a_execution import executable  # noqa: F401
from tests.test_slice3b_decision import reviewed  # noqa: F401


@pytest.mark.parametrize(
    ("outcome", "supplied", "expected"),
    [
        ("approve", None, None),
        ("approve", "reviewed", "reviewed"),
        ("reject", "  cafe\u0301  ", "caf\xe9"),
        ("rework", "x", "x"),
        ("reject", "x" * 4000, "x" * 4000),
    ],
)
def test_decision_rationale_projected_after_lineage(journey, outcome, supplied, expected):  # noqa: F811
    client, task, fixture = journey
    start = _run(client, task)
    assert start.status_code == 200
    result_id = start.json()["result_id"]
    data = {"basis_result_id": result_id, "outcome": outcome}
    if supplied is not None:
        data["rationale"] = supplied
    accepted = client.post(
        f"/tasks/{task}/decisions", json=data, headers=TOKEN | {"Idempotency-Key": "e1b-rationale"}
    )
    assert accepted.status_code == 200, accepted.text
    assert set(accepted.json()) == {"decision_state", "decision_id", "recorded_phase"}
    baseline = _snapshot(fixture)
    detail = _view(client, task).json()
    assert set(detail) == {"task", "attempts", "decisions", "timeline"}
    (decision,) = detail["decisions"]
    assert set(decision) == {
        "id",
        "outcome",
        "basis_result_id",
        "decided_at",
        "task_outcome",
        "rationale",
    }
    assert decision["rationale"] == expected and decision["outcome"] == outcome
    assert decision["basis_result_id"] == result_id
    assert _snapshot(fixture) == baseline


@pytest.mark.parametrize("legacy", [" leading space", "non-NFC cafe\u0301"])
def test_uncanonical_stored_rationale_returns_null_without_repair(journey, foreign_task, legacy):  # noqa: F811
    client, task, fixture = journey
    _, sessions, _, _, _ = fixture
    result_id = _run(client, task).json()["result_id"]
    accepted = client.post(
        f"/tasks/{task}/decisions",
        headers=TOKEN | {"Idempotency-Key": "legacy"},
        json={"basis_result_id": result_id, "outcome": "reject", "rationale": "valid"},
    )
    assert accepted.status_code == 200, accepted.text
    decision_id = UUID(accepted.json()["decision_id"])
    with sessions.begin() as db:
        db.execute(update(Decision).where(Decision.id == decision_id).values(rationale=legacy))
    baseline = _snapshot(fixture)
    (decision,) = _view(client, task).json()["decisions"]
    assert decision["id"] == str(decision_id) and decision["rationale"] is None
    foreign = _view(client, foreign_task)
    _assert_code(foreign, 404, "not_found")
    assert foreign.json() == _view(client, uuid4()).json()
    assert _snapshot(fixture) == baseline
    with sessions.begin() as db:
        db.execute(
            update(ResultReview)
            .where(ResultReview.result_id == UUID(result_id))
            .values(result_content_sha256="f" * 64)
        )
    baseline = _snapshot(fixture)
    assert _view(client, task).json()["decisions"] == []
    assert _snapshot(fixture) == baseline
