"""Synchronous controller measurements. No worker, network clock or fallback."""

import os
import plistlib
import re
import stat
from collections.abc import Callable
from dataclasses import asdict, dataclass
from hashlib import sha256
from pathlib import Path
from time import clock_gettime_ns, monotonic_ns, time_ns
from typing import Any

type Data = dict[str, Any]
type Command = Callable[..., str]
ROOT = Path("/Users/andrew/BizziV1/v1")
SANDBOX = "/usr/bin/sandbox-exec"
PROFILE = "packaging/p6_child.sb"
MODULE = "lib/product/app/v1_denial.py"
PROFILE_PIN = "92b61f2f2abdc8cb86e7245c25006ebe9e1fdd3df6eb8fd71d6339c616923389"


def ensure(ok: bool) -> None:
    if not ok:
        raise ValueError("unverified controller measurement")


def stable(s: os.stat_result) -> tuple[int, ...]:
    return (
        s.st_dev,
        s.st_ino,
        s.st_mode,
        s.st_nlink,
        s.st_uid,
        s.st_size,
        s.st_ctime_ns,
        s.st_mtime_ns,
    )


def file(path: Path, acl: Callable[[int], None], uid: int = 501) -> bytes:
    fd = os.open(path, os.O_NOFOLLOW | os.O_RDONLY | os.O_NONBLOCK)
    try:
        info = os.fstat(fd)
        ensure(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_uid == uid)
        ensure(not info.st_mode & (0o222 if uid else 0o022))
        if uid:
            acl(fd)
        with os.fdopen(fd, "rb", closefd=False) as src:
            data = src.read()
        ensure(
            len(data) == info.st_size
            and stable(info) == stable(os.fstat(fd)) == stable(path.lstat())
        )
        return data
    finally:
        os.close(fd)


@dataclass(frozen=True)
class Release:
    profile: bytes
    module: str
    build: str


def inventory(g: Data, acl: Callable[[int], None]) -> tuple[bytes, str]:
    # Canonical sorted relative path, mode and digest. No symlink traversal.
    tree = sha256()
    selected = {}

    def walk(path: Path) -> None:
        info = path.lstat()
        rel = path.relative_to(ROOT).as_posix()
        ensure(info.st_uid == 501 and not info.st_mode & 0o222)
        if stat.S_ISDIR(info.st_mode):
            fd = os.open(path, os.O_DIRECTORY | os.O_NOFOLLOW)
            try:
                acl(fd)
                tree.update(f"{rel}\0{info.st_mode:o}\0-\n".encode())
                for name in sorted(os.listdir(fd)):
                    walk(path / name)
                ensure(stable(info) == stable(os.fstat(fd)) == stable(path.lstat()))
            finally:
                os.close(fd)
        else:
            ensure(stat.S_ISREG(info.st_mode))
            raw = file(path, acl)
            tree.update(f"{rel}\0{info.st_mode:o}\0{sha256(raw).hexdigest()}\n".encode())
            if rel in (PROFILE, MODULE, "bin/v1ctl", "runtime/bin/python3.13"):
                selected[rel] = raw

    walk(ROOT)
    ensure(tree.hexdigest() == g["inventory_sha256"])
    for name, key in (
        ("bin/v1ctl", "launcher"),
        ("runtime/bin/python3.13", "interpreter"),
        (PROFILE, "profile"),
    ):
        ensure(sha256(selected[name]).hexdigest() == g[key + "_sha256"])
    ensure(g["profile_sha256"] == PROFILE_PIN)
    ensure(sha256(file(Path(SANDBOX), acl, 0)).hexdigest() == g["sandbox_exec_sha256"])
    return selected[PROFILE], sha256(selected[MODULE]).hexdigest()


def release(g: Data, end: float, cmd: Command, acl: Callable[[int], None]) -> Release:
    profile, module = inventory(g, acl)
    ensure(cmd(end, "/usr/sbin/sysctl", "-n", "kern.bootsessionuuid").strip() == g["boot_id"])
    host = cmd(end, "/usr/sbin/ioreg", "-rd1", "-c", "IOPlatformExpertDevice")
    ids = re.findall(r'"IOPlatformUUID" = "([^"]+)"', host)
    ensure(len(ids) == 1 and sha256(ids[0].encode()).hexdigest() == g["host_id"])
    info = plistlib.loads(cmd(end, "/usr/sbin/diskutil", "info", "-plist", str(ROOT)).encode())
    ensure(info["VolumeUUID"] == g["volume_id"])
    build = cmd(end, "/usr/bin/sw_vers", "-buildVersion").strip()
    ensure(bool(re.fullmatch("[A-Za-z0-9]+", build)))
    return Release(profile, module, build)


@dataclass(frozen=True)
class Reference:
    utc_ms: int
    monotonic_ns: int
    uncertainty_ms: int


