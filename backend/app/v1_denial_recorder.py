"""Synchronous controller measurements. No worker, network clock or fallback."""

import ctypes
import ipaddress
import json
import os
import plistlib
import re
import socket
import stat
import struct
import sys
import unicodedata
from collections.abc import Callable
from contextlib import AbstractContextManager, nullcontext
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


def _volume(end: float, cmd: Command) -> str:
    root = ROOT.lstat()
    ensure(stat.S_ISDIR(root.st_mode) and root.st_uid == 501)
    ensure(ROOT.parent.lstat().st_dev == root.st_dev)
    header, row = cmd(end, "/bin/df", "-P", str(ROOT)).splitlines()
    ensure(header.startswith("Filesystem") and header.endswith("Mounted on"))
    device, blocks, used, available, capacity, mount = row.split(None, 5)
    ensure(bool(re.fullmatch(r"/dev/disk[0-9]+s[0-9]+", device)))
    ensure(all(re.fullmatch("[0-9]+", value) for value in (blocks, used, available)))
    ensure(bool(re.fullmatch("[0-9]+%", capacity)) and mount.startswith("/"))
    raw = cmd(end, "/usr/sbin/diskutil", "info", "-plist", device)
    info = plistlib.loads(raw.encode())
    ensure(isinstance(info, dict) and info["DeviceNode"] == device and info["MountPoint"] == mount)
    volume = info["VolumeUUID"]
    if not isinstance(volume, str) or not re.fullmatch(
        "[0-9A-F]{8}(?:-[0-9A-F]{4}){3}-[0-9A-F]{12}", volume
    ):
        raise ValueError("invalid volume identity")
    # APFS firmlinks need device equality, not a lexical mount prefix.
    mounted = Path(mount).lstat()
    ensure(stat.S_ISDIR(mounted.st_mode) and mounted.st_dev == root.st_dev)
    ensure(stable(root) == stable(ROOT.lstat()))
    return volume


def release(g: Data, end: float, cmd: Command, acl: Callable[[int], None]) -> Release:
    profile, module = inventory(g, acl)
    ensure(cmd(end, "/usr/sbin/sysctl", "-n", "kern.bootsessionuuid").strip() == g["boot_id"])
    host = cmd(end, "/usr/sbin/ioreg", "-rd1", "-c", "IOPlatformExpertDevice")
    ids = re.findall(r'"IOPlatformUUID" = "([^"]+)"', host)
    ensure(len(ids) == 1 and sha256(ids[0].encode()).hexdigest() == g["host_id"])
    ensure(_volume(end, cmd) == g["volume_id"])
    build = cmd(end, "/usr/bin/sw_vers", "-buildVersion").strip()
    ensure(bool(re.fullmatch("[A-Za-z0-9]+", build)))
    return Release(profile, module, build)


SNTP_ID = "sntp-n1-t5-time.apple.com"
PORTS = (5432, 5433, 5436, 5437, 8765, 18765)


def valid_hash(value: object) -> bool:
    return type(value) is str and bool(re.fullmatch("[0-9a-f]{64}", value))


def parse_sntp(stdout: bytes, stderr: bytes, status: int) -> tuple[str, int, str]:
    """Pure RC check of a captured response. Never invokes an executable."""
    ensure(type(status) is int and status == 0 and stderr == b"" and 0 < len(stdout) <= 512)
    match = re.fullmatch(
        rb"[ \t]*([+-])([0-9]+)\.([0-9]{6})[ \t]+\+/-[ \t]+([0-9]+\.[0-9]{6})"
        rb"[ \t]+time\.apple\.com[ \t]+([0-9a-fA-F.:]+)\n",
        stdout,
    )
    if not match:
        raise ValueError("invalid SNTP output")
    ipaddress.ip_address(match[5].decode("ascii"))
    us = int(match[2]) * 1000000 + int(match[3])
    ensure(us <= 1000000)
    return sha256(stdout).hexdigest(), -us if match[1] == b"-" else us, match[4].decode("ascii")


@dataclass(frozen=True)
class Reference:
    stdout_sha256: str
    offset_us: int


def reference(g: Data) -> Reference:
    """One external precheck authenticated by the RC policy ticket."""
    b = g["b4"]
    ensure(type(b) is dict and set(b) == {"version", "t1", "p1", "n1"})
    ensure(b["version"] == "B4-v1")
    t = b["t1"]
    ensure(
        type(t) is dict
        and set(t)
        == {"method", "automatic", "command", "observed_utc", "stdout_sha256", "offset_us"}
    )
    ensure(t["method"] == "T1" and t["automatic"] is True and t["command"] == SNTP_ID)
    ensure(valid_hash(t["stdout_sha256"]))
    ensure(type(t["offset_us"]) is int and abs(t["offset_us"]) <= 1000000)
    path = b["p1"]
    ensure(type(path) is dict and set(path) == {"method", "path_classes_sha256"})
    ensure(path["method"] == "P1" and valid_hash(path["path_classes_sha256"]))
    net = b["n1"]
    ensure(type(net) is dict and set(net) == {"method", "db_a_stopped", "restart_excluded"})
    ensure(
        net["method"] == "N1" and net["db_a_stopped"] is True and net["restart_excluded"] is True
    )
    return Reference(t["stdout_sha256"], t["offset_us"])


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


