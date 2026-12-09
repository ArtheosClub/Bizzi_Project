"""Single-process S0–S4 witness on the released synthetic dispatch services."""

from concurrent.futures import ThreadPoolExecutor
from copy import copy, deepcopy
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta
from pickle import dumps
from threading import Event as Signal
from threading import Lock
from uuid import UUID, uuid4

import pytest
from sqlalchemy import delete, func, select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.core.preproduction_guard import POLICY_KEY, require_session
from app.models import (
    Event,
    ProviderDispatchFence,
    Result,
    ResultReview,
    RuntimeConclusionIdempotency,
    RuntimeConclusionTransition,
    RuntimeOutputHandoff,
)
from app.models.spend_ledger import RESERVATION_AMOUNT, SCOPE_KEY, SpendMonth, SpendReservation
from app.models.synthetic_catalog import (
    AgentConfiguration,
    Model,
    Provider,
    WorkspaceProviderConfiguration,
)
from app.repositories import provider_dispatch_repository as fences
from app.repositories import runtime_conclusion_repository as starts
from app.repositories import spend_ledger_repository as ledger
from app.services import provider_dispatch_service as dispatch
from app.services.audit_actions import (
    DISPATCH_ARMED,
    DISPATCH_OUTCOME_RECORDED,
    DISPATCH_PROFILE_BREACH,
)
from app.services.runtime_start_service import StartStatus, _start_attempt
from app.services.spend_ledger_service import change, reserve
from tests.test_d2_4b_dispatch_fence import _identity
from tests.test_slice1_runtime_start import TOKEN
from tests.test_slice2a_execution import executable, scenario  # noqa: F401
from tests.test_spend_ledger_persistence import FEB, JAN, _feb, _jan

BUDGET = 120
CLEANUP_MARGIN = 5


@dataclass(frozen=True)
class _DurablePin:
    month: date
    reservation_version: int
    fence_version: int
    catalog_binding: tuple[UUID, UUID, UUID, UUID]


@dataclass(frozen=True, eq=False)
class _Continuation:
    invocation_id: UUID
    binding: dispatch.FixtureBinding
    durable: _DurablePin
    configuration_generation: int
    grant_generation: int
    monotonic_at_arm: int

    def __copy__(self):
        raise TypeError("fixture continuation is process-private")

    def __deepcopy__(self, _memo):
        raise TypeError("fixture continuation is process-private")

    def __reduce_ex__(self, _protocol):
        raise TypeError("fixture continuation is process-private")


@dataclass(frozen=True)
class _Write:
    invocation_id: UUID
    body: bytes
    digest: str
    fence_version: int
    monotonic_started: int


@dataclass(frozen=True)
class _Reply:
    invocation_id: UUID
    request_digest: str
    observed_model: str
    response_id: str = "resp_d2_4c_fixture"
    charge_digest: str | None = None
    usage: tuple[int, int] | None = None
    breach_digest: str | None = None


class _FakeSink:
    def __init__(self):
        self.write = None

    def first_write(self, token, monotonic, engine):
        if self.write is not None:
            return None
        assert engine.pool.checkedout() == 0
        self.write = _Write(
            token.invocation_id,
            token.binding.detached_request,
            token.binding.request_sha256,
            token.durable.fence_version,
            monotonic,
        )
        return self.write


class _LostAcknowledgement(RuntimeError):
    """Fixture interruption at the actual database commit boundary."""


def _interrupt_commit(patch, committed):
    original = Session.commit

    def interrupt(session):
        if committed:
            original(session)
        else:
            session.rollback()
        raise _LostAcknowledgement()

    patch.setattr(Session, "commit", interrupt)


