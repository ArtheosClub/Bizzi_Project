"""Closed public projections for the bounded synthetic Task journey."""

import json
from datetime import datetime
from typing import Annotated, Literal, Self
from unicodedata import normalize
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.business_request_intake import _unique_object


class ClosedModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)


class DecisionInput(ClosedModel):
    basis_result_id: UUID
    outcome: Literal["approve", "reject", "rework"]
    rationale: Annotated[str, Field(strict=True)] | None = None

    @model_validator(mode="after")
    def validate_rationale(self) -> Self:
        if self.rationale is None and (
            self.outcome != "approve" or "rationale" in self.model_fields_set
        ):
            raise ValueError("Missing rationale")
        return self

    @classmethod
    def from_body(cls, body: bytearray) -> Self:
        data = json.loads(body.decode("utf-8"), object_pairs_hook=_unique_object)
        if isinstance(data, dict) and isinstance(data.get("rationale"), str):
            rationale = normalize("NFC", data["rationale"]).strip()
            rationale.encode("utf-8")
            if not 1 <= len(rationale) <= 4000 or "\0" in rationale:
                raise ValueError("Invalid rationale")
            data["rationale"] = rationale
        return cls.model_validate(data)


class RunReply(ClosedModel):
    status: Literal["started", "replay"]
    session_id: UUID
    session_phase: str | None
    disposition: str | None
    result_id: UUID | None


class DecisionOutput(ClosedModel):
    decision_state: Literal["recorded"]
    decision_id: UUID
    recorded_phase: str


class TaskFacts(ClosedModel):
    id: UUID
    phase: str
    problem_statement: str
    business_area: str | None
    urgency: str | None
    desired_outcome: str | None
    known_constraints: str | None
    approval_required: bool | None


class ResultFacts(ClosedModel):
    id: UUID
    normalized_problem_statement: str
    likely_root_cause: str
    proposed_future_state: str
    recommended_first_action: str
    expected_benefit: str
    observed_symptoms: list[str]
    assumptions: list[str]
    risks_and_dependencies: list[str]
    confidence: Literal["low", "medium", "high"]
    approval_required: bool


class ReviewFacts(ClosedModel):
    id: UUID
    outcome: Literal["passed", "failed"]


class AttemptView(ClosedModel):
    session_id: UUID
    phase: str | None
    disposition: str | None
    agent_definition_id: UUID | None
    started_at: datetime
    concluded_at: datetime | None
    result: ResultFacts | None
    review: ReviewFacts | None


class OutcomeView(ClosedModel):
    kind: str
    basis_attempt_seq: int


class DecisionView(ClosedModel):
    id: UUID
    outcome: Literal["approve", "reject", "rework"]
    basis_result_id: UUID
    decided_at: datetime
    task_outcome: OutcomeView
    rationale: str | None


class TaskListItem(ClosedModel):
    id: UUID
    phase: str
    created_at: datetime


class TaskListPage(ClosedModel):
    items: list[TaskListItem]
    next_page_token: str | None


class InvalidTaskPageToken(ValueError):
    """The supplied continuation is malformed or belongs to another Workspace."""


class EventView(ClosedModel):
    event_type: str
    recorded_at: datetime
    subject_kind: str
    subject_id: UUID


class TaskView(ClosedModel):
    task: TaskFacts
    attempts: list[AttemptView]
    decisions: list[DecisionView]
    timeline: list[EventView]
