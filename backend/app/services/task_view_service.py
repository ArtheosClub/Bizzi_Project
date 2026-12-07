"""Owner-authorized Task view in one read-only, repeatable snapshot."""

import base64
import json
import re
from datetime import UTC, datetime
from unicodedata import normalize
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
from app.schemas.business_request_intake import BusinessRequestInput, _unique_object
from app.schemas.task_journey import (
    AttemptView,
    DecisionView,
    EventView,
    InvalidTaskPageToken,
    OutcomeView,
    ResultFacts,
    ReviewFacts,
    TaskFacts,
    TaskListItem,
    TaskListPage,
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


class _ListAuthorization(AuthorizationService):
    assert_owner = AuthorizationService.assert_task_list


def _page_token(workspace: UUID, created_at: datetime, task_id: UUID) -> str:
    stamp = created_at.astimezone(UTC).isoformat(timespec="microseconds").replace("+00:00", "Z")
    encoded = json.dumps(
        {"v": 1, "w": str(workspace), "c": stamp, "i": str(task_id)},
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return base64.urlsafe_b64encode(encoded).decode("ascii").rstrip("=")


def _page_position(token: str, workspace: UUID) -> tuple[datetime, UUID]:
    try:
        if len(token) > 512 or re.fullmatch(r"[A-Za-z0-9_-]+", token) is None:
            raise ValueError
        decoded = base64.b64decode(token + "=" * (-len(token) % 4), altchars=b"-_", validate=True)
        claims = json.loads(decoded.decode("utf-8"), object_pairs_hook=_unique_object)
        if (
            type(claims) is not dict or set(claims) != {"v", "w", "c", "i"}
            or type(claims["v"]) is not int or claims["v"] != 1
            or claims["w"] != str(workspace)
            or not isinstance(claims["c"], str) or not isinstance(claims["i"], str)
        ):
            raise ValueError
        stamp = datetime.fromisoformat(claims["c"])
        task_id = UUID(claims["i"])
        if stamp.tzinfo is None or token != _page_token(workspace, stamp, task_id):
            raise ValueError
        return stamp, task_id
    except (ValueError, RecursionError, OverflowError):
        raise InvalidTaskPageToken from None


def _project_rationale(value: str | None) -> str | None:
    if not isinstance(value, str) or not 1 <= len(value) <= 4000 or "\0" in value:
        return None
    if value.strip() != value or normalize("NFC", value) != value:
        return None
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        return None
    return value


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
                                "rationale": _project_rationale(decision.rationale),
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

    @staticmethod
    def list(
        engine: Engine,
        policy: ExecutionPolicy,
        verifier: TokenVerifier,
        *,
        token: str | None,
        request_id: str,
        page_size: int,
        page_token: str | None,
    ) -> TaskListPage:
        policy = require_business_policy(policy)
        require_engine(engine, policy)
        snapshot = engine.execution_options(isolation_level="REPEATABLE READ")
        db = Session(snapshot, info={POLICY_KEY: policy})
        require_session(db)
        with db, db.begin():
            db.execute(text("SET TRANSACTION READ ONLY"))
            identity = IdentityService(db, verifier)
            actor = identity.resolve_actor_context(token, request_id)
            identity.authorization = _ListAuthorization()
            identity.authorize(actor, actor.workspace_id)
            after = (
                _page_position(page_token, actor.workspace_id) if page_token is not None else None
            )
            rows = context_source_repository.list_tasks(
                db, actor.workspace_id, after=after, limit=page_size,
            )
            items = [
                TaskListItem(id=task_id, phase=phase, created_at=created_at)
                for task_id, phase, created_at in rows[:page_size]
            ]
            continuation = None
            if len(rows) > page_size:
                last = items[-1]
                continuation = _page_token(actor.workspace_id, last.created_at, last.id)
            return TaskListPage(items=items, next_page_token=continuation)