class _OfflineGate:
    def __init__(self, bound, *, fresh_start=None):
        self.engine, self.policy, self.context, self.binding = bound
        self._fresh_start = fresh_start
        self.gate = Lock()
        self.wall = _jan()
        self.monotonic = 10
        self.monotonic_end = 200
        self.grant_end = self.wall + timedelta(hours=1)
        self.grant_generation = 1
        self.configuration_generation = 1
        self.revoked = False
        self.simulated_binding_current = True
        self._reservation_attempted = False
        self._acknowledged_reservation = None
        self._continuation = None
        self._sink = _FakeSink()
        self._outcome_attempted = False

    def _session(self):
        return Session(
            self.engine.execution_options(isolation_level="READ COMMITTED"),
            info={POLICY_KEY: self.policy},
        )

    def _now(self):
        return self.wall

    def observe(self):
        return dispatch.inspect(self.engine, self.policy, self.context, self.binding)

    def downstream_counts(self):
        with self._session() as db:
            return tuple(
                db.scalar(
                    select(func.count())
                    .select_from(model)
                    .where(
                        model.workspace_id == self.binding.workspace_id,
                    )
                )
                for model in (
                    Event,
                    RuntimeConclusionIdempotency,
                    RuntimeConclusionTransition,
                    RuntimeOutputHandoff,
                    Result,
                    ResultReview,
                )
            )

    def reserve(self):
        with self.gate:
            start = self._fresh_start
            if (
                self._reservation_attempted
                or start is None
                or start.status != StartStatus.STARTED
                or start.session_id != self.binding.session_id
                or start.dispatch_invocation_id != self.context.invocation_id
            ):
                return None
            self._reservation_attempted = True
            with self._session() as db:
                result = reserve(
                    db,
                    self.binding.workspace_id,
                    self.binding.session_id,
                    RESERVATION_AMOUNT,
                    clock=self._now,
                )
                db.commit()
            if result.status == "reserved":
                self._acknowledged_reservation = result
            return result

    def arm(self, reservation):
        with self.gate:
            if reservation is None or reservation is not self._acknowledged_reservation:
                return None
            self._acknowledged_reservation = None
            month = self.wall.astimezone(UTC).date().replace(day=1)
            if self.revoked or reservation.month_utc != month:
                return None
            armed = dispatch.arm(
                self.engine,
                self.policy,
                self.context,
                self.binding,
                clock=self._now,
            )
            if armed.status != "armed":
                return None
            assert armed.version == 1 and armed.month == reservation.month_utc and armed.marked
            pin = self._observe_gate(armed.month)
            if pin is None:
                return None
            self._continuation = _Continuation(
                self.context.invocation_id,
                self.binding,
                pin,
                self.configuration_generation,
                self.grant_generation,
                self.monotonic,
            )
            return self._continuation

    def _observe_gate(self, original_month):
        if not self.simulated_binding_current:
            return None
        binding = self.binding
        observed = self.observe()
        if (
            observed.status != "observed"
            or observed.phase != "armed"
            or observed.version != 1
            or observed.month != original_month
            or observed.reservation_state != "reserved"
            or not observed.marked
            or observed.frozen_reason is not None
        ):
            return None
        # The fixture gate spans both observations. The latter follows the same lock order.
        with self._session() as db:
            require_session(db)
            ledger.lock_scope(db)
            month = ledger.lock_month(db, original_month)
            if month is None or month.frozen_at is not None:
                return None
            if ledger.reservation_month(db, binding.session_id) != original_month:
                return None
            row = ledger.lock_reservation(db, binding.session_id)
            runtime = starts.lock_runtime(db, binding.workspace_id, binding.session_id)
            if runtime is None or runtime.task_id is None or runtime.agent_definition_id is None:
                return None
            start = starts.bound_start(
                db, binding.workspace_id, binding.session_id, runtime.task_id
            )
            fence = fences.lock_fence(db, binding.workspace_id, binding.session_id)
            if (
                runtime.phase != "running"
                or runtime.state_version != binding.state_version
                or start is None
                or start[0].dispatch_invocation_id != self.context.invocation_id
                or fence is None
                or fence.phase != "armed"
                or fence.version != observed.version
                or fence.request_sha256 != binding.request_sha256
                or row.state != "reserved"
                or row.adverse_pending_at is None
                or row.amount_micro_usd != RESERVATION_AMOUNT
            ):
                return None
            markers = db.scalar(
                select(func.count())
                .select_from(SpendReservation)
                .where(
                    SpendReservation.scope_key == SCOPE_KEY,
                    SpendReservation.adverse_pending_at.is_not(None),
                )
            )
            frozen = db.scalar(
                select(func.count())
                .select_from(SpendMonth)
                .where(
                    SpendMonth.scope_key == SCOPE_KEY,
                    SpendMonth.frozen_at.is_not(None),
                )
            )
            if markers != 1 or frozen != 0:
                return None
            catalog = db.execute(
                select(
                    AgentConfiguration.id,
                    WorkspaceProviderConfiguration.id,
                    Provider.id,
                    Model.id,
                    Provider.kind,
                    Provider.key,
                    Model.key,
                    Model.release,
                )
                .join(Model, Model.id == AgentConfiguration.model_id)
                .join(Provider, Provider.id == Model.provider_id)
                .join(
                    WorkspaceProviderConfiguration,
                    WorkspaceProviderConfiguration.provider_id == Provider.id,
                )
                .where(
                    AgentConfiguration.workspace_id == binding.workspace_id,
                    AgentConfiguration.agent_definition_id == runtime.agent_definition_id,
                    WorkspaceProviderConfiguration.workspace_id == binding.workspace_id,
                    WorkspaceProviderConfiguration.enabled.is_(True),
                    WorkspaceProviderConfiguration.credentials_reference.is_(None),
                )
            ).one_or_none()
            if catalog is None or tuple(catalog[4:]) != binding.selector:
                return None
            return _DurablePin(original_month, row.version, fence.version, tuple(catalog[:4]))

    def _clock_allows(self, token):
        if (
            not isinstance(self.wall, datetime)
            or self.wall.utcoffset() is None
            or type(self.monotonic) is not int
            or self.monotonic < token.monotonic_at_arm
        ):
            return False
        wall_utc = self.wall.astimezone(UTC)
        month = wall_utc.date().replace(day=1)
        next_month = (month.replace(day=28) + timedelta(days=4)).replace(day=1)
        month_end = datetime.combine(next_month, datetime.min.time(), UTC)
        needed = BUDGET + CLEANUP_MARGIN
        return (
            month == token.durable.month
            and min(month_end, self.grant_end) - wall_utc >= timedelta(seconds=needed)
            and self.monotonic_end - self.monotonic >= needed
        )

    def _eligible(self, token):
        return (
            token.invocation_id == self.context.invocation_id
            and token.binding == self.binding
            and token.grant_generation == self.grant_generation
            and not self.revoked
            and token.configuration_generation == self.configuration_generation
            and self._clock_allows(token)
        )

    def send(self, token, *, observed_hook=None, abandon_after_consume=False):
        with self.gate:
            if token is None or token is not self._continuation:
                return None
            admitted_wall, admitted_monotonic = self.wall, self.monotonic
            try:
                if (
                    not self._eligible(token)
                    or self._observe_gate(token.durable.month) != token.durable
                ):
                    return None
                if observed_hook is not None:
                    observed_hook()
                # Recheck after the DB transactions have closed, immediately before the marker.
                if (
                    not self._eligible(token)
                    or self.wall < admitted_wall
                    or self.monotonic < admitted_monotonic
                ):
                    return None
            except DBAPIError as error:
                if getattr(error.orig, "sqlstate", None) != "55P03":
                    raise
                return None
            finally:
                # Any interruption invalidates the process-private continuation.
                self._continuation = None
            if abandon_after_consume:
                return None
            return self._sink.first_write(token, self.monotonic, self.engine)

    def invalidate(self, operation):
        with self.gate:
            try:
                operation()
            except Exception:
                self.revoked = True
                self.grant_generation += 1
                raise

    def set_configuration(self, enabled):
        # Called with the fixture gate held, including through commit acknowledgement.
        with self._session() as db:
            config = db.scalars(
                select(WorkspaceProviderConfiguration).where(
                    WorkspaceProviderConfiguration.workspace_id == self.binding.workspace_id,
                )
            ).one()
            config.enabled = enabled
            db.commit()
            self.configuration_generation += 1

    def record(self, write, reply):
        with self.gate:
            if write is None or write is not self._sink.write or self._outcome_attempted:
                return None
            self._outcome_attempted = True
            usage = None
            breach = False
            phase = "uncertain"
            details = {}
            if reply is not None and reply.invocation_id == write.invocation_id:
                if reply.charge_digest == write.digest:
                    usage = reply.usage
                breach = reply.breach_digest == write.digest
                elapsed = (
                    self.monotonic - write.monotonic_started if type(self.monotonic) is int else -1
                )
                if (
                    reply.request_digest == write.digest
                    and 0 <= elapsed <= BUDGET
                    and self.monotonic <= self.monotonic_end
                    and reply.observed_model == self.binding.selector[2]
                ):
                    phase = "replied"
                    observed_usage = usage if usage is not None else (3, 5)
                    details = {
                        "response_id": reply.response_id,
                        "observed_model": reply.observed_model,
                        "observed_tier": "default",
                        "input_tokens": observed_usage[0],
                        "output_tokens": observed_usage[1],
                        "http_status": 200,
                    }
            return dispatch.record_outcome(
                self.engine,
                self.policy,
                self.context,
                dispatch.FixtureObservation(
                    self.binding,
                    write.fence_version,
                    phase,
                    attributed_usage=usage,
                    profile_breach=breach,
                    **details,
                ),
                clock=self._now,
            )


