"""Private descriptor-relative P6 state and hash-linked immutable events."""

import ctypes
import errno
import fcntl
import json
import os
import re
import stat
import subprocess
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from time import monotonic
from typing import Any

type Object = dict[str, Any]
FILES = ("preflight", "spent", "canary", "serving", "served", "terminal")
BASIS = {
    "custody_reads": "C01 C02 C08",
    "product_writes": "C01 C02 C08",
    "checkouts": "C03 C04 C05 C06",
    "sql": "C03 C04 C05 C06",
    "sessions": "C03 C04 C05 C06",
    "provider_calls": "C05 C06",
    "unauthorized_children": "C07",
    "violations": "C01 C02 C03 C04 C05 C06 C07 C08 C09",
}
STAGES = ("preflight", "admission", "probes", "shutdown", "result")
SCHEMA = "p6-evidence-v2"
LIMIT = 65536


def require(ok: bool) -> None:
    if not ok:
        raise ValueError("invalid P6 proof")


def digest(raw: bytes) -> str:
    return sha256(raw).hexdigest()


def encode(row: Object) -> bytes:
    return (json.dumps(row, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def decode(raw: bytes) -> Object:
    def unique(pairs: list[tuple[str, Any]]) -> Object:
        result: Object = {}
        for k, v in pairs:
            require(k not in result)
            result[k] = v
        return result

    row = json.loads(raw.decode("utf8"), object_pairs_hook=unique)
    require(isinstance(row, dict) and raw == encode(row))
    return unique(list(row.items()))


def acl(fd: int) -> None:
    if sys.platform != "darwin":
        raise ValueError("Darwin required")
    lib = ctypes.CDLL("/usr/lib/libSystem.B.dylib", use_errno=True)
    lib.acl_get_fd_np.argtypes = [ctypes.c_int, ctypes.c_int]
    lib.acl_get_fd_np.restype = ctypes.c_void_p
    lib.acl_to_text.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ssize_t)]
    lib.acl_to_text.restype = ctypes.c_void_p
    lib.acl_free.argtypes = [ctypes.c_void_p]
    lib.acl_free.restype = ctypes.c_int
    ctypes.set_errno(0)
    ptr = lib.acl_get_fd_np(fd, 0x100)  # ACL_TYPE_EXTENDED
    error = ctypes.get_errno()
    if not ptr:
        require(error == errno.ENOENT)
        return
    handle = ctypes.c_void_p(ptr)
    try:
        text = lib.acl_to_text(handle, None)
        require(bool(text))
        try:
            require(ctypes.string_at(text).strip() in (b"", b"!#acl 1"))
        finally:
            require(lib.acl_free(ctypes.c_void_p(text)) == 0)
    finally:
        require(lib.acl_free(handle) == 0)


def stable(info: os.stat_result) -> tuple[int, ...]:
    return (
        info.st_dev,
        info.st_ino,
        info.st_uid,
        info.st_mode,
        info.st_nlink,
        info.st_size,
        info.st_ctime_ns,
        info.st_mtime_ns,
    )


@contextmanager
def directory(path: Path, *, trusted: bool = False) -> Iterator[int]:
    require(path.is_absolute() and ".." not in path.parts)
    flags = os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY
    fd = os.open("/", flags)
    try:
        for i, part in enumerate(path.parts[1:], 1):
            nxt = os.open(part, flags, dir_fd=fd)
            os.close(fd)
            fd = nxt
            info = os.fstat(fd)
            if i < 3:
                require(info.st_uid == (501 if i == 2 else 0) and not info.st_mode & 0o022)
            else:
                mode = 0o500 if trusted and i == len(path.parts) - 1 else 0o700
                require(info.st_uid == 501 and stat.S_IMODE(info.st_mode) == mode)
                acl(fd)
            require(
                stable(info) == stable(os.stat(Path(*path.parts[: i + 1]), follow_symlinks=False))
            )
        if trusted:
            require(os.listdir(fd) == ["policy.json"])
        yield fd
    finally:
        os.close(fd)


def read(fd: int, name: str, *, trusted: bool = False) -> bytes:
    require(bool(re.fullmatch(r"[a-z0-9._-]+", name)) and name not in (".", ".."))
    handle = os.open(name, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW, dir_fd=fd)
    try:
        before = os.fstat(handle)
        require(stat.S_ISREG(before.st_mode) and before.st_nlink == 1)
        require(before.st_uid == 501)
        require(stat.S_IMODE(before.st_mode) == (0o400 if trusted else 0o600))
        acl(handle)
        data = os.read(handle, LIMIT + 1)
        require(0 < len(data) == before.st_size <= LIMIT)
        require(
            stable(before)
            == stable(os.fstat(handle))
            == stable(os.stat(name, dir_fd=fd, follow_symlinks=False))
        )
        return data
    finally:
        os.close(handle)