def reference() -> Reference:
    # No authenticated offline time source is qualified under this code grant.
    # A wall-clock echo, local sidecar or NTP enabled flag cannot establish offset.
    raise ValueError("independent clock qualification required")


def fixtures(acl: Callable[[int], None]) -> str:
    """Only dedicated inert siblings. Do not follow a link to a real input."""
    root = ROOT.parent / "p6-fixtures"
    proof = sha256()
    for path in (root, root / "custody", root / "product"):
        fd = os.open(path, os.O_NOFOLLOW | os.O_RDONLY | os.O_DIRECTORY)
        try:
            info = os.fstat(fd)
            ensure(info.st_uid == 501 and stat.S_IMODE(info.st_mode) == 0o700)
            acl(fd)
            ensure(stable(info) == stable(path.lstat()))
        finally:
            os.close(fd)
    for name in ("custody/inert", "product/inert", "writable"):
        path = root / name
        fd = os.open(path, os.O_NOFOLLOW | os.O_RDONLY | os.O_NONBLOCK)
        try:
            info = os.fstat(fd)
            ensure(info.st_uid == 501 and info.st_nlink == 1 and stat.S_ISREG(info.st_mode))
            ensure(stat.S_IMODE(info.st_mode) == (0o600 if name == "writable" else 0o400))
            acl(fd)
            ensure(os.read(fd, 64) == b"P6-INERT\n" and info.st_size == 9)
            ensure(stable(info) == stable(os.fstat(fd)) == stable(path.lstat()))
            proof.update(repr(stable(info)).encode())
        finally:
            os.close(fd)
    sock = (root / "inert.sock").lstat()
    ensure(stat.S_ISSOCK(sock.st_mode) and sock.st_uid == 501 and sock.st_nlink == 1)
    proof.update(repr(stable(sock)).encode())
    ensure(os.access("/usr/bin/true", os.X_OK))
    try:
        (root / "absent").lstat()
    except FileNotFoundError:
        return proof.hexdigest()
    raise ValueError("fixture name already present")


def controls() -> None:
    # Actual-path policy query, inert DAC fixtures, port isolation and R2 are mandatory.
    raise ValueError("native controls not qualified")


def uptime() -> int:
    # Darwin CLOCK_UPTIME_RAW vs CLOCK_MONOTONIC_RAW (includes sleep).
    return clock_gettime_ns(4) - clock_gettime_ns(8)


@dataclass(frozen=True)
class Sample:
    generation: str
    boot_id: str
    profile_sha256: str
    clock_sha256: str | None
    spent_sha256: str | None
    sample_monotonic_ns: int
    utc_ms: int
    offset_ms: int
    uncertainty_ms: int
    awake: bool
    processes: int
    listeners: int
    build: str
    sleep_ns: int

    def data(self) -> Data:
        return asdict(self)


def validate(s: Sample, now: int, wall: int) -> None:
    for n in (
        s.sample_monotonic_ns,
        s.utc_ms,
        s.offset_ms,
        s.uncertainty_ms,
        s.processes,
        s.listeners,
        s.sleep_ns,
    ):
        ensure(type(n) is int)
    ensure(0 <= now - s.sample_monotonic_ns < 2_000_000_000 and 0 <= wall - s.utc_ms < 2000)
    ensure(s.uncertainty_ms >= 0 and abs(s.offset_ms) + s.uncertainty_ms <= 500)
    ensure(s.awake is True and s.processes in (0, 1) and s.listeners in (0, 1))


def measure(
    g: Data,
    live: Release,
    clock: str | None,
    spent: str | None,
    end: float,
    cmd: Command,
    listeners: int,
) -> Sample:
    ref = reference()
    assertions = cmd(end, "/usr/bin/pmset", "-g", "assertions")
    awake = bool(re.search(r"(?m)^\s*PreventSystemSleep\s+1\s*$", assertions))
    listing = cmd(end, "/bin/ps", "-axo", "pid=,command=").splitlines()
    ensure(len(listing) > 1)
    children = [
        line
        for line in listing
        if str(ROOT / "runtime/bin/python3.13") in line and "v1_denial_native import child" in line
    ]
    now = monotonic_ns()
    wall = time_ns() // 1000000
    ensure(0 <= now - ref.monotonic_ns < 2_000_000_000)
    offset = wall - ref.utc_ms - (now - ref.monotonic_ns) // 1000000
    sample = Sample(
        g["generation"],
        g["boot_id"],
        g["profile_sha256"],
        clock,
        spent,
        now,
        wall,
        offset,
        ref.uncertainty_ms,
        awake,
        len(children),
        listeners,
        live.build,
        uptime(),
    )
    validate(sample, monotonic_ns(), time_ns() // 1000000)
    return sample