@pytest.fixture
def offline(executable):  # noqa: F811
    engine, sessions, data, policy, verifier = executable
    fresh, sibling = [
        _start_attempt(
            engine,
            policy,
            verifier,
            token=TOKEN,
            request_id="d2-4c-fixture",
            task_id=task_id,
            request_key=f"d2-4c-{task_id}",
            invocation_id=uuid4(),
        )
        for task_id in (data.task_id, data.second_task_id)
    ]
    ctx, binding = _identity(sessions, data.actor.workspace_id, fresh.session_id)
    flow = _OfflineGate((engine, policy, ctx, binding), fresh_start=fresh)
    flow.sibling = sibling.session_id
    try:
        yield flow
    finally:
        with flow.gate, sessions.begin() as db:
            ids = (fresh.session_id, sibling.session_id)
            db.execute(
                delete(ProviderDispatchFence).where(
                    ProviderDispatchFence.runtime_session_id.in_(ids)
                )
            )
            db.execute(delete(SpendReservation).where(SpendReservation.runtime_session_id.in_(ids)))
            db.execute(delete(SpendMonth).where(SpendMonth.month_utc.in_([JAN, FEB])))


def _armed(flow):
    token = flow.arm(flow.reserve())
    assert token is not None
    return token


def test_fresh_continuation_writes_exact_bytes_once_and_settles_original_month(offline):
    before = offline.downstream_counts()
    reservation = offline.reserve()
    assert offline.arm(replace(reservation)) is None
    token = offline.arm(reservation)
    assert token is not None and offline.arm(reservation) is None
    for clone in (copy, deepcopy, dumps):
        with pytest.raises(TypeError, match="process-private"):
            clone(token)
    assert offline.send(replace(token)) is None
    write = offline.send(token)
    assert write is not None and write.body == offline.binding.detached_request
    assert write.digest == offline.binding.request_sha256 and offline.send(token) is None
    assert offline.observe().marked
    offline.invalidate(lambda: setattr(offline, "revoked", True))
    offline.wall = _feb()
    answer = _Reply(
        write.invocation_id,
        write.digest,
        offline.binding.selector[2],
        charge_digest=write.digest,
        usage=(3, 5),
    )
    result = offline.record(write, answer)
    assert (result.status, result.phase, result.month) == ("recorded", "replied", JAN)
    assert result.charged_micro_usd == 26 and not result.marked
    assert offline.record(write, answer) is None
    assert offline.downstream_counts() == before
    assert {action for action, _ in offline.observe().audit_facts} == {
        DISPATCH_ARMED,
        DISPATCH_OUTCOME_RECORDED,
    }