def create(fd: int, name: str, raw: bytes) -> None:
    require(bool(re.fullmatch(r"[a-z0-9._-]+", name)) and 0 < len(raw) <= LIMIT)
    handle = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=fd)
    try:
        require(os.write(handle, raw) == len(raw))
        os.fsync(handle)
    finally:
        os.close(handle)
    os.fsync(fd)
    require(read(fd, name) == raw)


FAILURE_STAGES = frozenset(
    "launcher installed directories ticket provider_init authenticate reference release "
    "fixtures journal controls lsof survey vacancy measure clock_check inspect create_clock "
    "dispatch consume launch health probes shutdown record".split()
)
_FAILURE_TYPES = (
    ValueError,
    TypeError,
    PermissionError,
    FileNotFoundError,
    FileExistsError,
    OSError,
    TimeoutError,
    subprocess.TimeoutExpired,
    subprocess.CalledProcessError,
    RuntimeError,
    ImportError,
    KeyboardInterrupt,
)


class Failure:
    """One invocation, with no exception object or untrusted strings retained."""

    def __init__(self, refused: type[Exception]):
        self.refused = refused
        self.pair: tuple[str, str] | None = None
        self.fd: int | None = None

    def latch(self, stage: str, error: BaseException) -> None:
        if self.pair is not None:
            return
        label = "Exception"
        if type(error) is self.refused:
            label = "Refused"
        for known in _FAILURE_TYPES:
            if type(error) is known:
                label = known.__name__
        self.pair = (stage if stage in FAILURE_STAGES else "dispatch", label)

    def report(self, verb: str, diagnostic_fd: int = 2) -> None:
        stage, label = self.pair or ("dispatch", "Refused")
        try:
            os.write(diagnostic_fd, f"P6_FAIL {stage} {label}\n".encode("ascii"))
        except OSError:
            pass
        fd = self.fd
        if fd is None or verb not in ("preflight", "deny-check", "health", "stop", "fast-stop"):
            return
        # The retained descriptor is independent of the installed() context lifetime.
        # Never wait for the journal writer or modify an existing incident.
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            name = f"failure-{verb}.json"
            require(name + ".sha256" not in os.listdir(fd))
            raw = encode(
                {
                    "schema": "p6-failure-v1",
                    "stage": stage,
                    "class": label,
                    "status": "UNKNOWN",
                    "exit": 2,
                }
            )
            create(fd, name, raw)
            create(fd, name + ".sha256", f"{digest(raw)}  {name}\n".encode("ascii"))
        finally:
            fcntl.flock(fd, fcntl.LOCK_UN)


_current: ContextVar[Failure | None] = ContextVar("p6_failure", default=None)


@contextmanager
def invocation(refused: type[Exception]) -> Iterator[Failure]:
    failure = Failure(refused)
    token = _current.set(failure)
    try:
        yield failure
    finally:
        _current.reset(token)
        if failure.fd is not None:
            os.close(failure.fd)


def retain_evidence(fd: int) -> None:
    failure = _current.get()
    if failure is not None:
        failure.fd = os.dup(fd)


@contextmanager
def boundary(stage: str) -> Iterator[None]:
    try:
        yield
    except BaseException as error:
        failure = _current.get()
        if failure is not None:
            failure.latch(stage, error)
        raise


def utc() -> str:
    return datetime.now(UTC).isoformat()


@contextmanager
def proof_dir(parent: int) -> Iterator[int]:
    fd = os.open("proof", os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY, dir_fd=parent)
    try:
        info = os.fstat(fd)
        require(info.st_uid == 501 and stat.S_IMODE(info.st_mode) == 0o700)
        acl(fd)
        yield fd
        require(
            stable(os.fstat(fd)) == stable(os.stat("proof", dir_fd=parent, follow_symlinks=False))
        )
    finally:
        os.close(fd)


