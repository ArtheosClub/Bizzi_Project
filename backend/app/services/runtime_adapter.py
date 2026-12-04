"""Data-only WP26 adapter contract for the bounded synthetic venue."""

from collections.abc import Mapping
from dataclasses import dataclass

ADAPTER_CONTRACT = "bizzi-adapter/1"
ADAPTER_INPUT_KEYS = (
    "phase",
    "type",
    "problem_statement",
    "business_area",
    "urgency",
    "desired_outcome",
    "known_constraints",
    "approval_required",
)
REFERENCE_KEYS = frozenset({"task_id", "package_id", "session_id"})


def adapter_input(envelope: Mapping[str, object]) -> dict[str, str | bool]:
    detached: dict[str, str | bool] = {}
    for key in ADAPTER_INPUT_KEYS:
        if key in envelope:
            value = envelope[key]
            if not isinstance(value, (str, bool)):
                raise ValueError("invalid adapter input value")
            detached[key] = value
    return detached


@dataclass(frozen=True, slots=True)
class AdapterReply:
    observed_identity: tuple[str, str, str, str] | None
    output: Mapping[str, object]


class AdapterFailure(Exception):
    """Technical failure explicitly reported by the bounded adapter."""


def check_reply(reply: object) -> AdapterReply | None:
    if not isinstance(reply, AdapterReply):
        return None
    if not isinstance(reply.output, dict) or any(not isinstance(key, str) for key in reply.output):
        return None
    identity = reply.observed_identity
    if identity is not None and (
        not isinstance(identity, tuple)
        or len(identity) != 4
        or any(not isinstance(field, str) or not field for field in identity)
    ):
        return None
    return reply
