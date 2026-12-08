"""Fake Responses and real synthetic-ledger evidence for the offline slice."""

import json
import socket
from copy import deepcopy
from hashlib import sha256
from unittest.mock import Mock

import pytest
from sqlalchemy import select

from app.models import AuditRecord, Event, Result, RuntimeOutputHandoff
from app.services.openai_adapter import MAX_RESPONSE_BYTES, respond
from app.services.openai_request import INSTRUCTIONS, MAX_CONTENT_BYTES, serialize_request
from app.services.runtime_adapter import AdapterFailure, check_reply
from app.services.spend_ledger_service import change, reserve
from tests.test_spend_ledger_persistence import (
    FEB,
    JAN,
    _call,
    _feb,
    _jan,
    _parallel,
    _reserve,
    _totals,
    attempts,  # noqa: F401
    scenario,  # noqa: F401
)

ROUTE = ("openai_responses", "fixture-provider", "fixture-model")
SNAPSHOT = "gpt-5.4-mini-2026-03-17"
EXPECTED = (*ROUTE, SNAPSHOT)
# Fixture owned by this test, sourced exclusively from its literal synthetic input.
INPUT = {"problem_statement": 'Сценарий "A"', "phase": "active", "approval_required": False}
GOLDEN = (
    r'{"input":"{\"approval_required\":false,\"phase\":\"active\",'
    r'\"problem_statement\":\"Сценарий \\\"A\\\"\"}",'
    '"instructions":"Return one JSON object conforming to the Bizzi adapter output contract.",'
    '"max_output_tokens":16000,"model":"gpt-5.4-mini-2026-03-17",'
    '"service_tier":"default","store":false}'
).encode()
GOLDEN_SHA256 = "176585d3278cb55a7b6d03964bf278fb643ce2399400d71aeff7ca018ad7df6b"
# This assumption exercises the ledger locally. It is not a billed-input guarantee.
FIXTURE_BOUND = (17_000 * 75 + 16_000 * 450) // 100
RESPONSE = {
    "object": "response",
    "id": "resp_synthetic",
    "status": "completed",
    "service_tier": "default",
    "model": SNAPSHOT,
    "output": [
        {"type": "reasoning", "summary": [{"text": "reasoning-sentinel"}]},
        {"type": "message", "role": "assistant", "status": "completed",
         "content": [{"type": "output_text", "text": '{"finding":"fixture"}'}]},
    ],
    "usage": {"input_tokens": 123, "output_tokens": 45},
}


def _transport(reply=RESPONSE, status=200):
    return Mock(return_value=(status, json.dumps(reply).encode()))


def _respond(transport, detached=INPUT):
    return respond(detached, transport=transport, fixture_route=ROUTE, expected=EXPECTED)