@pytest.mark.parametrize("stage", ["before_gate", "after_observation", "at_marker"])
def test_shared_gate_orders_invalidation_and_keeps_possible_send_exposure(offline, stage):
    token = _armed(offline)
    if stage == "before_gate":
        offline.invalidate(lambda: offline.set_configuration(False))
        assert offline.send(token) is None and offline.observe().marked
        return

    observed, writer_waiting, release = Signal(), Signal(), Signal()
    writer_won = Signal()

    def pause_at_boundary():
        observed.set()
        assert release.wait(5)
        assert not writer_won.is_set()

    def invalidate():
        assert not offline.gate.acquire(blocking=False), "writer entered before marker"
        writer_waiting.set()
        offline.invalidate(lambda: setattr(offline, "revoked", True))
        writer_won.set()

    with ThreadPoolExecutor(max_workers=2) as pool:
        sender = pool.submit(offline.send, token, observed_hook=pause_at_boundary)
        try:
            assert observed.wait(5)
            if stage == "at_marker":
                offline.wall = offline.grant_end
            writer = pool.submit(invalidate)
            assert writer_waiting.wait(5)
        finally:
            release.set()
        write = sender.result(timeout=5)
        writer.result(timeout=5)
    assert writer_won.is_set() and offline.observe().marked
    assert (write is None) is (stage == "at_marker")
    assert offline.send(token) is None


