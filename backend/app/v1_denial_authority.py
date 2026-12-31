"""Slice 4 supplies root-owned, read-only policy.json and observer.json.

The policy envelope has exactly {grant_sha256, release}. policy_sha256 in
the grant covers canonical release bytes alone, avoiding a circular digest.
A separate trusted observer supplies cumulative measurements and ledger
continuity. No observer, no authority. No provider is installed by this code.
"""

import os
import re
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from time import monotonic, sleep, time
from typing import TYPE_CHECKING

from app.v1_denial_evidence import (
    COUNTERS,
    SCHEMA,
    Journal,
    Object,
    create,
    decode,
    digest,
    directory,
    encode,
    read,
    require,
)
from app.v1_denial_native import PYTHON, ROOT, Native, listeners
from app.v1_denial_process import HOST, MATRIX, PORT, SURFACE

if TYPE_CHECKING:
    from app.v1ctl import Seal

HOME = Path("/Users/andrew/BizziV1")
CONTROL = HOME / "control/p6/attempt_01"
EVIDENCE = HOME / "evidence/p6/attempt_01"
TRUST = Path("/private/var/db/bizzi-p6")
VERBS = ("preflight", "deny-check", "health", "stop", "fast-stop")
DIGESTS = (
    "answer_sha256",
    "receipt_sha256",
    "verification_sha256",
    "inventory_sha256",
    "launcher_sha256",
    "evidence_schema_sha256",
)
NAMES = ("generation", "release_id", "decision_id", "boot_id", "volume_id", "host_id")
FIXED: Object = dict(
    schema="p6-grant-v1",
    mode="denial",
    attempt_id="attempt_01",
    uid=501,
    address=HOST,
    port=PORT,
    routes=[list(pair) for pair in SURFACE],
    max_seconds=180,
    shutdown_reserve=60,
    max_attempts=1,
)


def epoch(value: str) -> float:
    dt = datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
    require(dt.strftime("%Y-%m-%dT%H:%M:%SZ") == value)
    return dt.timestamp()


def authenticate(policy: bytes, raw: bytes) -> Object:
    envelope = decode(policy)
    require(
        set(envelope) == {"release", "grant_sha256"} and digest(raw) == envelope["grant_sha256"]
    )
    release = envelope["release"]
    fields = {*DIGESTS, *NAMES, "commit", "tree", "revocation_generation"}
    require(type(release) is dict and set(release) == fields)
    for k in DIGESTS + ("commit", "tree"):
        require(
            bool(
                re.fullmatch(
                    "[0-9a-f]{40}" if k in ("commit", "tree") else "[0-9a-f]{64}", release[k]
                )
            )
        )
    for k in NAMES:
        require(bool(re.fullmatch(r"[\w.-]{1,128}", release[k])))
    require(type(release["revocation_generation"]) is int and release["revocation_generation"] >= 0)
    require(release["evidence_schema_sha256"] == digest(SCHEMA.encode()))
    grant = decode(raw)
    expected = dict(FIXED, **release, policy_sha256=digest(encode(release)))
    require(
        set(grant)
        == set(expected) | {"valid_from_utc", "latest_start_utc", "valid_until_utc", "rights"}
    )
    require(encode({k: grant[k] for k in expected}) == encode(expected))
    start = epoch(grant["valid_from_utc"])
    end = epoch(grant["valid_until_utc"])
    require(start <= epoch(grant["latest_start_utc"]) <= end - 180 and end - start <= 900)
    rights = grant["rights"]
    require(type(rights) is dict and set(rights) == set(VERBS))
    for verb, r in rights.items():
        require(
            set(r) == {"verb", "generation", "from", "until"}
            and r["verb"] == verb
            and r["generation"] == grant["generation"]
        )
        require(start <= epoch(r["from"]) < epoch(r["until"]) <= end)
    return grant


def transcript(rows: list[Object], *, preflight: bool = False, external: bool = False) -> None:
    """A valid hash chain alone is insufficient if an entire stage was dropped."""
    expected = [("preflight", "preflight", phase) for phase in ("before", "after", "summary")]
    if not preflight:
        expected.extend(("deny-check", "admission", p) for p in ("before", "after", "summary"))
        expected.append(("deny-check", "probes", "before"))
        expected.extend(("deny-check", "probes", "after") for _ in MATRIX)
        expected.extend(
            [
                ("deny-check", "probes", "after"),
                ("deny-check", "probes", "summary"),
                ("deny-check", "shutdown", "before"),
                ("deny-check", "shutdown", "after"),
            ]
        )
        if external:
            expected.append(("deny-check", "shutdown", "summary"))
            if rows and rows[-1]["stage"] == "result":
                require(rows[-1]["verb"] in ("stop", "fast-stop"))
                expected.append((rows[-1]["verb"], "result", "summary"))
    require([(r["verb"], r["stage"], r["phase"]) for r in rows] == expected)
    elapsed = -1
    for i, r in enumerate(rows):
        require(r["status"] == ("START" if r["phase"] == "before" else "PASS"))
        require(elapsed <= r["elapsed_ms"])
        elapsed = r["elapsed_ms"]
        if i < 3:
            require(elapsed < 15000)
        if r["stage"] == "probes":
            require(elapsed < 120000)
        if i == 7:
            require(elapsed < 45000)
        if 7 <= i < 7 + len(MATRIX):
            require(r["detail"]["probe_id"] == i - 7)
        elif r["stage"] in ("shutdown", "result") and r["phase"] == "summary":
            require(r["detail"]["closed"] is True)
        else:
            require(r["detail"] == {})