def path_classes(profile: bytes, custody: list[Data], product: list[Data]) -> str:
    """Offline RC predicate on supplied strings only, including reviewed aliases."""
    ensure(sha256(profile).hexdigest() == PROFILE_PIN)
    # This extractor is valid only for the reviewed, byte-pinned S01-S08 profile.
    text = profile.decode("ascii")
    ensure(text.startswith("(version 1)\n(deny default)\n"))
    selectors = re.findall(r'\((literal|subpath) "([^"]+)"\)', text)
    ensure(len(selectors) == 23)

    def parts(value: str) -> tuple[str, ...]:
        ensure(type(value) is str and value.startswith("/") and "\x00" not in value)
        if value == "/":
            return ()
        result = tuple(unicodedata.normalize("NFD", value).casefold().split("/")[1:])
        ensure(not set(result) & {"", ".", ".."})
        return result

    seen = set()
    for entries in (custody, product):
        ensure(type(entries) is list and bool(entries))
        previous = ""
        for item in entries:
            ensure(type(item) is dict and set(item) == {"kind", "path"})
            path = item["path"]
            key = parts(path)
            ensure(item["kind"] in ("file", "subtree") and path > previous and key not in seen)
            seen.add(key)
            previous = path
            for kind, allowed in selectors:
                target = parts(allowed)
                ensure(key != target)
                if kind == "subpath":
                    ensure(key[: len(target)] != target)
                if item["kind"] == "subtree":
                    ensure(target[: len(key)] != key)
    data = dict(version="P1", profile_sha256=PROFILE_PIN, custody=custody, product=product)
    return sha256(
        (json.dumps(data, sort_keys=True, separators=(",", ":")) + "\n").encode()
    ).hexdigest()


def _listeners(raw: str) -> set[int]:
    """Strict lsof -Fpfn groups. Every PID needs at least one complete fd/name pair."""
    ensure(0 < len(raw) < 4_000_000 and raw.endswith("\n"))
    ports: set[int] = set()
    group = complete = pending = False
    for line in raw[:-1].split("\n"):
        if re.fullmatch(r"p[1-9][0-9]*", line):
            ensure(not pending and (not group or complete))
            group, complete = True, False
        elif re.fullmatch(r"f[0-9]+[urw]?", line):
            ensure(group and not pending)
            pending = True
        else:
            ensure(pending and line.startswith("n"))
            host, sep, number = line[1:].rpartition(":")
            ensure(sep == ":" and bool(re.fullmatch("[0-9]{1,5}", number)))
            if host.startswith("[") and host.endswith("]"):
                ensure(bool(re.fullmatch(r"[0-9A-Fa-f:.]+(?:%[A-Za-z0-9_.-]+)?", host[1:-1])))
                ipaddress.IPv6Address(host[1:-1])
            elif host != "*":
                ipaddress.IPv4Address(host)
            port = int(number)
            ensure(0 < port <= 65535 and port not in PORTS)
            ports.add(port)
            complete, pending = True, False
    ensure(complete and not pending and bool(ports))
    return ports


def _tcp_snapshot() -> bytes:
    ensure(sys.platform == "darwin" and os.uname().machine == "arm64")
    ensure(ctypes.sizeof(ctypes.c_void_p) == 8 and os.getuid() == os.geteuid() == 501)
    read = ctypes.CDLL("/usr/lib/libSystem.B.dylib", use_errno=True).sysctlbyname
    read.argtypes = [
        ctypes.c_char_p,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_size_t),
        ctypes.c_void_p,
        ctypes.c_size_t,
    ]
    read.restype = ctypes.c_int
    buffer = ctypes.create_string_buffer(4_000_000)
    size = ctypes.c_size_t(len(buffer))
    ensure(read(b"net.inet.tcp.pcblist64", buffer, ctypes.byref(size), None, 0) == 0)
    ensure(48 < size.value < len(buffer))
    return ctypes.string_at(buffer, size.value)


