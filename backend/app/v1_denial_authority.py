"""Denial-only D1 authority. The outer pin comes from the independent RC ticket."""

import fcntl
import os
import re
import select
import stat
import sys
from collections.abc import Iterator
from contextlib import AbstractContextManager, contextmanager
from datetime import UTC, datetime
from pathlib import Path
from time import monotonic, sleep, time
from typing import TYPE_CHECKING

import app.v1_denial_recorder as rec
from app.v1_denial_evidence import (
    SCHEMA,
    Journal,
    Object,
    acl,
    create,
    decode,
    digest,
    directory,
    encode,
    read,
    require,
    retain_evidence,
)
from app.v1_denial_evidence import (
    boundary as boundary,
)
from app.v1_denial_evidence import (
    invocation as invocation,
)
from app.v1_denial_native import PYTHON, ROOT, SPEC, Native, Owner, command, listeners, validate
from app.v1_denial_process import HOST, MATRIX, PORT, SURFACE

if TYPE_CHECKING:
    from app.v1ctl import Seal

HOME = Path("/Users/andrew/BizziV1")
CONTROL = HOME / "control/p6/attempt_01"
EVIDENCE = HOME / "evidence/p6/attempt_01"
TRUST = HOME / "trust/p6/attempt_01"
VERBS = ("preflight", "deny-check", "health", "stop", "fast-stop")
DIGESTS = (
    "profile_sha256",
    "canary_spec_sha256",
    "sandbox_exec_sha256",
    "interpreter_sha256",
    "answer_sha256",
    "receipt_sha256",
    "verification_sha256",
    "inventory_sha256",
    "launcher_sha256",
    "evidence_schema_sha256",
)
NAMES = ("generation", "release_id", "decision_id", "boot_id", "volume_id", "host_id")
FIXED: Object = dict(
    schema="p6-grant-v2",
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
    fields = {"b4", *DIGESTS, *NAMES, "commit", "tree", "revocation_generation", "proof_mode"}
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
    require(release["proof_mode"] == "enforcement-s" and release["canary_spec_sha256"] == SPEC)
    require(release["profile_sha256"] == rec.PROFILE_PIN)
    rec.reference(release)
    epoch(release["b4"]["t1"]["observed_utc"])
    grant = decode(raw)
    expected = dict(FIXED, **release, policy_sha256=digest(encode(release)))
    require(
        set(grant)
        == set(expected) | {"valid_from_utc", "latest_start_utc", "valid_until_utc", "rights"}
    )
    require(encode({k: grant[k] for k in expected}) == encode(expected))
    for k in ("valid_from_utc", "latest_start_utc", "valid_until_utc"):
        require(grant[k].endswith(":00Z"))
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
        require(r["from"].endswith(":00Z") and r["until"].endswith(":00Z"))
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
    @staticmethod
    @boundary("ticket")
    def ticket(end: float) -> str:
        # The operator sends exactly one frame and closes the dedicated pipe.
        require(stat.S_ISFIFO(os.fstat(0).st_mode))
        data = bytearray()
        while True:
            remaining = end - monotonic()
            require(remaining > 0)
            try:
                require(bool(select.select([0], [], [], remaining)[0]))
                require(monotonic() < end)
                part = os.read(0, 66 - len(data))
            except (InterruptedError, BlockingIOError):
                continue
            require(monotonic() < end)
            if not part:
                break
            data.extend(part)
            require(len(data) < 66)
        require(bool(re.fullmatch(rb"[a-f0-9]{64}\n", data)) and monotonic() < end)
        return data[:-1].decode("ascii")

    @boundary("provider_init")
    def __init__(
        self,
        control: int,
        evidence: int,
        trust: int,
        verb: str,
        start: float,
        external: str,
        *,
        check_only: bool = False,
    ):
        self.control, self.trust, self.verb = control, trust, verb
        require(not check_only or verb == "preflight")
        self.policy = read(trust, "policy.json", trusted=True)
        with boundary("ticket"):
            require(digest(self.policy) == external)
        raw = read(control, "grant.json")
        with boundary("authenticate"):
            self.grant = g = authenticate(self.policy, raw)
        self.pin = digest(raw)
        self.generation = str(g["generation"])
        self.native = Native(self.generation, lambda: self.active(self.generation))
        self.t0 = start
        self.wall = time() - (monotonic() - start)
        self.spent = verb not in ("deny-check", "preflight")
        self.cancelled = False
        self.sleep_base: int | None = None
        self.cleanup: dict[str, Seal] = {}
        self.proof: Object | None = None
        if verb in ("deny-check", "preflight"):
            fcntl.flock(control, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if verb != "preflight":
            with boundary("clock_check"):
                clock = decode(read(control, "clock.json"))
                self.t0, self.wall = clock["t0"], clock["wall"]
                require(type(self.t0) is float and type(self.wall) is float)
                require(encode(clock) == encode(self.state()))
        with boundary("clock_check"):
            require(epoch(g["b4"]["t1"]["observed_utc"]) < self.wall)
        with boundary("reference"):
            self.precheck = rec.reference(g)
        self.native.controls = self.controls
        with boundary("release"):
            self.live = rec.release(g, self.t0 + 180, command, acl)
        self.native.profile = self.live.profile
        self.native.module = self.live.module
        self.native.startup = self.t0 + 45
        self.native.persist = self.persist
        with boundary("fixtures"):
            self.fixtures = rec.fixtures(acl)
        self.journal = Journal(
            evidence,
            dict(
                grant_sha256=self.pin,
                controls_sha256=digest(encode(g["b4"])),
                generation=self.generation,
                attempt_id=g["attempt_id"],
                release_id=g["release_id"],
                inventory_sha256=g["inventory_sha256"],
                release_sha256=g["policy_sha256"],
                profile_sha256=g["profile_sha256"],
                canary_spec_sha256=SPEC,
                launcher_sha256=g["launcher_sha256"],
                boot_id=g["boot_id"],
                build=self.live.build,
                fixtures_sha256=self.fixtures,
            ),
            self.t0,
        )
        if verb == "preflight":
            with boundary("journal"):
                require(not self.journal.chain() and set(os.listdir(control)) == {"grant.json"})
                require("proof" not in os.listdir(evidence))
            self.controls("passive", self.t0 + 15)
            self.inspect(verb)
            if not check_only:
                with boundary("create_clock"):
                    create(control, "clock.json", encode(self.state()))
        elif verb == "deny-check":
            rows = self.journal.chain()
            transcript(rows, preflight=True)
            require(len(self.journal.artifacts()) == 1)
            self.verify_samples()
            self.controls("passive", self.t0 + 45)
            require(rows[-1]["stage"] == "preflight" and rows[-1]["status"] == "PASS")
        else:
            require(read(control, "spent.json") == encode(self.state()))

    @boundary("controls")
    def controls(self, phase: str, end: float) -> Object:
        if phase != "passive":
            require(self.spent and self.verb == "deny-check" and not self.cancelled)
        result = rec.controls(self.grant, self.live, end, command, phase, boundary=boundary)
        require(
            not self.cancelled
            and not set(os.listdir(self.control)) & {"stop.json", "fast-stop.json"}
        )
        return result

    def state(self) -> Object:
        return dict(
            t0=self.t0,
            wall=self.wall,
            grant_sha256=self.pin,
            generation=self.generation,
            boot_id=self.grant["boot_id"],
        )

    @boundary("measure")
    def facts(self, cleanup: bool = False) -> rec.Sample:
        require(os.getuid() == os.geteuid() == 501)
        require(read(self.trust, "policy.json", trusted=True) == self.policy)
        require(digest(read(self.control, "grant.json")) == self.pin)
        names = set(os.listdir(self.control))
        expected = {"grant.json"}
        state = encode(self.state())
        clock = spent = None
        if self.verb != "preflight" or "clock.json" in names:
            expected.add("clock.json")
            with boundary("clock_check"):
                require(read(self.control, "clock.json") == state)
            clock = digest(state)
        if self.spent:
            expected.add("spent.json")
            require(read(self.control, "spent.json") == state)
            spent = digest(state)
        if names & {"stop.json", "fast-stop.json"}:
            self.cancelled = True
        require(names - {"stop.json", "fast-stop.json"} == expected)
        require(cleanup or not self.cancelled)
        end = self.t0 + (
            180 if cleanup else 120 if self.spent else 15 if self.verb == "preflight" else 45
        )
        with boundary("release"):
            require(rec.release(self.grant, end, command, acl) == self.live)
        with boundary("fixtures"):
            require(rec.fixtures(acl) == self.fixtures)
        with boundary("lsof"):
            rows = listeners(end)
        if rows and self.verb == "deny-check":
            if self.proof is None or self.native.owner is None:
                raise ValueError("unattributed listener")
            self.native.verify(self.native.owner, end)
            require(rows[0][0] == self.native.owner.pid)
        sample = rec.measure(self.grant, self.live, clock, spent, end, command, len(rows))
        rec.validate(sample, int(monotonic() * 1e9), int(time() * 1000))
        # Selfcheck never persists a sample for verify_samples to revalidate.
        require(sample.generation == self.generation and sample.boot_id == self.grant["boot_id"])
        require(sample.build == self.live.build)
        require(sample.profile_sha256 == self.grant["profile_sha256"])
        require(sample.clock_sha256 == clock and sample.spent_sha256 == spent)
        self.check_time(sample)
        with boundary("clock_check"):
            if self.sleep_base is None:
                self.sleep_base = sample.sleep_ns
            require(abs(sample.sleep_ns - self.sleep_base) < 1_000_000_000)
            require(abs(time() - self.wall - (monotonic() - self.t0)) < 1)
            require(monotonic() < end)
        if not cleanup:
            require(
                not self.cancelled
                and not set(os.listdir(self.control)) & {"stop.json", "fast-stop.json"}
            )
        return sample

    @boundary("clock_check")
    def check_time(self, s: rec.Sample) -> None:
        require(s.precheck_sha256 == self.precheck.stdout_sha256)
        require(s.precheck_offset_us == self.precheck.offset_us)
        elapsed = s.sample_monotonic_ns / 1e9 - self.t0
        require(elapsed >= 0 and abs(s.utc_ms / 1000 - self.wall - elapsed) < 1)

    @boundary("record")
    def persist(self, proof: Object) -> None:
        require(self.proof is None and self.spent and self.active(self.generation))
        require(monotonic() < proof["challenge"]["end"])
        self.check_reply(proof)
        require(proof["owner_sha256"] == digest(repr(self.native.owner).encode()))
        sample = self.facts()
        require(sample.processes == 1 and not sample.listeners)
        require(proof["controls"]["after"]["end_ns"] <= sample.sample_monotonic_ns)
        self.journal.save("canary", dict(proof, sample=sample.data()))
        self.proof = proof
        self.verify_samples()

    def check_reply(self, proof: Object) -> None:
        q = proof["challenge"]
        validate(q, proof["reply"])
        owner = Owner(q["pid"], q["group"], q["birth"], q["generation"])
        require(proof["owner_sha256"] == digest(repr(owner).encode()))
        require(q["generation"] == self.generation and q["profile"] == self.grant["profile_sha256"])
        require(q["module"] == self.live.module and self.t0 < q["end"] <= self.t0 + 45)
        require(q["work"] <= self.t0 + 120)
        checks = proof["controls"]
        require(
            set(checks) == {"before", "after", "binding"}
            and checks["binding"] == proof["reply"]["binding"]
        )
        lower = rec.check_controls(checks["before"], "before", int(self.t0 * 1e9), q["end"])
        rec.check_controls(checks["after"], "after", lower, q["end"])

    def verify_samples(self) -> None:
        last = int(self.t0 * 1e9)
        state = digest(encode(self.state()))
        baseline = None
        for i, row in enumerate(self.journal.artifacts()):
            payload = row["payload"]
            if i == 2:
                require(
                    set(payload) == {"challenge", "reply", "owner_sha256", "sample", "controls"}
                )
                self.check_reply(payload)
                if self.verb == "deny-check":
                    require(payload == dict(self.proof or {}, sample=payload["sample"]))
            else:
                require(set(payload) == {"sample"})
            s = rec.Sample(**payload["sample"])
            rec.validate(s, s.sample_monotonic_ns, s.utc_ms)
            self.check_time(s)
            require(s.generation == self.generation and s.boot_id == self.grant["boot_id"])
            require(s.build == self.live.build and s.profile_sha256 == self.grant["profile_sha256"])
            require(s.clock_sha256 == state and s.spent_sha256 == (state if i else None))
            if i == 2:
                require(last <= payload["controls"]["before"]["start_ns"])
                require(payload["controls"]["after"]["end_ns"] <= s.sample_monotonic_ns)
                require(s.sample_monotonic_ns < payload["challenge"]["end"] * 1e9)
            require(last <= s.sample_monotonic_ns <= int(monotonic() * 1e9))
            last = s.sample_monotonic_ns
            if baseline is None:
                baseline = s.sleep_ns
                self.sleep_base = baseline
            require(abs(s.sleep_ns - baseline) < 1_000_000_000)
            elapsed = last / 1e9 - self.t0
            require(abs(s.utc_ms / 1000 - self.wall - elapsed) < 1)
            require(elapsed < (15, 45, 45, 45, 120, 165)[i])
            require(
                (s.processes, s.listeners) == ((0, 0), (0, 0), (1, 0), (1, 1), (1, 1), (0, 0))[i]
            )

    @boundary("inspect")
    def inspect(self, verb: str) -> "Seal":
        from app.v1ctl import Seal

        cleanup = verb in ("stop", "fast-stop")
        if cleanup and verb in self.cleanup and self.spent:
            return self.cleanup[verb]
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
            require(obs.processes == obs.listeners == 0 and obs.spent_sha256 is None)
            require("spent.json" not in os.listdir(self.control))
            with boundary("lsof"):
                require(not listeners(self.t0 + (15 if verb == "preflight" else 45)))
        if cleanup and self.verb == verb:
            require(monotonic() < min(expires, self.t0 + (165 if verb == "stop" else 180)))
        if (
            cleanup
            and self.verb == verb
            and (obs.processes != 0 or "shutdown.json" not in os.listdir(self.journal.fd))
        ):
            # One-way generation-bound cancellation mailbox. Only the original
            # parent owns the control channel. This process never adopts a PID.
            name = verb + ".json"
            try:
                create(self.control, name, encode(self.state()))
            except FileExistsError:
                require(read(self.control, name) == encode(self.state()))
            limit = min(expires, self.t0 + (165 if verb == "stop" else 180))
            while self.facts(cleanup=True).processes != 0:
                require(monotonic() < limit)
                sleep(0.02)
        seal = Seal(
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
            obs.spent_sha256 is None,
            obs.awake is True,
            True,
            True,
            launch,
        )

        if cleanup and self.verb == "deny-check":
            self.cleanup[verb] = seal
        return seal

    @boundary("consume")
    def consume_attempt(self, generation: str) -> bool:
        require(generation == self.generation and self.verb == "deny-check")
        self.inspect("deny-check")
        self.controls("passive", self.t0 + 45)
        require(monotonic() < self.t0 + 45)
        create(self.control, "spent.json", encode(self.state()))
        self.spent = True
        self.journal.save("spent", dict(sample=self.facts().data()))
        self.verify_samples()
        return True

    def active(self, generation: str) -> bool:
        if any(name in os.listdir(self.control) for name in ("stop.json", "fast-stop.json")):
            self.cancelled = True
            return False
        if self.cancelled or generation != self.generation or not self.spent:
            return False
        return monotonic() < min(
            self.t0 + 120,
            self.inspect("health").expires,
            self.t0 + epoch(self.grant["rights"]["deny-check"]["until"]) - self.wall,
        )

    def supervisor(self, generation: str) -> Native:
        require(generation == self.generation)
        return self.native

    @boundary("probes")
    def probe(self, index: int) -> None:
        if index == 0:
            self.journal.save("serving", dict(sample=self.facts().data()))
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

    @boundary("record")
    def stage(self, stage: str, phase: str) -> None:
        if stage == "probes" and phase == "after":
            self.journal.save("served", dict(sample=self.facts().data()))
        self.journal.append(self.verb, stage, phase, "START" if phase == "before" else "PASS")
        if phase == "after" and stage in ("admission", "probes"):
            self.journal.append(self.verb, stage, "summary", "PASS")

    @boundary("record")
    def record(self, verb: str, outcome: str, elapsed_ms: int) -> bool:
        if outcome != "PASS":
            self.journal.append(verb, "shutdown", "after", "UNKNOWN")
            return False
        if verb == "preflight":
            require("proof" not in os.listdir(self.journal.fd))
            self.controls("passive", self.t0 + 15)
            self.inspect(verb)
            require(monotonic() < self.t0 + 15)
            self.journal.save("preflight", dict(sample=self.facts().data()))
            self.verify_samples()
            self.journal.append(verb, "preflight", "summary", "PASS")
            return monotonic() < self.t0 + 15
        if verb == "health":
            return monotonic() < self.t0 + 120
        end = self.t0 + (180 if verb == "fast-stop" else 165)
        require(self.native.closed(end))
        facts = self.facts(cleanup=True)
        require(facts.processes == facts.listeners == 0)
        if verb == "deny-check":
            require(not self.cancelled and self.proof is not None and monotonic() < end)
            require(self.native.proc is not None and self.native.proc.returncode == 0)
            self.journal.save("terminal", dict(sample=facts.data()))
        self.verify_samples()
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
            detail = self.journal.detail()
            require(detail["owner_sha256"] == digest(repr(owner).encode()))
            self.journal.append(verb, "shutdown", "summary", "PASS", detail)
        elif rows[-1]["stage"] != "result":
            require(rows[-1]["stage"] == "shutdown" and rows[-1]["phase"] == "summary")
            self.journal.append(verb, "result", "summary", "PASS", rows[-1]["detail"])
        return monotonic() < end


@contextmanager
def _prepare(verb: str, *, check_only: bool) -> Iterator[Provider]:
    with boundary("installed"):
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
    with boundary("directories"), directory(CONTROL) as c, directory(EVIDENCE) as e:
        if not check_only:
            retain_evidence(e)
        with directory(TRUST, trusted=True) as t:
            yield Provider(c, e, t, verb, start, Provider.ticket(start + 1), check_only=check_only)


def installed(verb: str) -> AbstractContextManager[Provider]:
    return _prepare(verb, check_only=False)


def selfcheck() -> None:
    from app.v1ctl import check_preflight

    with _prepare("preflight", check_only=True) as provider:
        check_preflight(provider)
