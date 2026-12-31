"""Private descriptor-relative P6 state and hash-linked immutable events."""

import ctypes
import fcntl
import json
import os
import re
import stat
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from time import monotonic
from typing import Any

type Object = dict[str, Any]
COUNTERS = (
    "custody_reads",
    "checkouts",
    "sql",
    "product_writes",
    "provider_calls",
    "unauthorized_children",
    "sessions",
    "violations",
)
STAGES = ("preflight", "admission", "probes", "shutdown", "result")
SCHEMA = "p6-evidence-v1"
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
    lib = ctypes.CDLL("/usr/lib/libSystem.B.dylib")
    lib.acl_get_fd_np.restype = ctypes.c_void_p
    ptr = lib.acl_get_fd_np(fd, 0x100)  # ACL_TYPE_EXTENDED
    if not ptr:
        raise ValueError("unavailable ACL")
    handle = ctypes.c_void_p(ptr)
    try:
        # Only an empty ACL is admissible on private objects.
        lib.acl_to_text.restype = ctypes.c_void_p
        text = lib.acl_to_text(handle, None)
        require(bool(text))
        try:
            require(ctypes.string_at(text).strip() in (b"", b"!#acl 1"))
        finally:
            lib.acl_free(ctypes.c_void_p(text))
    finally:
        lib.acl_free(handle)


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
            if trusted:
                require(info.st_uid == 0 and not info.st_mode & 0o022)
                acl(fd)
            elif i < 3:
                require(info.st_uid == (501 if i == 2 else 0) and not info.st_mode & 0o022)
                # macOS home can have a deny-delete ACE. Release observer must
                # attest the ancestor chain, including absence of write grants.
            else:
                require(info.st_uid == 501 and stat.S_IMODE(info.st_mode) == 0o700)
                acl(fd)
        yield fd
    finally:
        os.close(fd)


def read(fd: int, name: str, *, trusted: bool = False) -> bytes:
    require(bool(re.fullmatch(r"[a-z0-9._-]+", name)) and name not in (".", ".."))
    handle = os.open(name, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW, dir_fd=fd)
    try:
        before = os.fstat(handle)
        require(stat.S_ISREG(before.st_mode) and before.st_nlink == 1)
        require(before.st_uid == (0 if trusted else 501))
        require(stat.S_IMODE(before.st_mode) == (0o444 if trusted else 0o600))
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


def utc() -> str:
    return datetime.now(UTC).isoformat()


class Journal:
    def __init__(self, fd: int, pins: Object, t0: float):
        self.fd, self.pins, self.t0 = fd, pins, t0
        self.started = utc()

    def chain(self) -> list[Object]:
        names = set(os.listdir(self.fd))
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
                require(
                    set(detail)
                    == set(COUNTERS) | {"owner_sha256", "closed", "mode", "listeners", "processes"}
                )
                require(
                    detail["mode"] == "normal"
                    and bool(re.fullmatch("[a-f0-9]{64}", detail["owner_sha256"]))
                )
                require(all(type(detail[k]) is int and detail[k] == 0 for k in COUNTERS))
                require(
                    detail["closed"] is True and detail["listeners"] == detail["processes"] == 0
                )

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
