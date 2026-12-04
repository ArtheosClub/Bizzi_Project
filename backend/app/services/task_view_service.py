"""Owner-authorized Task view in one read-only, repeatable snapshot."""

from uuid import UUID

from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from app.core.authentication import TokenVerifier
from app.core.authorization import AuthorizationService
from app.core.errors import AccessDeniedError, AppError
from app.core.preproduction_guard import (
    POLICY_KEY,
    ExecutionPolicy,
    require_business_policy,
    require_engine,
    require_session,
)
from app.models.event import EVENT_TYPE_KINDS
from app.repositories import (
    context_source_repository,
    decision_repository,
    event_repository,
    result_repository,
    result_review_repository,
    runtime_start_repository,
)
from app.schemas.business_request_intake import BusinessRequestInput
from app.schemas.task_journey import (
    AttemptView,
    DecisionView,
    EventView,
    OutcomeView,
    ResultFacts,
    ReviewFacts,
    TaskFacts,
    TaskView,
)
from app.services.identity_service import IdentityService
from app.services.runtime_contracts import digest, handoff

_ATTEMPT_EVENTS = next(
    (code.rsplit(".", 1)[0], kind)
    for code, kind in EVENT_TYPE_KINDS.items()
    if code.endswith(".started")
)
_CONCLUSION_TYPES = {f"{_ATTEMPT_EVENTS[0]}.{state}" for state in ("completed", "failed")}


class TaskViewLimitError(AppError):
    code = "task_view_limit"
    http_status = 503

    def __init__(self) -> None:
        super().__init__("Task view exceeds the response limit")


class _ReadAuthorization(AuthorizationService):
    # IdentityService.authorize supplies fresh persisted facts (including the
    # actual resource workspace). Select the exact policy for this operation.
    assert_owner = AuthorizationService.assert_task_read


def _project_result(
    result_id: UUID,
    content: dict[str, object],
    content_sha256: str,
    references: dict[str, str],
) -> ResultFacts | None:
    try:
        if not isinstance(content, dict) or any(content.get(k) != v for k, v in references.items()):
            return None
        projected = handoff(content, references)
        if digest(projected) != content_sha256:
            return None
        return ResultFacts.model_validate(
            {"id": result_id} | {k: v for k, v in projected.items() if k not in references}
        )
    except (ValueError, RecursionError):
        return None


