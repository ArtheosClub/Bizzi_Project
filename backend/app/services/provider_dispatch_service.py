"""Synthetic fixture transaction owner for S2, S4 and bounded inspection."""

import json
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, date, datetime
from hashlib import sha256
from re import fullmatch
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.engine import Engine
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

import app.repositories.provider_dispatch_repository as fences
import app.repositories.runtime_conclusion_repository as starts
import app.services.spend_ledger_service as ledger
from app.core.actor_context import ServiceActorContext
from app.core.authorization import AuthorizationService
from app.core.errors import AccessDeniedError
from app.core.preproduction_guard import (
    POLICY_KEY,
    ExecutionPolicy,
    require_engine,
    require_session,
)
from app.models.provider_dispatch import ProviderDispatchFence
from app.models.runtime_session import RuntimeSession
from app.models.spend_ledger import SCOPE_KEY, SpendMonth
from app.services.audit_actions import (
    DISPATCH_ARMED,
    DISPATCH_OUTCOME_RECORDED,
    DISPATCH_PROFILE_BREACH,
)
from app.services.audit_service import AuditService, dispatch_audit_content
from app.services.runtime_adapter import adapter_input
from app.services.runtime_contracts import SELECTOR_KEYS, Selector, digest, is_executable, project


@dataclass(frozen=True, slots=True)
class FixtureBinding:
    workspace_id: UUID
    session_id: UUID
    state_version: int
    pin_sha256: str
    projection_sha256: str
    selector: Selector
    detached_request: bytes
    request_sha256: str


@dataclass(frozen=True, slots=True)
class FixtureObservation:
    binding: FixtureBinding
    fence_version: int
    phase: str
    response_id: str | None = None
    observed_model: str | None = None
    observed_tier: str | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    http_status: int | None = None
    attributed_usage: tuple[int, int] | None = None
    profile_breach: bool = False


type AuditFacts = tuple[tuple[str, dict[str, object]], ...]


@dataclass(frozen=True, slots=True)
class DispatchResult:
    status: str
    phase: str | None = None
    version: int | None = None
    month: date | None = None
    reservation_state: str | None = None
    marked: bool = False
    frozen_reason: str | None = None
    charged_micro_usd: int | None = None
    audit_facts: AuditFacts = ()


def _clock() -> datetime:
    return datetime.now(UTC)


@dataclass(slots=True)
class _Transaction:
    session: Session | None = None
    result: DispatchResult = DispatchResult("refused")


@contextmanager
def _transaction(
    engine: Engine,
    policy: ExecutionPolicy,
    context: ServiceActorContext,
    binding: FixtureBinding,
) -> Iterator[_Transaction]:
    transaction = _Transaction()
    try:
        if type(context) is ServiceActorContext and type(binding) is FixtureBinding:
            AuthorizationService().assert_dispatch_fixture(
                context,
                workspace_id=binding.workspace_id,
                invocation_id=context.invocation_id,
            )
            require_engine(engine, policy)
            with Session(engine, info={POLICY_KEY: policy}) as session:
                transaction.session = session
                yield transaction
                session.flush()
                try:
                    session.commit()
                except Exception:
                    # An interrupted acknowledgement cannot prove whether COMMIT reached the server.
                    transaction.result = DispatchResult("ambiguous")
            return
    except (AccessDeniedError, ValueError):
        transaction.result = DispatchResult("refused")
        if transaction.session is not None:
            return
    except DBAPIError as error:
        if getattr(error.orig, "sqlstate", None) not in {"23505", "55P03"}:
            raise
        transaction.result = DispatchResult("refused")
        if transaction.session is not None:
            return
    yield transaction


def _month(session: Session, ledger_result: ledger.LedgerResult) -> SpendMonth:
    if ledger_result.month_utc is None:
        raise ValueError("No matching original ledger month")
    month = session.scalar(
        select(SpendMonth).where(
            SpendMonth.scope_key == SCOPE_KEY,
            SpendMonth.month_utc == ledger_result.month_utc,
        )
    )
    if month is None:
        raise ValueError("No matching original ledger month")
    return month


def _now(clock: Callable[[], datetime]) -> datetime:
    at = clock()
    if not isinstance(at, datetime) or at.utcoffset() is None:
        raise ValueError("An aware UTC fixture clock is required")
    return at.astimezone(UTC)


