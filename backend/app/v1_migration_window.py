"""One owner-controlled migration window. The controller is supplied by P5."""

from __future__ import annotations

import os
import time
import typing

_Status = typing.Literal["REFUSED", "ROLLED_BACK", "COMMITTED_VERIFIED", "UNKNOWN"]
_ROLES = {"bizzi_v1_migrate", "bizzi_test_migrate"}


class _WorkerOutcome(typing.NamedTuple):
    status: _Status
    attempt_id: str
    revision_count: int | None = None
    r15_match: bool = False
    acl_verified: bool = False
    counts: tuple[tuple[str, int], ...] = ()


class _WindowOutcome(typing.NamedTuple):
    status: _Status
    attempt_id: str
    worker: _WorkerOutcome | None = None
    terminal: bool = False
    catalogue_closed: bool = False


class _Attempt(typing.Protocol):
    slot_start: float
    slot_end: float
    t0: float
    monotonic_t0: float
    expiry: float
    attempt_id: str
    role: str

    def still_authorized(self) -> bool: ...
    def consume_claim(self, pid: int, attempt_id: str) -> bool: ...


class _DispatchResult(typing.Protocol):
    terminal: bool
    connection_closed: bool
    worker: _WorkerOutcome


class _Controller(typing.Protocol):
    def preflight(self, role: str, deadline: float) -> bool: ...
    def open(self, role: str, expiry: float, deadline: float) -> bool: ...
    def verify_open(self, role: str, expiry: float, deadline: float) -> bool: ...
    def dispatch(self, deadline: float) -> _DispatchResult: ...
    def cancel_and_reap(self, deadline: float) -> bool: ...
    def close(self, role: str, deadline: float) -> None: ...
    def verify_closed(self, role: str, deadline: float) -> bool: ...
    def fast_stop(self, deadline: float) -> None: ...


def run_window_once(attempt: _Attempt, controller: _Controller) -> _WindowOutcome:
    """Consume the parent's capability once. The window never creates a claim."""
    attempt_id = attempt.attempt_id
    refused = _WindowOutcome("REFUSED", attempt_id)
    role = attempt.role
    work_until = attempt.monotonic_t0 + 225
    reap_until = attempt.monotonic_t0 + 240
    close_until = attempt.monotonic_t0 + 285
    stop_at = attempt.monotonic_t0 + 300

    def active() -> bool:
        now = time.time()
        elapsed = time.monotonic() - attempt.monotonic_t0
        return (
            0 <= elapsed < 225
            and attempt.t0 <= now < attempt.t0 + 225
            and abs(now - attempt.t0 - elapsed) <= 1
            and attempt.still_authorized() is True
        )

    try:
        if not (
            type(attempt_id) is str and 0 < len(attempt_id) <= 64
            and type(role) is str and role in _ROLES
            and attempt.slot_start <= attempt.t0
            and attempt.t0 + 300 <= attempt.slot_end
            and attempt.expiry == attempt.t0 + 240
            and active()
            and attempt.consume_claim(os.getpid(), attempt_id) is True
            and controller.preflight(role, work_until) is True
            and active()
        ):
            return refused
    except Exception:
        return refused

    worker: _WorkerOutcome | None = None
    dispatched = False
    terminal = False
    expired = False
    catalogue_closed = False
    try:
        if (
            controller.open(role, attempt.expiry, work_until) is True
            and active()
            and controller.verify_open(role, attempt.expiry, work_until) is True
            and active()
        ):
            dispatched = True
            result = controller.dispatch(work_until)
            terminal = result.terminal is True and result.connection_closed is True
            if (
                terminal and active()
                and type(result.worker) is _WorkerOutcome
                and result.worker.attempt_id == attempt_id
                and result.worker.status in {"COMMITTED_VERIFIED", "ROLLED_BACK"}
            ):
                worker = result.worker
    except BaseException:
        pass
    finally:
        if dispatched and not terminal:
            try:
                terminal = (
                    controller.cancel_and_reap(reap_until) is True
                    and time.monotonic() < reap_until
                )
            except BaseException:
                pass
            expired = not terminal
        try:
            controller.close(role, close_until)
        except BaseException:
            pass
        try:
            catalogue_closed = (
                controller.verify_closed(role, close_until) is True
                and time.monotonic() < close_until
            )
        except BaseException:
            pass
        if not catalogue_closed or expired:
            try:
                controller.fast_stop(stop_at)
            except BaseException:
                pass
    if worker is None or not catalogue_closed:
        return _WindowOutcome("UNKNOWN", attempt_id, None, terminal, catalogue_closed)
    return _WindowOutcome(worker.status, attempt_id, worker, terminal, catalogue_closed)
