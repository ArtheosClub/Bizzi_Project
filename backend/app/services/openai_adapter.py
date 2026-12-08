"""Offline Responses adapter. Its only transport is an explicitly supplied fake."""

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from math import isfinite
from typing import Literal, Protocol

from app.services.openai_request import MAX_OUTPUT_TOKENS, MODEL, TIER, serialize_request
from app.services.runtime_adapter import REFERENCE_KEYS, AdapterFailure, AdapterReply, check_reply

POST_PATH = "/v1/responses"
MAX_RESPONSE_BYTES = 1_048_576
MAX_INPUT_TOKENS = 17_000  # The D4 ceiling, not a local proof of billable input.
_SAFE_NAME = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,127}")
_SAFE_RESPONSE_ID = re.compile(r"resp_[a-zA-Z0-9_-]{1,123}")


class FakeTransport(Protocol):
    def __call__(self, *, method: str, path: str, body: bytes) -> tuple[int, bytes]: ...


@dataclass(frozen=True, slots=True)
class OfflineObservation:
    identity: Literal["matching", "unobserved", "reported_mismatch"]
    reply: AdapterReply
    response_id: str | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None


def _unique_pairs(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError
        result[key] = value
    return result


def _invalid_constant(_: str) -> object:
    raise ValueError


def _finite_float(value: str) -> float:
    number = float(value)
    if not isfinite(number):
        raise ValueError
    return number


def _object(raw: bytes | str) -> dict[str, object]:
    text = raw.decode("utf-8") if isinstance(raw, bytes) else raw
    obj = json.loads(
        text, object_pairs_hook=_unique_pairs,
        parse_constant=_invalid_constant, parse_float=_finite_float,
    )
    if not isinstance(obj, dict):
        raise ValueError
    return obj


def _output(items: object) -> dict[str, object]:
    if not isinstance(items, list):
        raise ValueError
    output = None
    for item in items:
        if not isinstance(item, dict):
            raise ValueError
        kind = item.get("type")
        if kind == "reasoning":
            continue
        if (
            output is not None or kind != "message"
            or item.get("role") != "assistant" or item.get("status") != "completed"
        ):
            raise ValueError
        parts = item.get("content")
        if not isinstance(parts, list) or len(parts) != 1:
            raise ValueError
        part = parts[0]
        if not isinstance(part, dict) or part.get("type") != "output_text":
            raise ValueError
        text = part.get("text")
        if not isinstance(text, str):
            raise ValueError
        output = _object(text)
        if REFERENCE_KEYS.intersection(output):
            raise ValueError
    if output is None:
        raise ValueError
    return output


def _usage(value: object, maximum: int) -> int:
    if type(value) is not int or not 0 <= value <= maximum:
        raise ValueError
    return value


def _parse_response(
    status: int,
    body: bytes,
    *,
    fixture_route: tuple[str, str, str],
    expected: tuple[str, str, str, str],
) -> OfflineObservation:
    """Report observed identity separately from acceptance of the output."""
    try:
        if status != 200 or not isinstance(body, bytes) or len(body) > MAX_RESPONSE_BYTES:
            raise ValueError
        obj = _object(body)
        reported = obj.get("model")
        if not isinstance(reported, str) or _SAFE_NAME.fullmatch(reported) is None:
            return OfflineObservation("unobserved", AdapterReply(None, {}))
        observed = (*fixture_route, reported)
        if observed != expected or reported != MODEL:
            return OfflineObservation("reported_mismatch", AdapterReply(observed, {}))
        if (
            obj.get("object") != "response" or obj.get("status") != "completed"
            or obj.get("service_tier") != TIER
            or obj.get("error") is not None or obj.get("incomplete_details") is not None
        ):
            raise ValueError
        response_id = obj.get("id")
        usage = obj.get("usage")
        if (
            not isinstance(response_id, str) or _SAFE_RESPONSE_ID.fullmatch(response_id) is None
            or not isinstance(usage, dict)
        ):
            raise ValueError
        input_tokens = _usage(usage.get("input_tokens"), MAX_INPUT_TOKENS)
        output_tokens = _usage(usage.get("output_tokens"), MAX_OUTPUT_TOKENS)
        reply = check_reply(AdapterReply(observed, _output(obj.get("output"))))
        if reply is None:
            raise ValueError
        return OfflineObservation("matching", reply, response_id, input_tokens, output_tokens)
    except (ValueError, RecursionError):
        raise AdapterFailure("Invalid offline Responses reply") from None


def respond(
    detached: Mapping[str, str | bool],
    *,
    transport: FakeTransport,
    fixture_route: tuple[str, str, str],
    expected: tuple[str, str, str, str],
) -> OfflineObservation:
    """Serialize and submit once to the injected fake."""
    if (
        len(fixture_route) != 3 or fixture_route[0] != "openai_responses"
        or any(_SAFE_NAME.fullmatch(item) is None for item in fixture_route)
        or expected != (*fixture_route, MODEL)
    ):
        raise AdapterFailure("Invalid offline route selector")
    request = serialize_request(detached)
    try:
        status, body = transport(method="POST", path=POST_PATH, body=request.body)
    except Exception:
        raise AdapterFailure("Offline transport failed") from None
    return _parse_response(status, body, fixture_route=fixture_route, expected=expected)