def _consistent(data: bytes, visible: set[int]) -> bool:
    """Darwin arm64 26C91. The xinpgen count can exceed the caller's visible rows."""
    envelope = struct.Struct("<IIQQ")
    stride = 472  # xtcpcb64, pack(4)
    ensure(48 + stride <= len(data) < 4_000_000)
    head = envelope.unpack_from(data)
    ensure(head[0] == 24 and head == envelope.unpack_from(data, len(data) - 24))
    count, remainder = divmod(len(data) - 48, stride)
    ensure(remainder == 0 and 0 < count <= head[1])
    families = 0
    listeners: set[int] = set()
    for offset in range(24, len(data) - 24, stride):
        ensure(struct.unpack_from("<I", data, offset)[0] == stride)
        port = struct.unpack_from(">H", data, offset + 22)[0]  # inp_lport, network order
        flags = data[offset + 96]
        state = struct.unpack_from("<i", data, offset + 292)[0]
        ensure(flags in (1, 2, 3) and 0 <= state <= 10 and port != 18765)
        families |= flags
        if state == 1:  # TCPS_LISTEN
            protocol, family = struct.unpack_from("<ii", data, offset + 176)
            ensure(protocol == 6 and family in (2, 30))
            ensure(port > 0 and port not in PORTS)
            listeners.add(port)
    ensure(families == 3 and bool(visible))
    return visible <= listeners


def survey(data: bytes, visible: set[int]) -> None:
    ensure(_consistent(data, visible))


def vacancy(end: float) -> None:
    """Close each exclusive loopback pair before advancing. Never listen."""
    for port in PORTS:
        ensure(monotonic_ns() < end * 1e9)
        with (
            socket.socket(socket.AF_INET, socket.SOCK_STREAM) as v4,
            socket.socket(socket.AF_INET6, socket.SOCK_STREAM) as v6,
        ):
            v6.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
            ensure(v6.getsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY) == 1)
            for sock, family, host in (
                (v4, socket.AF_INET, "127.0.0.1"),
                (v6, socket.AF_INET6, "::1"),
            ):
                ensure(sock.family == family and not sock.get_inheritable())
                for option in (socket.SO_REUSEADDR, socket.SO_REUSEPORT):
                    ensure(sock.getsockopt(socket.SOL_SOCKET, option) == 0)
                ensure(monotonic_ns() < end * 1e9)
                sock.bind((host, port))
                ensure(sock.getsockname()[:2] == (host, port))
        ensure(monotonic_ns() < end * 1e9)


def controls(
    g: Data,
    live: Release,
    end: float,
    cmd: Command,
    phase: str = "passive",
    *,
    boundary: Callable[[str], AbstractContextManager[object]] = nullcontext,
) -> Data:
    reference(g)
    ensure(sha256(live.profile).hexdigest() == PROFILE_PIN == g["profile_sha256"])
    ensure(phase in ("passive", "before", "after"))
    start = monotonic_ns()
    ensure(start < end * 1e9)
    ensure(live.build == "26C91")
    if phase != "passive":
        with boundary("vacancy"):
            vacancy(end)
    # Only a clean but inconsistent pair may be replaced. The first deadline survives.
    limit = min(end, monotonic_ns() / 1e9 + 1.0)
    for attempt in range(2):
        with boundary("lsof"):
            ensure(monotonic_ns() < limit * 1e9)
            visible = _listeners(
                cmd(limit, "/usr/sbin/lsof", "-nP", "-iTCP", "-sTCP:LISTEN", "-Fpfn")
            )
            ensure(monotonic_ns() < limit * 1e9)
        with boundary("survey"):
            consistent = _consistent(_tcp_snapshot(), visible)
            ensure(monotonic_ns() < limit * 1e9)
            if consistent:
                break
            ensure(attempt == 0)
    finish = monotonic_ns()
    ensure(start <= finish < limit * 1e9)
    return dict(
        phase=phase,
        start_ns=start,
        end_ns=finish,
        ports=list(PORTS),
        families=[4, 6],
        listeners="clear",
        dual_bind=phase != "passive",
    )


def check_controls(row: Data, phase: str, lower: int, end: float) -> int:
    ensure(type(row) is dict)
    start, finish = row["start_ns"], row["end_ns"]
    ensure(type(start) is int and type(finish) is int and lower <= start <= finish < end * 1e9)
    expected = dict(
        phase=phase,
        start_ns=start,
        end_ns=finish,
        ports=list(PORTS),
        families=[4, 6],
        listeners="clear",
        dual_bind=True,
    )
    ensure(json.dumps(row, sort_keys=True) == json.dumps(expected, sort_keys=True))
    return int(finish)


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
    precheck_offset_us: int
    precheck_sha256: str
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
        s.precheck_offset_us,
        s.processes,
        s.listeners,
        s.sleep_ns,
    ):
        ensure(type(n) is int)
    ensure(0 <= s.sample_monotonic_ns <= now and s.utc_ms > 0)
    ensure(abs((wall - s.utc_ms) * 1000000 - (now - s.sample_monotonic_ns)) < 1000000000)
    ensure(valid_hash(s.precheck_sha256) and abs(s.precheck_offset_us) <= 1000000)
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
    ref = reference(g)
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
    sample = Sample(
        g["generation"],
        g["boot_id"],
        g["profile_sha256"],
        clock,
        spent,
        now,
        wall,
        ref.offset_us,
        ref.stdout_sha256,
        awake,
        len(children),
        listeners,
        live.build,
        uptime(),
    )
    validate(sample, monotonic_ns(), time_ns() // 1000000)
    return sample