class Provider:
    def __init__(self, control: int, evidence: int, trust: int, verb: str, start: float):
        self.control, self.trust, self.verb = control, trust, verb
        self.policy = read(trust, "policy.json", trusted=True)
        raw = read(control, "grant.json")
        self.grant = g = authenticate(self.policy, raw)
        self.pin = digest(raw)
        self.generation = str(g["generation"])
        self.native = Native(self.generation, lambda: self.active(self.generation))
        self.t0 = start
        self.wall = time() - (monotonic() - start)
        self.spent = False
        if verb != "preflight":
            clock = decode(read(control, "clock.json"))
            self.t0, self.wall = clock["t0"], clock["wall"]
            require(type(self.t0) is float and type(self.wall) is float)
            require(clock == self.state())
        self.journal = Journal(
            evidence,
            dict(
                grant_sha256=self.pin,
                generation=self.generation,
                attempt_id=g["attempt_id"],
                release_id=g["release_id"],
                inventory_sha256=g["inventory_sha256"],
            ),
            self.t0,
        )
        if verb == "preflight":
            require(not self.journal.chain() and set(os.listdir(control)) == {"grant.json"})
            self.inspect(verb)
            create(control, "clock.json", encode(self.state()))
        elif verb == "deny-check":
            rows = self.journal.chain()
            transcript(rows, preflight=True)
            require(rows[-1]["stage"] == "preflight" and rows[-1]["status"] == "PASS")
        else:
            require(read(control, "spent.json") == encode(self.state()))

    def state(self) -> Object:
        return dict(
            t0=self.t0,
            wall=self.wall,
            grant_sha256=self.pin,
            generation=self.generation,
            boot_id=self.grant["boot_id"],
        )

    def facts(self, cleanup: bool = False) -> Object:
        g = self.grant
        require(read(self.trust, "policy.json", trusted=True) == self.policy)
        require(digest(read(self.control, "grant.json")) == self.pin)
        observed = decode(read(self.trust, "observer.json", trusted=True))
        keys = {
            "generation",
            "boot_id",
            "volume_id",
            "host_id",
            "inventory_sha256",
            "launcher_sha256",
        }
        require(
            set(observed)
            == keys
            | set(COUNTERS)
            | {
                "utc_ms",
                "offset_ms",
                "isolated",
                "awake",
                "ancestors_safe",
                "revocation_generation",
                "unused",
                "clock_sha256",
                "spent_sha256",
                "processes",
                "listeners",
            }
        )
        require(all(observed[k] == g[k] for k in keys))
        require(observed["ancestors_safe"] is True)
        now = time()
        require(type(observed["utc_ms"]) is int and 0 <= now * 1000 - observed["utc_ms"] < 2000)
        require(type(observed["offset_ms"]) is int and abs(observed["offset_ms"]) <= 500)
        require(abs(now - self.wall - (monotonic() - self.t0)) < 1)
        if not cleanup:
            require(observed["awake"] is True and observed["isolated"] is True)
            require(
                type(observed["revocation_generation"]) is int
                and observed["revocation_generation"] == g["revocation_generation"]
            )
            require(all(type(observed[k]) is int and observed[k] == 0 for k in COUNTERS))
        if self.verb != "preflight":
            require(read(self.control, "clock.json") == encode(self.state()))
            require(observed["clock_sha256"] == digest(encode(self.state())))
        if self.spent or self.verb in ("stop", "fast-stop", "health"):
            require(
                observed["unused"] is False
                and observed["spent_sha256"] == digest(encode(self.state()))
            )
            require(read(self.control, "spent.json") == encode(self.state()))
        return observed

    def inspect(self, verb: str) -> "Seal":
        from app.v1ctl import Seal

        cleanup = verb in ("stop", "fast-stop")
        obs = self.facts(cleanup)
        right = self.grant["rights"][verb]
        now = time()
        require(epoch(right["from"]) <= now < epoch(right["until"]))
        expires = self.t0 + epoch(right["until"]) - self.wall
        launch = verb in ("preflight", "deny-check")
        if launch:
            require(
                self.wall < epoch(self.grant["latest_start_utc"])
                and epoch(self.grant["valid_until_utc"]) - self.wall > 180
            )
            require(obs["processes"] == obs["listeners"] == 0 and obs["unused"] is True)
            require("spent.json" not in os.listdir(self.control))
            require(not listeners(self.t0 + (15 if verb == "preflight" else 45)))
        if cleanup and self.verb == verb:
            require(monotonic() < min(expires, self.t0 + (165 if verb == "stop" else 180)))
        if cleanup and self.verb == verb and obs["processes"] != 0:
            # One-way generation-bound cancellation mailbox. Only the original
            # parent owns the control channel. This process never adopts a PID.
            name = verb + ".json"
            try:
                create(self.control, name, encode(self.state()))
            except FileExistsError:
                require(read(self.control, name) == encode(self.state()))
            limit = min(expires, self.t0 + (165 if verb == "stop" else 180))
            while self.facts(cleanup=True)["processes"] != 0:
                require(monotonic() < limit)
                sleep(0.02)
        return Seal(
            self.generation,
            verb,
            expires,
            True,
            True,
            os.getuid() == os.geteuid() == 501,
            True,
            True,
            True,
            True,
            True,
            obs["unused"] is True,
            obs["awake"] is True,
            True,
            True,
            launch,
        )

    def consume_attempt(self, generation: str) -> bool:
        require(generation == self.generation and self.verb == "deny-check")
        self.inspect("deny-check")
        require(monotonic() < self.t0 + 45)
        create(self.control, "spent.json", encode(self.state()))
        self.spent = True
        # The independent ledger must acknowledge this exact spend before bind.
        until = min(self.t0 + 45, monotonic() + 2)
        while monotonic() < until:
            ledger = decode(read(self.trust, "observer.json", trusted=True))
            if ledger["unused"] is False:
                self.facts()
                return True
            sleep(0.02)
        return False

    def active(self, generation: str) -> bool:
        if any(name in os.listdir(self.control) for name in ("stop.json", "fast-stop.json")):
            return False
        if generation != self.generation or not self.spent:
            return False
        return monotonic() < min(
            self.t0 + 120,
            self.inspect("health").expires,
            self.t0 + epoch(self.grant["rights"]["deny-check"]["until"]) - self.wall,
        )

    def supervisor(self, generation: str) -> Native:
        require(generation == self.generation)
        return self.native

    def probe(self, index: int) -> None:
        method, path, status, _ = MATRIX[index]
        self.journal.append(
            self.verb,
            "probes",
            "after",
            "PASS",
            dict(
                probe_id=index,
                method=method,
                path=path,
                status=status,
                body_match=True,
                redirect=False,
            ),
        )

    def stage(self, stage: str, phase: str) -> None:
        self.journal.append(self.verb, stage, phase, "START" if phase == "before" else "PASS")
        if phase == "after" and stage in ("admission", "probes"):
            self.journal.append(self.verb, stage, "summary", "PASS")

    def record(self, verb: str, outcome: str, elapsed_ms: int) -> bool:
        if outcome != "PASS":
            self.journal.append(verb, "shutdown", "after", "UNKNOWN")
            return False
        if verb == "preflight":
            self.inspect(verb)
            require(monotonic() < self.t0 + 15)
            self.journal.append(verb, "preflight", "summary", "PASS")
            return monotonic() < self.t0 + 15
        if verb == "health":
            return monotonic() < self.t0 + 120
        end = self.t0 + (180 if verb == "fast-stop" else 165)
        require(self.native.closed(end))
        facts = self.facts(cleanup=True)
        require(facts["processes"] == facts["listeners"] == 0)
        require(all(type(facts[k]) is int and facts[k] == 0 for k in COUNTERS))
        require(facts["isolated"] is True and facts["awake"] is True)
        rows = self.journal.chain()
        transcript(rows, external=verb != "deny-check")
        require(all(r["status"] != "UNKNOWN" for r in rows))
        probes = [r["detail"] for r in rows if "probe_id" in r["detail"]]
        for detail, (method, path, status, _) in zip(probes, MATRIX, strict=True):
            require((detail["method"], detail["path"], detail["status"]) == (method, path, status))
        require([d["probe_id"] for d in probes] == list(range(len(MATRIX))))
        if verb == "deny-check":
            owner = self.native.owner
            require(owner is not None)
            detail = dict(
                {k: facts[k] for k in COUNTERS},
                closed=True,
                mode="normal",
                processes=0,
                listeners=0,
                owner_sha256=digest(repr(owner).encode()),
            )
            self.journal.append(verb, "shutdown", "summary", "PASS", detail)
        elif rows[-1]["stage"] != "result":
            require(rows[-1]["stage"] == "shutdown" and rows[-1]["phase"] == "summary")
            self.journal.append(verb, "result", "summary", "PASS", rows[-1]["detail"])
        return monotonic() < end


@contextmanager
def installed(verb: str) -> Iterator[Provider]:
    start = monotonic()
    require(
        sys.platform == "darwin"
        and os.uname().machine == "arm64"
        and sys.executable == PYTHON
        and sys.flags.isolated == sys.flags.no_site == sys.flags.dont_write_bytecode == 1
        and os.getcwd() == ROOT
    )
    require(__file__ == ROOT + "/lib/product/app/v1_denial_authority.py")
    require(os.getuid() == os.geteuid() == 501 and verb in VERBS)
    with directory(CONTROL) as c, directory(EVIDENCE) as e, directory(TRUST, trusted=True) as t:
        yield Provider(c, e, t, verb, start)