@pytest.fixture
def no_network(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("offline adapter attempted socket or DNS access")

    monkeypatch.setattr(socket, "socket", forbidden)
    monkeypatch.setattr(socket, "getaddrinfo", forbidden)
    monkeypatch.setattr(socket, "gethostbyname", forbidden)


def test_pinned_utf8_request_and_digest():
    request = serialize_request(INPUT)
    assert request.body == GOLDEN
    assert request.sha256 == sha256(GOLDEN).hexdigest() == GOLDEN_SHA256
    assert request == serialize_request(dict(reversed(list(INPUT.items()))))
    assert json.loads(json.loads(request.body)["input"]) == INPUT


@pytest.mark.parametrize("suffix", ["é", '"', "\\"])
def test_utf8_boundary_uses_inner_json_bytes(suffix, no_network):
    remaining = MAX_CONTENT_BYTES - len(INSTRUCTIONS.encode()) - len(b'{"problem_statement":""}')
    # All three suffixes consume two bytes in the inner serialized value.
    exact = {"problem_statement": "x" * (remaining - 2) + suffix}
    assert serialize_request(exact).body
    transport = _transport()
    with pytest.raises(ValueError, match="byte limit"):
        _respond(transport, {"problem_statement": exact["problem_statement"] + "x"})
    transport.assert_not_called()


@pytest.mark.parametrize("bad", [
    {"authorization": "header-sentinel"},
    {"approval_required": "true"},
    {"problem_statement": True},
    {"problem_statement": "\ud800"},
])
def test_bad_input_never_reaches_transport(bad, no_network):
    transport = _transport()
    with pytest.raises(ValueError, match="Invalid detached"):
        _respond(transport, bad)
    transport.assert_not_called()


def test_completed_response_only_uses_the_injected_fake(no_network):
    transport = _transport()
    got = _respond(transport)
    transport.assert_called_once_with(method="POST", path="/v1/responses", body=GOLDEN)
    assert got.identity == "matching" and check_reply(got.reply) == got.reply
    assert got.reply.observed_identity == EXPECTED
    assert got.reply.output == {"finding": "fixture"}
    assert (got.response_id, got.input_tokens, got.output_tokens) == ("resp_synthetic", 123, 45)
    assert "reasoning-sentinel" not in repr(got)


@pytest.mark.parametrize("model, identity", [
    (None, "unobserved"), ("", "unobserved"), ("gpt-5.4-mini", "reported_mismatch"),
    ("gpt-5.4-mini-2026-03-18", "reported_mismatch"),
])
def test_observed_snapshot_is_not_copied_from_the_request(model, identity, no_network):
    response = deepcopy(RESPONSE)
    if model is None:
        del response["model"]
    else:
        response["model"] = model
    got = _respond(_transport(response))
    assert got.identity == identity and got.reply.output == {}
    assert got.reply.observed_identity == ((*ROUTE, model) if identity == "reported_mismatch"
                                           else None)
    assert got.input_tokens is None and got.output_tokens is None


def test_unpinned_route_refuses_before_send(no_network):
    transport = _transport()
    with pytest.raises(AdapterFailure, match="route selector"):
        respond(INPUT, transport=transport, fixture_route=ROUTE,
                expected=("openai_responses", "other", "fixture-model", SNAPSHOT))
    transport.assert_not_called()


@pytest.mark.parametrize("field, bad", [
    ("error", {"message": "fixture"}), ("incomplete_details", {"reason": "max_output_tokens"}),
    ("object", "different"), ("status", "incomplete"), ("status", "in_progress"),
    ("service_tier", None),
    ("service_tier", "priority"), ("usage", None), ("usage", {"input_tokens": 1}),
    ("usage", {"input_tokens": True, "output_tokens": 1}),
    ("usage", {"input_tokens": -1, "output_tokens": 1}),
    ("usage", {"input_tokens": 17_001, "output_tokens": 1}),
    ("usage", {"input_tokens": 17_000, "output_tokens": 16_001}),
    ("id", "header-sentinel\n"),
])
def test_incomplete_or_unattributable_metadata_refuses(field, bad, no_network):
    transport = _transport(RESPONSE | {field: bad})
    with pytest.raises(AdapterFailure, match="Invalid offline Responses reply"):
        _respond(transport)
    assert transport.call_count == 1


@pytest.mark.parametrize("case", ["refusal", "tool", "multi_text", "multi_message", "output_status",
                                  "non_json", "duplicate", "reference", "infinite"])
def test_nonclosing_output_never_yields_a_reply(case, no_network):
    response = deepcopy(RESPONSE)
    assistant = response["output"][-1]
    part = assistant["content"][0]
    if case == "refusal":
        part["type"] = "refusal"
    elif case == "tool":
        response["output"].append({"type": "function_call"})
    elif case == "multi_text":
        assistant["content"].append(part.copy())
    elif case == "multi_message":
        response["output"].append(assistant.copy())
    elif case == "output_status":
        assistant["status"] = "incomplete"
    else:
        part["text"] = {
            "non_json": "unparsed-sentinel",
            "duplicate": '{"x":1,"x":2}',
            "reference": '{"session_id":"fixture"}',
            "infinite": '{"number":1e309}',
        }[case]
    with pytest.raises(AdapterFailure, match="Invalid offline Responses reply"):
        _respond(_transport(response))


@pytest.mark.parametrize("raw", [
    b"invalid-unparsed-sentinel", b"\xff", b'{"a":1,"a":2}', b'{"a":NaN}',
    b"x" * (MAX_RESPONSE_BYTES + 1),
])
def test_bad_wire_payload_is_bounded_and_sanitized(raw, no_network, caplog):
    with pytest.raises(AdapterFailure) as caught:
        _respond(Mock(return_value=(200, raw)))
    assert str(caught.value) == "Invalid offline Responses reply"
    assert "unparsed-sentinel" not in caplog.text


@pytest.mark.parametrize("status", [302, 400, 429, 500, 503])
def test_http_failure_does_not_retry(status, no_network, caplog):
    transport = _transport({"error": "header-sentinel"}, status)
    with pytest.raises(AdapterFailure, match="Invalid offline Responses reply"):
        _respond(transport)
    assert transport.call_count == 1 and not caplog.records


def test_transport_exception_is_one_send_and_only_sanitized_error(no_network, caplog):
    transport = Mock(side_effect=TimeoutError("fixture-key-sentinel fixture-body-sentinel"))
    with pytest.raises(AdapterFailure, match="Offline transport failed") as caught:
        _respond(transport)
    assert caught.value.__suppress_context__
    assert "sentinel" not in str(caught.value) and not caplog.records
    assert transport.call_count == 1


class SimulatedCrash(RuntimeError):
    """Stop the test harness at a named transaction or transport boundary."""


def _stop_at(point):
    def checkpoint(stage):
        if stage == point:
            raise SimulatedCrash(stage)

    return checkpoint


def _attempt(attempt_set, transport, *, checkpoint=lambda _: None, detached=INPUT):
    """Test-only order. The pending marker is not a product dispatch fence."""
    serialize_request(detached)
    sessions, ws, first, _ = attempt_set
    with sessions.begin() as db:
        ticket = reserve(db, ws, first, FIXTURE_BOUND, clock=_jan)
        checkpoint("reserve_commit")
    if ticket.status != "reserved":
        return ticket.status
    checkpoint("after_reserve")
    with sessions.begin() as db:
        pending = change(db, ws, first, "mark_pending", clock=_jan)
        assert pending.adverse_pending
        checkpoint("pending_commit")
    checkpoint("after_fake_fence")
    result = _respond(transport, detached)
    checkpoint("after_reply")
    return result


def test_unknown_bound_and_bad_input_are_refused_before_reserve_or_send(attempts):  # noqa: F811
    sessions, _, _, _ = attempts
    transport = _transport()
    assert FIXTURE_BOUND == 84_750 < 100_000
    assert _reserve(attempts, bound=None).status == "unknown_bound"
    with pytest.raises(ValueError, match="byte limit"):
        _attempt(attempts, transport, detached={"problem_statement": "a" * 16_000})
    assert _totals(sessions) is None
    transport.assert_not_called()


def test_real_ledger_commits_before_single_fake_send_and_settles(attempts):  # noqa: F811
    sessions, ws, _, _ = attempts

    def persisted_effects():
        with sessions() as db:
            return [
                tuple(db.scalars(
                    select(model.id).where(model.workspace_id == ws).order_by(model.id)
                ))
                for model in (AuditRecord, Event, RuntimeOutputHandoff, Result)
            ]

    baseline = persisted_effects()

    def send(**kwargs):
        # Independent transaction after both writes. A concurrent reserve is blocked.
        found = _call(attempts, "inspect")
        assert (found.status, found.adverse_pending, found.month_utc) == ("reserved", True, JAN)
        assert _totals(sessions) == (100_000, 0, 0, None)
        second = _reserve(attempts, use_second=True, clock=_feb, bound=FIXTURE_BOUND)
        assert second.status == "frozen"
        return _transport()(**kwargs)

    transport = Mock(side_effect=send)
    assert _attempt(attempts, transport).identity == "matching"
    settled = _call(attempts, "settled", evidence_ref="fixture-charge", charged_micro_usd=1_000)
    assert (settled.status, settled.adverse_pending) == ("settled", False)
    assert _totals(sessions) == (0, 1_000, 0, None)
    assert _attempt(attempts, transport) == "replayed"
    transport.assert_called_once()
    assert persisted_effects() == baseline


def test_concurrent_replay_has_only_one_fake_send(attempts):  # noqa: F811
    transport = _transport()
    first, second = _parallel(
        lambda: _attempt(attempts, transport), lambda: _attempt(attempts, transport),
    )
    winner, = [value for value in (first, second) if value != "replayed"]
    assert winner.identity == "matching"
    transport.assert_called_once()


@pytest.mark.parametrize("point, reserved, pending, sends", [
    ("reserve_commit", False, False, 0),
    ("after_reserve", True, False, 0),
    ("pending_commit", True, False, 0),
    ("after_fake_fence", True, True, 0),
    ("after_reply", True, True, 1),
])
def test_crash_boundaries_keep_durable_state(attempts, point, reserved, pending, sends):  # noqa: F811
    sessions, _, _, _ = attempts
    transport = _transport()
    with pytest.raises(SimulatedCrash, match=point):
        _attempt(attempts, transport, checkpoint=_stop_at(point))
    current = _call(attempts, "inspect")
    assert current.adverse_pending is pending
    assert current.status == ("reserved" if reserved else "conflict")
    assert _totals(sessions) == ((100_000, 0, 0, None) if reserved else None)
    assert transport.call_count == sends
    if reserved:
        assert _attempt(attempts, transport) == "replayed"
        assert transport.call_count == sends
        assert _reserve(attempts, use_second=True, clock=_feb, bound=FIXTURE_BOUND).status == (
            "frozen" if pending else "reserved"
        )


def test_during_send_timeout_keeps_marked_reservation(attempts):  # noqa: F811
    transport = Mock(side_effect=TimeoutError("possibly sent"))
    with pytest.raises(AdapterFailure, match="Offline transport failed"):
        _attempt(attempts, transport)
    assert _call(attempts, "inspect").adverse_pending
    assert _call(attempts, "held", evidence_ref="uncertain").status == "conflict"
    assert _call(attempts, "no_charge", evidence_ref="unsupported", charged_micro_usd=0).status == (
        "conflict"
    )
    assert _attempt(attempts, transport) == "replayed"
    transport.assert_called_once()


@pytest.mark.parametrize("operation", ["held", "no_charge"])
def test_unmarked_reservation_terminal_evidence(attempts, operation):  # noqa: F811
    sessions, _, _, _ = attempts
    assert _reserve(attempts, bound=FIXTURE_BOUND).status == "reserved"
    evidence = {"charged_micro_usd": 0} if operation == "no_charge" else {}
    finished = _call(attempts, operation, evidence_ref="fixture-proof", **evidence)
    assert finished.status == operation
    assert _totals(sessions) == ((0 if operation == "no_charge" else 100_000), 0, 0, None)
    assert _reserve(attempts, clock=_feb, bound=FIXTURE_BOUND, original_month=JAN).month_utc == JAN
    assert _totals(sessions, FEB) is None


@pytest.mark.parametrize("committed", [True, False])
def test_finalize_unknown_outcome_preserves_fence_or_proven_overrun(attempts, committed):  # noqa: F811
    sessions, ws, first, _ = attempts
    transport = _transport()
    assert _attempt(attempts, transport).identity == "matching"
    with pytest.raises(SimulatedCrash, match="unknown outcome"), sessions() as db:
        result = change(db, ws, first, "settled", evidence_ref="fixture-overrun",
                        charged_micro_usd=110_000, clock=_jan)
        assert result.status == "overrun_frozen"
        if committed:
            db.commit()
        else:
            db.rollback()
        raise SimulatedCrash("unknown outcome")
    found = _call(attempts, "inspect")
    assert (found.status, found.adverse_pending) == (
        ("overrun_frozen", False) if committed else ("reserved", True)
    )
    assert _call(attempts, "held", evidence_ref="cannot-replace").status == "conflict"
    assert _reserve(attempts, use_second=True, clock=_feb, bound=FIXTURE_BOUND).status == "frozen"
    assert _totals(sessions, FEB) is None
    assert _totals(sessions) == (
        (0, 100_000, 10_000, "proven_overrun") if committed else (100_000, 0, 0, None)
    )
    transport.assert_called_once()