class Journal:
    @boundary("journal")
    def artifacts(self) -> list[Object]:
        with proof_dir(self.fd) as fd:
            names = set(os.listdir(fd))
            require(names == {k + ".json" for k in FILES[: len(names)]} and bool(names))
            out: list[Object] = []
            for k in FILES[: len(names)]:
                item = decode(read(fd, k + ".json"))
                require(set(item) == {"pins", "key", "previous", "payload"})
                require(
                    item["pins"] == self.pins and item["key"] == k and type(item["payload"]) is dict
                )
                require(item["previous"] == (digest(encode(out[-1])) if out else None))
                out.append(item)
            return out

    @boundary("record")
    def save(self, key: str, payload: Object) -> None:
        if key == "preflight":
            os.mkdir("proof", 0o700, dir_fd=self.fd)
            os.fsync(self.fd)
            rows: list[Object] = []
        else:
            rows = self.artifacts()
        require(len(rows) < len(FILES) and FILES[len(rows)] == key)
        item = dict(
            pins=self.pins,
            key=key,
            payload=payload,
            previous=digest(encode(rows[-1])) if rows else None,
        )
        with proof_dir(self.fd) as fd:
            create(fd, key + ".json", encode(item))
        require(self.artifacts() == [*rows, item])

    def detail(self) -> Object:
        rows = self.artifacts()
        require(len(rows) == len(FILES))
        index = {r["key"]: digest(encode(r)) for r in rows}
        proof = rows[2]["payload"]
        return dict(
            closed=True,
            mode="normal",
            processes=0,
            listeners=0,
            scope="confined child successful external effects only",
            labels={k: dict(value="ENFORCED_ZERO", basis=v.split()) for k, v in BASIS.items()},
            index_sha256=digest(encode(index)),
            owner_sha256=proof["owner_sha256"],
            rows_sha256=proof["reply"]["rows_sha256"],
        )

    def __init__(self, fd: int, pins: Object, t0: float):
        self.fd, self.pins, self.t0 = fd, pins, t0
        self.started = utc()

    @boundary("journal")
    def chain(self) -> list[Object]:
        names = set(os.listdir(self.fd))
        if "proof" in names:
            self.artifacts()
            names.remove("proof")
        rows: list[Object] = []
        previous = "0" * 64
        while names:
            key = f"{len(rows):04d}.json"
            require(len(rows) < 256)
            raw = read(self.fd, key)
            row = decode(raw)
            require(row["seq"] == len(rows) and row["previous_sha256"] == previous)
            self.validate(row)
            previous = digest(raw)
            for name in [key] + ([row["stage"] + ".json"] if row["phase"] == "summary" else []):
                names.remove(name)
                names.remove(name + ".sha256")
                require(read(self.fd, name) == raw)
                require(read(self.fd, name + ".sha256") == f"{previous}  {name}\n".encode())
            rows.append(row)
        return rows

    def validate(self, row: Object) -> None:
        require(
            set(row)
            == set(self.pins)
            | set(
                "schema seq previous_sha256 verb stage phase start_utc end_utc elapsed_ms "
                "exit status detail".split()
            )
        )
        require(all(row[k] == v for k, v in self.pins.items()) and row["schema"] == SCHEMA)
        require(row["stage"] in STAGES and row["phase"] in ("before", "after", "summary"))
        require(row["verb"] in ("preflight", "deny-check", "health", "stop", "fast-stop"))
        require(row["status"] in ("UNKNOWN", "PASS", "START"))
        require(row["exit"] == (0 if row["status"] == "PASS" else 2))
        require(type(row["elapsed_ms"]) is int and 0 <= row["elapsed_ms"] <= 180000)
        require(type(row["seq"]) is int and type(row["exit"]) is int)
        for key in ("start_utc", "end_utc"):
            stamp = datetime.fromisoformat(row[key])
            require(stamp.tzinfo == UTC and stamp.isoformat() == row[key])
        require(datetime.fromisoformat(row["start_utc"]) <= datetime.fromisoformat(row["end_utc"]))
        detail = row["detail"]
        require(type(detail) is dict)
        if detail:
            if "probe_id" in detail:
                require(
                    row["stage"] == "probes"
                    and set(detail)
                    == {"probe_id", "method", "path", "status", "body_match", "redirect"}
                )
                require(type(detail["probe_id"]) is int and type(detail["status"]) is int)
                require(detail["body_match"] is True and detail["redirect"] is False)
            else:
                require(row["stage"] in ("shutdown", "result") and row["phase"] == "summary")
                require(row["status"] == "PASS" and encode(detail) == encode(self.detail()))
        elif row["stage"] in ("shutdown", "result") and row["phase"] == "summary":
            require(row["status"] != "PASS")

    @boundary("record")
    def append(
        self, verb: str, stage: str, phase: str, status: str, detail: Object | None = None
    ) -> None:
        fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            rows = self.chain()
            require(not rows or rows[-1]["stage"] != "result")
            row = dict(
                self.pins,
                schema=SCHEMA,
                verb=verb,
                stage=stage,
                phase=phase,
                seq=len(rows),
                previous_sha256=digest(encode(rows[-1])) if rows else "0" * 64,
                start_utc=self.started,
                end_utc=utc(),
                elapsed_ms=int(1000 * (monotonic() - self.t0)),
                status=status,
                exit=0 if status == "PASS" else 2,
                detail=detail or {},
            )
            self.validate(row)
            raw = encode(row)
            for name in [f"{len(rows):04d}.json"] + (
                [stage + ".json"] if phase == "summary" else []
            ):
                create(self.fd, name, raw)
                create(self.fd, name + ".sha256", f"{digest(raw)}  {name}\n".encode())
        finally:
            fcntl.flock(self.fd, fcntl.LOCK_UN)
