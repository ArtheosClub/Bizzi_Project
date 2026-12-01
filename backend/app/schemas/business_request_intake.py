"""A-20 synthetic intake input and task-id-only output."""

import json
from typing import Annotated, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, StringConstraints, model_validator

MAX_BODY_BYTES = 32 * 1024


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for name, value in pairs:
        if name in result:
            raise ValueError("Duplicate JSON field")
        result[name] = value
    return result


class BusinessRequestInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True, hide_input_in_errors=True)

    problem_statement: Annotated[str, StringConstraints(min_length=1, max_length=4096)]
    business_area: Annotated[str, StringConstraints(min_length=1, max_length=120)] | None = None
    urgency: Annotated[str, StringConstraints(min_length=1, max_length=32)] | None = None
    desired_outcome: Annotated[str, StringConstraints(min_length=1, max_length=512)] | None = None
    known_constraints: Annotated[str, StringConstraints(min_length=1, max_length=1024)] | None = (
        None
    )
    approval_required: bool | None = None

    @model_validator(mode="after")
    def validate_supplied_values(self) -> Self:
        for name in self.model_fields_set:
            value = getattr(self, name)
            if value is None:
                raise ValueError("Explicit null is unsupported")
            if isinstance(value, str):
                value.encode("utf-8", errors="strict")
                if not value.strip() or "\0" in value:
                    raise ValueError("Invalid request string")
        return self

    @classmethod
    def from_body(cls, body: bytes | bytearray) -> Self:
        data = json.loads(body.decode("utf-8"), object_pairs_hook=_unique_object)
        return cls.model_validate(data)


class BusinessRequestOutput(BaseModel):
    task_id: UUID