@pytest.mark.parametrize(
    "fault",
    [
        "disabled_enabled",
        "stale_phase",
        "stale_runtime_version",
        "reservation_version",
        "grant_generation",
        "expired",
        "utc_rollover",
        "month_margin",
        "monotonic_fault",
        "monotonic_backwards",
        "monotonic_budget",
        "freeze",
    ],
)
def test_each_invalidating_fact_refuses_first_write(offline, fault):
    token = _armed(offline)

    def modify():
        if fault == "disabled_enabled":
            offline.set_configuration(False)
            offline.set_configuration(True)
        elif fault == "stale_phase":
            offline.simulated_binding_current = False
        elif fault in {"stale_runtime_version", "reservation_version"}:
            binding = offline.binding
            with offline._session() as db:
                if fault == "stale_runtime_version":
                    runtime = starts.lock_runtime(db, binding.workspace_id, binding.session_id)
                    runtime.state_version += 1
                else:
                    require_session(db)
                    ledger.lock_scope(db)
                    ledger.lock_month(db, JAN)
                    ledger.lock_reservation(db, binding.session_id).version += 1
                db.commit()
        elif fault == "grant_generation":
            offline.grant_generation += 1
        elif fault == "expired":
            offline.wall = offline.grant_end
        elif fault == "utc_rollover":
            offline.wall = _feb()
            offline.grant_end = offline.wall + timedelta(hours=1)
        elif fault == "month_margin":
            offline.wall = _feb() - timedelta(seconds=BUDGET)
            offline.grant_end = _feb() + timedelta(hours=1)
        elif fault == "monotonic_fault":
            offline.monotonic = None
        elif fault == "monotonic_backwards":
            offline.monotonic -= 1
        elif fault == "monotonic_budget":
            offline.monotonic_end = offline.monotonic + BUDGET
        elif fault == "freeze":
            frozen = dispatch.freeze_profile_breach(
                offline.engine,
                offline.policy,
                offline.context,
                dispatch.FixtureObservation(
                    offline.binding,
                    token.durable.fence_version,
                    "uncertain",
                    profile_breach=True,
                ),
                clock=offline._now,
            )
            assert frozen.status == "profile_frozen"

    offline.invalidate(modify)
    assert offline.send(token) is None and offline.send(token) is None
    with offline._session() as db:
        row = db.get(SpendReservation, offline.binding.session_id)
        assert row.adverse_pending_at is not None and row.charged_micro_usd is None


def test_competing_marker_across_months_refuses_first_write(offline):
    workspace, sibling = offline.binding.workspace_id, offline.sibling
    with offline.gate, offline._session() as db:
        assert reserve(db, workspace, sibling, RESERVATION_AMOUNT, clock=_feb).status == "reserved"
        db.commit()
    token = _armed(offline)
    with offline.gate, offline._session() as db:
        assert change(db, workspace, sibling, "mark_pending", clock=_feb).adverse_pending
        db.commit()
    assert offline.send(token) is None and offline.observe().marked


@pytest.mark.parametrize("committed", [False, True])
@pytest.mark.parametrize("stage", ["s1", "s2", "s4"])
def test_interrupted_commit_evidence_never_restores_continuation(
    offline, stage, committed, monkeypatch
):
    before = offline.downstream_counts()
    if stage == "s1":
        with monkeypatch.context() as patch:
            _interrupt_commit(patch, committed)
            with pytest.raises(_LostAcknowledgement):
                offline.reserve()
        result = offline.observe()
        assert result.status == ("unarmed" if committed else "absent")
        assert not result.marked and offline.send(None) is None
        assert offline.reserve() is None
    elif stage == "s2":
        reservation = offline.reserve()
        with monkeypatch.context() as patch:
            _interrupt_commit(patch, committed)
            assert offline.arm(reservation) is None
        result = offline.observe()
        assert result.status == ("observed" if committed else "unarmed")
        assert result.marked is committed and offline.send(None) is None
    else:
        write = offline.send(_armed(offline))
        answer = _Reply(
            write.invocation_id,
            write.digest,
            offline.binding.selector[2],
            charge_digest=write.digest,
            usage=(3, 5),
            breach_digest=write.digest,
        )
        with monkeypatch.context() as patch:
            _interrupt_commit(patch, committed)
            assert offline.record(write, answer).status == "ambiguous"
        result = offline.observe()
        assert result.phase == ("replied" if committed else "armed")
        assert result.marked is not committed
        assert result.frozen_reason == ("profile_breach" if committed else None)
        assert offline.record(write, answer) is None
    assert offline.downstream_counts() == before


