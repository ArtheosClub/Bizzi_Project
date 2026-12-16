"""One owner-controlled migration window. The controller is supplied by P5."""

import os
import time

_ROLE = "bizzi_v1_migrate"
_MAX_LOGIN_SECONDS = 600
_MAX_BUDGET_SECONDS = 300
_MIN_CLEANUP_SECONDS = 60
_FAST_STOP_SECONDS = 15
_OUTCOMES = {"COMMITTED_VERIFIED", "ROLLED_BACK", "UNKNOWN"}


def _claim(path):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_CLOEXEC, 0o600)
    os.close(fd)


def run_window_once(attempt, controller):
    """Controller operations are bounded by absolute UTC deadlines.

    A dispatch return is evidence only when the child is terminal and its
    connection is closed. CLOSED is proved by a separate catalogue read.
    """
    now = time.time()
    try:
        if not (
            attempt.slot_start <= now < attempt.slot_end
            and 0 < attempt.expiry - now <= _MAX_LOGIN_SECONDS
            and _MIN_CLEANUP_SECONDS <= attempt.cleanup_seconds < _MAX_BUDGET_SECONDS
        ):
            return "REFUSED"
        stop_at = min(attempt.slot_end, attempt.expiry, now + _MAX_BUDGET_SECONDS)
        dispatch_until = stop_at - attempt.cleanup_seconds
        if not now < dispatch_until or not attempt.still_authorized():
            return "REFUSED"
        _claim(attempt.output_path)
        if controller.preflight(_ROLE, dispatch_until) is not True:
            return "REFUSED"
        if not time.time() < dispatch_until or not attempt.still_authorized():
            return "REFUSED"
    except Exception:
        return "REFUSED"

    close_until = stop_at - _FAST_STOP_SECONDS
    outcome = "UNKNOWN"
    dispatched = False
    terminal = False
    catalogue_closed = False
    try:
        if controller.open(_ROLE, attempt.expiry, dispatch_until) is True:
            if time.time() < dispatch_until and attempt.still_authorized():
                if controller.verify_open(_ROLE, attempt.expiry, dispatch_until) is True:
                    if time.time() < dispatch_until and attempt.still_authorized():
                        dispatched = True
                        result = controller.dispatch(dispatch_until)
                        terminal = result.terminal is True and result.connection_closed is True
                        if terminal and result.outcome in _OUTCOMES and time.time() < dispatch_until:
                            outcome = result.outcome
    except BaseException:
        pass
    finally:
        try:
            controller.close(_ROLE, close_until)
        except BaseException:
            pass
        try:
            catalogue_closed = controller.verify_closed(_ROLE, close_until) is True and time.time() < close_until
        except BaseException:
            pass
        if not catalogue_closed or dispatched and not terminal:
            try:
                controller.fast_stop(stop_at)
            except BaseException:
                pass
            outcome = "UNKNOWN"
    return outcome
