"""Sealed P6 controller. Refuse outside a verified release."""

import sys
from dataclasses import dataclass
from time import monotonic
from typing import Final, Protocol

from app.v1_denial_process import DenialProcess, Refused, Supervisor

VERBS: Final = ("preflight", "deny-check", "health", "stop", "fast-stop")


@dataclass(frozen=True, slots=True)
class Seal:
    generation: str
    verb: str
    expires: float  # trusted conversion to monotonic time
    release_pinned: bool
    authority_pinned: bool
    uid_matches: bool
    boot_matches: bool
    device_matches: bool
    clock_offset_checked: bool
    window_open: bool
    not_revoked: bool
    unused: bool
    sleep_prevented: bool
    evidence_private: bool
    acl_verified: bool
    listener_free: bool


class Authority(Protocol):
    """Independent release port. No environment, file or command-line overrides.

    Bind every action to the same attempt. Cleanup has distinct surviving grants
    and cannot be revoked by expiration of a launch grant. Claim must durably
    consume the attempt once and reserve cleanup before permitting spawn.
    """

    t0: float

    def stage(self, stage: str, phase: str) -> None: ...
    def probe(self, index: int) -> None: ...
    def inspect(self, verb: str) -> Seal: ...
    def consume_attempt(self, generation: str) -> bool: ...
    def active(self, generation: str) -> bool: ...
    def supervisor(self, generation: str) -> Supervisor: ...
    def record(self, verb: str, outcome: str, elapsed_ms: int) -> bool: ...


def _checked(authority: Authority, verb: str, generation: str | None = None) -> Seal:
    seal = authority.inspect(verb)
    if (
        verb not in VERBS
        or type(seal) is not Seal
        or seal.verb != verb
        or type(seal.generation) is not str
        or not seal.generation
        or (generation is not None and generation != seal.generation)
        or type(seal.expires) is not float
        or not monotonic() < seal.expires < float("inf")
    ):
        raise Refused
    required: tuple[bool, ...] = (
        seal.release_pinned,
        seal.authority_pinned,
        seal.uid_matches,
        seal.boot_matches,
        seal.device_matches,
        seal.clock_offset_checked,
        seal.window_open,
        seal.not_revoked,
        seal.evidence_private,
        seal.acl_verified,
    )
    if verb in ("preflight", "deny-check"):
        required += (seal.sleep_prevented, seal.unused, seal.listener_free)
    if any(value is not True for value in required):
        raise Refused
    return seal


def _dispatch(authority: Authority, verb: str, started: float) -> None:
    start = authority.t0
    end = start + 180
    if not start <= started < end:
        raise Refused
    seal = _checked(authority, verb)
    if verb == "preflight":
        if monotonic() >= start + 15 or seal.expires <= end:
            raise Refused
        authority.stage("preflight", "before")
        authority.stage("preflight", "after")
        return
    generation = seal.generation
    process = DenialProcess(
        authority.supervisor(generation),
        generation,
        authority.probe,
        lambda: authority.active(generation) is True,
        [],
    )
    if verb == "health":
        process.health(min(started + 5, seal.expires, end - 60))
        return
    if verb in ("stop", "fast-stop"):
        process.stop(
            min(end if verb == "fast-stop" else end - 15, seal.expires), fast=verb == "fast-stop"
        )
        return

    work = min(end - 60, seal.expires)
    for action in ("stop", "fast-stop"):
        if _checked(authority, action, generation).expires < end:
            raise Refused
    if monotonic() >= start + 45:
        raise Refused
    authority.stage("admission", "before")
    if work <= monotonic() or authority.consume_attempt(generation) is not True:
        raise Refused
    passed = False
    try:
        if authority.active(generation) is not True:
            raise Refused
        authority.stage("admission", "after")
        authority.stage("probes", "before")
        process.launch(work)
        check = _checked(authority, "health", generation)
        process.health(min(work, check.expires, start + 45))
        if authority.active(generation) is not True:
            raise Refused
        process.check_denials(work)
        if authority.active(generation) is not True:
            raise Refused
        authority.stage("probes", "after")
        passed = True
    finally:
        try:
            if passed:
                authority.stage("shutdown", "before")
                _checked(authority, "stop", generation)
                process.stop(end - 15, fast=False)
                authority.stage("shutdown", "after")
        except Exception:
            passed = False
            raise
        finally:
            if not passed:
                _checked(authority, "fast-stop", generation)
                process.stop(end, fast=True)


def _execute(args: tuple[str, ...], authority: Authority | None) -> int:
    if authority is None or len(args) != 1 or args[0] not in VERBS:
        return 2
    verb = args[0]
    started = monotonic()
    outcome = "UNKNOWN"
    try:
        _dispatch(authority, verb, started)
        outcome = "PASS"
    except Exception:
        pass
    try:
        elapsed = int((monotonic() - started) * 1000)
        if authority.record(verb, outcome, elapsed) is not True:
            return 2
    except Exception:
        return 2
    return 0 if outcome == "PASS" else 2


def main() -> int:
    from app.v1_denial_authority import installed

    args = tuple(sys.argv[1:])
    if len(args) != 1 or args[0] not in VERBS:
        return 2
    try:
        with installed(args[0]) as provider:
            return _execute(args, provider)
    except Exception:
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