def _lock_start(
    session: Session,
    context: ServiceActorContext,
    binding: FixtureBinding,
) -> RuntimeSession:
    require_session(session)
    runtime = starts.lock_runtime(session, binding.workspace_id, binding.session_id)
    if runtime is None or runtime.task_id is None or runtime.phase != "running":
        raise AccessDeniedError()
    bound = starts.bound_start(session, binding.workspace_id, binding.session_id, runtime.task_id)
    if bound is None:
        raise AccessDeniedError()
    start, package = bound
    if start.dispatch_invocation_id is None:
        raise AccessDeniedError()
    AuthorizationService().assert_dispatch_fixture(
        context,
        workspace_id=runtime.workspace_id,
        invocation_id=start.dispatch_invocation_id,
    )
    definition = start.projection_definition
    if (
        type(binding.state_version) is not int
        or binding.state_version != runtime.state_version
        or binding.state_version != start.state_version
        or not is_executable(start.e1_pin)
        or tuple(start.e1_pin.get(key) for key in SELECTOR_KEYS) != binding.selector
        or digest(start.e1_pin) != binding.pin_sha256
        or definition is None
        or digest(definition) != start.projection_sha256
        or start.projection_sha256 != binding.projection_sha256
        or type(binding.detached_request) is not bytes
        or not 1 <= len(binding.detached_request) <= 32_256
        or sha256(binding.detached_request).hexdigest() != binding.request_sha256
    ):
        raise AccessDeniedError()
    detached = adapter_input(
        project(definition, package.format_version, package.content, start.e1_pin)
    )
    fixture_bytes = json.dumps(
        detached,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode()
    if fixture_bytes != binding.detached_request:
        raise ValueError("Detached request differs from the frozen fixture projection")
    return runtime


def _match_fence(
    fence: ProviderDispatchFence | None,
    context: ServiceActorContext,
    binding: FixtureBinding,
) -> ProviderDispatchFence:
    if (
        fence is None
        or fence.invocation_id != context.invocation_id
        or fence.state_version != binding.state_version
        or fence.pin_sha256 != binding.pin_sha256
        or fence.projection_sha256 != binding.projection_sha256
        or fence.request_sha256 != binding.request_sha256
        or fence.request_bytes != len(binding.detached_request)
        or (fence.provider_kind, fence.provider_key, fence.model_key, fence.model_release)
        != binding.selector
    ):
        raise ValueError("Dispatch facts do not match the fence")
    return fence


def _audit(
    session: Session,
    runtime: RuntimeSession,
    context: ServiceActorContext,
    action: str,
    fence: ProviderDispatchFence,
    *,
    month: date | None = None,
    frozen_reason: str | None = None,
    charged_micro_usd: int | None = None,
    profile_breach: bool = False,
) -> None:
    AuditService.record(
        session,
        subject=runtime,
        action=action,
        content=dispatch_audit_content(
            fence,
            action,
            month=month,
            frozen_reason=frozen_reason,
            charged_micro_usd=charged_micro_usd,
            profile_breach=profile_breach,
        ),
        expected_workspace_id=runtime.workspace_id,
        service_context=context,
    )


def arm(
    engine: Engine,
    policy: ExecutionPolicy,
    context: ServiceActorContext,
    binding: FixtureBinding,
    *,
    clock: Callable[[], datetime] = _clock,
) -> DispatchResult:
    with _transaction(engine, policy, context, binding) as transaction:
        session = transaction.session
        if session is None:
            return transaction.result
        require_session(session)
        at = _now(clock)
        row = ledger.change(
            session,
            binding.workspace_id,
            binding.session_id,
            "mark_pending_fresh",
            clock=lambda: at,
        )
        if row.status != "marked":
            raise ValueError("A fresh pending marker is required")
        runtime = _lock_start(session, context, binding)
        if fences.lock_fence(session, binding.workspace_id, binding.session_id) is not None:
            raise ValueError("Existing fence")
        kind, provider, model, release = binding.selector
        fence = ProviderDispatchFence(
            runtime_session_id=binding.session_id,
            workspace_id=binding.workspace_id,
            invocation_id=context.invocation_id,
            state_version=binding.state_version,
            pin_sha256=binding.pin_sha256,
            projection_sha256=binding.projection_sha256,
            request_sha256=binding.request_sha256,
            request_bytes=len(binding.detached_request),
            provider_kind=kind,
            provider_key=provider,
            model_key=model,
            model_release=release,
            phase="armed",
            version=1,
            armed_at=at,
        )
        fences.insert_fence(session, fence)
        _audit(session, runtime, context, DISPATCH_ARMED, fence)
        transaction.result = DispatchResult("armed", "armed", 1, row.month_utc, "reserved", True)
    return transaction.result


def _observation_charge(observation: FixtureObservation) -> int | None:
    if type(observation.profile_breach) is not bool or type(observation.fence_version) is not int:
        raise ValueError("Invalid fixture evidence")
    status = observation.http_status
    if status is not None and (type(status) is not int or not 200 <= status <= 599):
        raise ValueError("Invalid bounded HTTP status")
    reply = (
        observation.response_id,
        observation.observed_model,
        observation.observed_tier,
        observation.input_tokens,
        observation.output_tokens,
    )
    if observation.phase == "replied":
        if (
            status != 200
            or not isinstance(observation.response_id, str)
            or not fullmatch(r"resp_[A-Za-z0-9_-]{1,123}", observation.response_id)
            or observation.observed_model != observation.binding.selector[2]
            or observation.observed_tier != "default"
            or type(observation.input_tokens) is not int
            or not 0 <= observation.input_tokens <= 17_000
            or type(observation.output_tokens) is not int
            or not 0 <= observation.output_tokens <= 16_000
        ):
            raise ValueError("Invalid bounded fixture reply")
    elif (
        observation.phase not in {"uncertain", "failed_before_write"}
        or any(value is not None for value in reply)
        or (
            observation.phase == "failed_before_write"
            and (status is not None or observation.attributed_usage is not None)
        )
    ):
        raise ValueError("Invalid adverse evidence")
    usage = observation.attributed_usage
    if usage is None:
        return None
    if (
        type(usage) is not tuple
        or len(usage) != 2
        or any(type(value) is not int or not 0 <= value <= 10**12 for value in usage)
    ):
        raise ValueError("Invalid attributed fixture usage")
    if observation.phase == "replied" and usage != (
        observation.input_tokens,
        observation.output_tokens,
    ):
        raise ValueError("Charge and reply evidence disagree")
    # D2-3 fixture rates in hundredths of a micro-USD per token.
    return (usage[0] * 75 + 99) // 100 + (usage[1] * 450 + 99) // 100


def record_outcome(
    engine: Engine,
    policy: ExecutionPolicy,
    context: ServiceActorContext,
    observation: FixtureObservation,
    *,
    clock: Callable[[], datetime] = _clock,
) -> DispatchResult:
    if type(observation) is not FixtureObservation:
        return DispatchResult("refused")
    binding = observation.binding

    with _transaction(engine, policy, context, binding) as transaction:
        session = transaction.session
        if session is None:
            return transaction.result
        require_session(session)
        at = _now(clock)
        charge = _observation_charge(observation)
        operation: ledger.LedgerOperation = "inspect"
        if charge is not None:
            operation = "settle_dispatch"
        elif observation.profile_breach:
            operation = "freeze_breach"
        row = ledger.change(
            session,
            binding.workspace_id,
            binding.session_id,
            operation,
            charged_micro_usd=charge,
            evidence_ref=binding.request_sha256 if charge is not None else None,
            profile_breach=observation.profile_breach,
            clock=lambda: at,
        )
        if row.status not in {
            "reserved",
            "settled",
            "overrun_frozen",
            "profile_frozen",
            "already_frozen",
        }:
            raise ValueError("Invalid dispatch reservation")
        if charge is None and (not row.adverse_pending or row.state != "reserved"):
            raise ValueError("No matching marked reservation")
        runtime = _lock_start(session, context, binding)
        fence = _match_fence(
            fences.lock_fence(session, binding.workspace_id, binding.session_id),
            context,
            binding,
        )
        if (
            fence.phase != "armed"
            or fence.version != observation.fence_version
            or at < fence.armed_at
        ):
            raise ValueError("Invalid dispatch transition")
        fences.update_outcome(
            session,
            binding.workspace_id,
            binding.session_id,
            observation.fence_version,
            phase=observation.phase,
            outcome_at=at,
            response_id=observation.response_id,
            observed_model=observation.observed_model,
            observed_tier=observation.observed_tier,
            input_tokens=observation.input_tokens,
            output_tokens=observation.output_tokens,
            http_status=observation.http_status,
        )
        month = _month(session, row)
        _audit(
            session,
            runtime,
            context,
            DISPATCH_OUTCOME_RECORDED,
            fence,
            month=month.month_utc,
            frozen_reason=month.frozen_reason,
            charged_micro_usd=row.charged_micro_usd,
            profile_breach=observation.profile_breach,
        )
        if observation.profile_breach and row.newly_frozen:
            _audit(
                session,
                runtime,
                context,
                DISPATCH_PROFILE_BREACH,
                fence,
                month=month.month_utc,
                frozen_reason=month.frozen_reason,
                charged_micro_usd=row.charged_micro_usd,
            )
        transaction.result = DispatchResult(
            "recorded",
            fence.phase,
            fence.version,
            month.month_utc,
            row.state,
            row.adverse_pending,
            month.frozen_reason,
            row.charged_micro_usd,
        )
    return transaction.result


def freeze_profile_breach(
    engine: Engine,
    policy: ExecutionPolicy,
    context: ServiceActorContext,
    observation: FixtureObservation,
    *,
    clock: Callable[[], datetime] = _clock,
) -> DispatchResult:
    if type(observation) is not FixtureObservation or observation.profile_breach is not True:
        return DispatchResult("refused")
    binding = observation.binding
    with _transaction(engine, policy, context, binding) as transaction:
        session = transaction.session
        if session is None:
            return transaction.result
        require_session(session)
        at = _now(clock)
        if _observation_charge(observation) is not None:
            raise ValueError("Charge and breach must be recorded together")
        row = ledger.change(
            session,
            binding.workspace_id,
            binding.session_id,
            "freeze_breach",
            clock=lambda: at,
        )
        if row.status not in {"profile_frozen", "already_frozen"}:
            raise ValueError("No matching marked reservation")
        runtime = _lock_start(session, context, binding)
        fence = _match_fence(
            fences.lock_fence(session, binding.workspace_id, binding.session_id),
            context,
            binding,
        )
        if fence.version != observation.fence_version or at < fence.armed_at:
            raise ValueError("Stale profile-breach evidence")
        if row.newly_frozen:
            _audit(
                session,
                runtime,
                context,
                DISPATCH_PROFILE_BREACH,
                fence,
                month=row.month_utc,
                frozen_reason=row.frozen_reason,
            )
        transaction.result = DispatchResult(
            row.status,
            fence.phase,
            fence.version,
            row.month_utc,
            row.state,
            True,
            row.frozen_reason,
        )
    return transaction.result


def inspect(
    engine: Engine,
    policy: ExecutionPolicy,
    context: ServiceActorContext,
    binding: FixtureBinding,
) -> DispatchResult:
    with _transaction(engine, policy, context, binding) as transaction:
        session = transaction.session
        if session is None:
            return transaction.result
        require_session(session)
        row = ledger.change(session, binding.workspace_id, binding.session_id, "inspect")
        _lock_start(session, context, binding)
        fence = fences.lock_fence(session, binding.workspace_id, binding.session_id)
        facts = AuditService.dispatch_facts(session, binding.workspace_id, binding.session_id)
        if fence is None:
            if row.adverse_pending or facts:
                transaction.result = DispatchResult("inconsistent")
            else:
                transaction.result = DispatchResult(
                    "absent" if row.month_utc is None else "unarmed",
                    month=row.month_utc,
                    reservation_state=row.state,
                )
        else:
            fence = _match_fence(fence, context, binding)
            month = _month(session, row)
            armed = [content for action, content in facts if action == DISPATCH_ARMED]
            outcomes = [content for action, content in facts if action == DISPATCH_OUTCOME_RECORDED]
            consistent = armed == [dispatch_audit_content(fence, DISPATCH_ARMED)] and (
                fence.phase == "armed"
                and fence.version == 1
                and not outcomes
                and row.state == "reserved"
                and row.adverse_pending
                or fence.phase != "armed"
                and fence.version == 2
                and len(outcomes) == 1
                and outcomes[0].get("request_sha256") == [None, fence.request_sha256]
                and outcomes[0].get("version") == [None, fence.version]
                and outcomes[0].get("phase") == [None, fence.phase]
                and (row.state == "reserved" and row.adverse_pending or row.state == "settled")
            )
            transaction.result = DispatchResult(
                "observed" if consistent else "inconsistent",
                fence.phase,
                fence.version,
                month.month_utc,
                row.state,
                row.adverse_pending,
                month.frozen_reason,
                row.charged_micro_usd,
                facts,
            )
    return transaction.result