class TaskViewService:
    @staticmethod
    def read(
        engine: Engine,
        policy: ExecutionPolicy,
        verifier: TokenVerifier,
        *,
        token: str | None,
        request_id: str,
        task_id: UUID,
    ) -> TaskView:
        policy = require_business_policy(policy)
        require_engine(engine, policy)
        snapshot = engine.execution_options(isolation_level="REPEATABLE READ")
        db = Session(snapshot, info={POLICY_KEY: policy})
        require_session(db)
        with db:
            with db.begin():
                db.execute(text("SET TRANSACTION READ ONLY"))
                identity = IdentityService(db, verifier)
                actor = identity.resolve_actor_context(token, request_id)
                workspace = actor.workspace_id
                task = context_source_repository.read_task(db, workspace, task_id)
                if task is None or task.source_object_id is None:
                    raise AccessDeniedError()
                identity.authorization = _ReadAuthorization()
                identity.authorize(actor, task.workspace_id)
                source = context_source_repository.read_source(db, workspace, task.source_object_id)
                if source is None:
                    raise AccessDeniedError()
                source_fields = {
                    "problem_statement": source.request_problem_statement,
                    "business_area": source.request_business_area,
                    "urgency": source.request_urgency,
                    "desired_outcome": source.request_desired_outcome,
                    "known_constraints": source.request_known_constraints,
                    "approval_required": source.request_approval_required,
                }
                try:
                    request = BusinessRequestInput.model_validate(
                        {key: value for key, value in source_fields.items() if value is not None}
                    )
                except ValueError:
                    raise AccessDeniedError() from None
                sessions = runtime_start_repository.list_for_task(db, workspace, task_id)
                events = event_repository.list_for_task(db, workspace, task_id)
                if len(sessions) > 50 or len(events) > 200:
                    raise TaskViewLimitError()
                conclusions = {
                    (event.subject_id, event.event_type): event.recorded_at
                    for event in events
                    if event.subject_kind == _ATTEMPT_EVENTS[1]
                    and event.event_type in _CONCLUSION_TYPES
                }
                attempts = []
                decision_basis: dict[int, tuple[UUID, UUID]] = {}
                for attempt in sessions:
                    result = result_repository.find(db, workspace, attempt.session_id)
                    result_view = None
                    review_view = None
                    if (
                        result is not None
                        and result.task_id == task_id
                        and result.agent_definition_id == attempt.agent_definition_id
                        and result.format_version == "bizzi-result/1"
                        and attempt.phase == "concluded"
                        and attempt.disposition == "completed"
                    ):
                        result_view = _project_result(
                            result.id,
                            result.content,
                            result.content_sha256,
                            {
                                "task_id": str(task_id),
                                "session_id": str(attempt.session_id),
                                "package_id": str(attempt.package_id),
                            },
                        )
                        if result_view is not None:
                            review = result_review_repository.find(db, workspace, result.id)
                            if (
                                review is not None
                                and review.task_id == task_id
                                and review.result_content_sha256 == result.content_sha256
                                and review.rules_version == "bizzi-review/1"
                                and review.outcome in ("passed", "failed")
                            ):
                                review_view = ReviewFacts.model_validate(
                                    {"id": review.id, "outcome": review.outcome}
                                )
                                if review.outcome == "passed":
                                    decision_basis[attempt.sequence] = (result.id, review.id)
                    attempts.append(
                        AttemptView(
                            session_id=attempt.session_id,
                            phase=attempt.phase,
                            disposition=attempt.disposition,
                            agent_definition_id=attempt.agent_definition_id,
                            started_at=attempt.created_at,
                            concluded_at=conclusions.get(
                                (
                                    attempt.session_id,
                                    f"{_ATTEMPT_EVENTS[0]}.{attempt.disposition}",
                                )
                            )
                            if attempt.phase == "concluded"
                            else None,
                            result=result_view,
                            review=review_view,
                        )
                    )
                decisions = []
                for outcome in sorted(
                    decision_repository.history(db, workspace, task_id),
                    key=lambda item: item.basis_attempt_seq,
                ):
                    basis = decision_basis.get(outcome.basis_attempt_seq)
                    if basis is None:
                        continue
                    decision = decision_repository.decision(
                        db, workspace, outcome.basis_decision_id
                    )
                    if (
                        decision is None
                        or basis != (decision.basis_result_id, decision.basis_review_id)
                        or decision.concerns_enterprise_object_id != source.id
                        or decision.decided_by_actor_id != outcome.actor_id
                        or decision.decided_by_membership_id != outcome.membership_id
                        or {
                            "approve": "completed",
                            "reject": "cancelled",
                            "rework": "rework_requested",
                        }.get(decision.outcome)
                        != outcome.kind
                    ):
                        continue
                    decisions.append(
                        DecisionView.model_validate(
                            {
                                "id": decision.id,
                                "outcome": decision.outcome,
                                "basis_result_id": decision.basis_result_id,
                                "decided_at": decision.decided_at,
                                "task_outcome": OutcomeView(
                                    kind=outcome.kind,
                                    basis_attempt_seq=outcome.basis_attempt_seq,
                                ),
                            }
                        )
                    )
                return TaskView(
                    task=TaskFacts.model_validate(
                        {"id": task.id, "phase": task.phase} | request.model_dump()
                    ),
                    attempts=attempts,
                    decisions=decisions,
                    timeline=[
                        EventView(
                            event_type=event.event_type,
                            recorded_at=event.recorded_at,
                            subject_kind=event.subject_kind,
                            subject_id=event.subject_id,
                        )
                        for event in events
                    ],
                )
