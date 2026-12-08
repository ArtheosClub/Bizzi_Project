"""Deterministic request bytes for the offline D2-3 proof."""

import json
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256

from app.services.runtime_adapter import ADAPTER_INPUT_KEYS

MODEL = "gpt-5.4-mini-2026-03-17"
TIER = "default"
MAX_OUTPUT_TOKENS = 16_000
MAX_CONTENT_BYTES = 16_000
INSTRUCTIONS = "Return one JSON object conforming to the Bizzi adapter output contract."


@dataclass(frozen=True, slots=True)
class SerializedRequest:
    body: bytes
    sha256: str


def serialize_request(detached: Mapping[str, str | bool]) -> SerializedRequest:
    """Canonicalize the detached projection and enforce the local UTF-8 limit."""
    if set(detached).difference(ADAPTER_INPUT_KEYS):
        raise ValueError("Invalid detached input")
    for key, value in detached.items():
        expected = bool if key == "approval_required" else str
        if type(value) is not expected:
            raise ValueError("Invalid detached input")

    def canonical(value: object) -> str:
        return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))

    content = canonical(dict(detached))
    try:
        if len(INSTRUCTIONS.encode("utf-8")) + len(content.encode("utf-8")) > MAX_CONTENT_BYTES:
            raise ValueError("Detached input exceeds the offline byte limit")
        body = canonical({
            "input": content,
            "instructions": INSTRUCTIONS,
            "max_output_tokens": MAX_OUTPUT_TOKENS,
            "model": MODEL,
            "service_tier": TIER,
            "store": False,
        }).encode("utf-8")
    except UnicodeError:
        raise ValueError("Invalid detached Unicode") from None
    return SerializedRequest(body, sha256(body).hexdigest())
