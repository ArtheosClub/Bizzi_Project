"""Bounded WP26 canonical conversions for the synthetic test venue."""

import json
from hashlib import sha256

from app.models.context_package import CONTEXT_FORMAT
from app.models.synthetic_catalog import SYNTHETIC_DETERMINISTIC

type Selector = tuple[str, str, str, str]
TARGET: Selector = (
    SYNTHETIC_DETERMINISTIC,
    "fixture-deterministic",
    "fixture-process-analysis",
    "1",
)
SELECTOR_KEYS = ("provider_kind", "provider_key", "model_key", "model_release")

PACKAGE_PATHS = frozenset(
    {
        "task.id",
        "task.phase",
        "source.id",
        "source.type",
        *(
            f"source.request.{key}"
            for key in (
                "problem_statement",
                "business_area",
                "urgency",
                "desired_outcome",
                "known_constraints",
                "approval_required",
            )
        ),
    }
)
PIN_PATHS = frozenset({f"pin.{key}" for key in SELECTOR_KEYS})
PROJECTION_VERSION = "bizzi-projection/1"
HANDOFF_VERSION = "bizzi-handoff/1"


def digest(value: object) -> str:
    def validate(item: object) -> None:
        if isinstance(item, dict):
            for key, child in item.items():
                if not isinstance(key, str):
                    raise ValueError("canonical JSON requires string keys")
                validate(child)
        elif isinstance(item, (list, tuple)):
            for child in item:
                validate(child)
        elif item is not None and type(item) not in (str, bool, int):
            raise ValueError("unsupported canonical JSON value")

    validate(value)
    return sha256(
        json.dumps(
            value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
        ).encode("utf-8")
    ).hexdigest()


def is_executable(pin: dict[str, object]) -> bool:
    return tuple(pin.get(key) for key in SELECTOR_KEYS) == TARGET


def default_projection() -> dict[str, object]:
    return {
        "version": PROJECTION_VERSION,
        "source_format": CONTEXT_FORMAT,
        "rules": [
            {
                "from": path,
                "to": path.rsplit(".", 1)[-1],
                "required": not (
                    path.startswith("source.request.") and not path.endswith(".problem_statement")
                ),
            }
            for path in sorted(PACKAGE_PATHS | PIN_PATHS)
            if path not in {"task.id", "source.id"}
        ]
        + [
            {"from": "task.id", "to": "task_id", "required": True},
            {"from": "source.id", "to": "source_id", "required": True},
        ],
    }


DESTINATIONS = frozenset(
    {
        "task_id",
        "source_id",
        "phase",
        "type",
        *SELECTOR_KEYS,
        *(path.rsplit(".", 1)[-1] for path in PACKAGE_PATHS if path.startswith("source.request.")),
    }
)
_MISSING = object()


def project(
    definition: dict[str, object],
    source_format: str,
    package: dict[str, object],
    pin: dict[str, object],
) -> dict[str, object]:
    rules = definition.get("rules")
    if (
        set(definition) != {"version", "source_format", "rules"}
        or definition.get("version") != PROJECTION_VERSION
        or definition.get("source_format") != source_format
        or source_format != CONTEXT_FORMAT
        or not isinstance(rules, list)
    ):
        raise ValueError("invalid projection format")
    output: dict[str, object] = {}
    used: set[str] = set()
    for rule in rules:
        if not isinstance(rule, dict) or set(rule) != {"from", "to", "required"}:
            raise ValueError("invalid projection rule")
        source, target, required = rule["from"], rule["to"], rule["required"]
        if (
            not isinstance(source, str)
            or not isinstance(target, str)
            or type(required) is not bool
            or source not in PACKAGE_PATHS | PIN_PATHS
            or target not in DESTINATIONS
            or target in used
        ):
            raise ValueError("unadmitted projection rule")
        used.add(target)
        value: object = pin if source.startswith("pin.") else package
        components = source.removeprefix("pin.").split(".")
        for component in components:
            if not isinstance(value, dict):
                raise ValueError("invalid projection value")
            value = value.get(component, _MISSING)
            if value is _MISSING:
                break
        if value is _MISSING and not required:
            continue
        if type(value) not in (str, bool):
            raise ValueError("required or invalid projection value")
        output[target] = value
    return output


TEXT_LIMITS = {
    "normalized_problem_statement": 4000,
    "likely_root_cause": 2000,
    "proposed_future_state": 4000,
    "recommended_first_action": 1000,
    "expected_benefit": 1000,
}
LIST_FIELDS = frozenset({"observed_symptoms", "assumptions", "risks_and_dependencies"})


def handoff(output: dict[str, object], references: dict[str, str]) -> dict[str, object]:
    keys = set(TEXT_LIMITS) | LIST_FIELDS | {"confidence", "approval_required"}
    if not keys <= output.keys() or output.keys() - keys - references.keys():
        raise ValueError("invalid result keys")
    if any(key in output and output[key] != value for key, value in references.items()):
        raise ValueError("invalid result reference")
    result: dict[str, object] = {}
    for key, limit in TEXT_LIMITS.items():
        value = output[key]
        if not isinstance(value, str) or not 1 <= len(value) <= limit or "\0" in value:
            raise ValueError("invalid result text")
        result[key] = value
    for key in LIST_FIELDS:
        value = output[key]
        if (
            not isinstance(value, list)
            or len(value) > 20
            or any(
                not isinstance(item, str) or not 1 <= len(item) <= 500 or "\0" in item
                for item in value
            )
        ):
            raise ValueError("invalid result list")
        result[key] = list(value)
    if (
        output["confidence"] not in ("low", "medium", "high")
        or type(output["approval_required"]) is not bool
    ):
        raise ValueError("invalid result confidence or approval")
    return (
        result
        | references
        | {
            "confidence": output["confidence"],
            "approval_required": output["approval_required"],
        }
    )