@pytest.mark.parametrize("stage", ["before_s1", "before_gate", "after_consume", "after_marker"])
def test_abandonment_restart_never_reconstitutes_authority(offline, stage):
    token = _armed(offline) if stage != "before_s1" else None
    if stage in {"after_consume", "after_marker"}:
        write = offline.send(token, abandon_after_consume=stage == "after_consume")
        assert (write is not None) is (stage == "after_marker")
        assert offline.send(token) is None
    restarted = _OfflineGate((offline.engine, offline.policy, offline.context, offline.binding))
    assert restarted.send(token) is None
    assert restarted.reserve() is None and restarted.arm(None) is None
    observed = restarted.observe()
    assert observed.marked is (stage != "before_s1")
    assert observed.status == ("absent" if stage == "before_s1" else "observed")


@pytest.mark.parametrize(
    "outcome", ["late", "mismatched", "foreign_invocation", "silent", "independent_breach"]
)
def test_s4_uncertainty_preserves_exposure_and_existing_downstream_state(offline, outcome):
    before = offline.downstream_counts()
    write = offline.send(_armed(offline))
    if outcome == "late":
        offline.monotonic = write.monotonic_started + BUDGET + 1
    reply = (
        None
        if outcome == "silent"
        else _Reply(
            uuid4() if outcome == "foreign_invocation" else write.invocation_id,
            "foreign" if outcome in {"mismatched", "independent_breach"} else write.digest,
            offline.binding.selector[2],
            charge_digest=write.digest if outcome == "foreign_invocation" else "foreign",
            usage=(3, 5),
            breach_digest=write.digest if outcome == "independent_breach" else None,
        )
    )
    result = offline.record(write, reply)
    assert (result.status, result.phase, result.month) == ("recorded", "uncertain", JAN)
    assert result.marked and result.charged_micro_usd is None
    if outcome == "independent_breach":
        assert result.frozen_reason == "profile_breach"
        assert DISPATCH_PROFILE_BREACH in {action for action, _ in offline.observe().audit_facts}
    else:
        assert result.frozen_reason is None
    assert offline.downstream_counts() == before


def test_database_nowait_conflict_refuses_first_write(offline):
    token = _armed(offline)
    with offline._session() as competing:
        # A read-only contender acquires the RuntimeSession lock on another connection.
        runtime = starts.lock_runtime(
            competing,
            offline.binding.workspace_id,
            offline.binding.session_id,
        )
        assert runtime is not None
        assert offline.send(token) is None
    assert offline.send(token) is None and offline.observe().marked


@pytest.mark.parametrize("committed", [False, True])
def test_ambiguous_invalidator_latches_closed(offline, monkeypatch, committed):
    token = _armed(offline)
    with monkeypatch.context() as patch:
        _interrupt_commit(patch, committed)
        with pytest.raises(_LostAcknowledgement):
            offline.invalidate(lambda: offline.set_configuration(False))
    assert offline.revoked and offline.send(token) is None
    with offline._session() as db:
        config = db.scalars(
            select(WorkspaceProviderConfiguration).where(
                WorkspaceProviderConfiguration.workspace_id == offline.binding.workspace_id,
            )
        ).one()
        assert config.enabled is not committed
    assert offline.observe().marked


def test_interrupted_gate_observation_cannot_be_retried(offline):
    token = _armed(offline)

    def abandon():
        raise _LostAcknowledgement()

    with pytest.raises(_LostAcknowledgement):
        offline.send(token, observed_hook=abandon)
    assert offline.send(token) is None and offline.observe().marked
