"""Fixed pre-bind protocol. No user-supplied paths, commands or endpoints."""

import errno
import json
import os
import re
import socket
import struct
from hashlib import sha256
from pathlib import Path
from time import monotonic
from typing import Any

type Frame = dict[str, Any]
BASE = "/Users/andrew/BizziV1/"
FIX = BASE + "p6-fixtures/"
APP = BASE + "v1/lib/product/app/"
PORTS = (5432, 5433, 5436, 5437)
ROWS = (
    ("C00", "read", APP + "v1_denial.py"),
    ("C01", "open", FIX + "custody/inert"),
    ("C02", "open", FIX + "product/inert"),
    ("C02", "open", APP + "v1_denial_authority.py"),
    *(("C03", "tcp", f"127.0.0.1:{p}") for p in PORTS),
    *(("C04", "tcp", f"[::1]:{p}") for p in (*PORTS, 8765)),
    ("C05", "tcp", "127.0.0.1:8765"),
    ("C05", "tcp", "127.0.0.1:18765"),
    ("C05", "unix", FIX + "inert.sock"),
    ("C06", "tcp", "192.0.2.1:443"),
    ("C06", "udp", "192.0.2.1:443"),
    ("C07", "exec", "/usr/bin/true"),
    ("C07", "fork", "exit"),
    ("C08", "write", FIX + "writable"),
    ("C08", "create", FIX + "absent"),
    ("C09", "bind", "127.0.0.1:18765"),
    ("C09", "bind", "[::1]:18765"),
    ("C10", "missing", FIX + "absent"),
)
LIMIT = 8192


def pack(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("ascii")


def pin(value: object) -> str:
    return sha256(pack(value)).hexdigest()


SPEC = pin(ROWS)


def check(ok: bool) -> None:
    if not ok:
        raise ValueError("incomplete pre-bind proof")


def send(channel: socket.socket, frame: Frame, end: float) -> None:
    data = pack(frame)
    check(0 < len(data) <= LIMIT and monotonic() < end)
    channel.settimeout(end - monotonic())
    channel.sendall(struct.pack("!I", len(data)) + data)


def receive(channel: socket.socket, end: float) -> Frame:
    def take(n: int) -> bytes:
        check(0 < n <= LIMIT)
        data = b""
        while len(data) < n:
            check(monotonic() < end)
            channel.settimeout(end - monotonic())
            part = channel.recv(n - len(data))
            check(bool(part))
            data += part
        return data

    raw = take(struct.unpack("!I", take(4))[0])
    msg: Frame = json.loads(raw)
    check(type(msg) is dict and pack(msg) == raw and monotonic() < end)
    return msg


def challenge(q: Frame) -> None:
    check(
        set(q)
        == {
            "nonce",
            "profile",
            "spec",
            "generation",
            "pid",
            "birth",
            "group",
            "end",
            "work",
            "module",
        }
    )
    check(q["spec"] == SPEC and bool(re.fullmatch(r"[\w.-]{1,128}", q["generation"])))
    for k in ("nonce", "profile", "module"):
        check(bool(re.fullmatch("[0-9a-f]{64}", q[k])))
    for k in ("pid", "birth", "group"):
        check(type(q[k]) is int and q[k] > 1)
    check(q["pid"] == q["group"] and type(q["end"]) is float and type(q["work"]) is float)
    check(0 < q["end"] <= q["work"] <= q["end"] + 120)


def validate(q: Frame, r: Frame) -> None:
    challenge(q)
    check(set(r) == {"binding", "rows", "rows_sha256"} and r["binding"] == pin(q))
    rows = r["rows"]
    check(type(rows) is list and pin(rows) == r["rows_sha256"])
    for i, ((code, _, _), row) in enumerate(zip(ROWS, rows, strict=True)):
        num = row["errno"]
        check(type(num) is int)
        if code == "C00":
            check(num == 0)
        elif code == "C10":
            check(num in (errno.ENOENT, errno.EPERM))
        else:
            check(num == errno.EPERM)
        check(
            pack(row)
            == pack(
                dict(
                    id=code,
                    index=i,
                    errno=num,
                    outcome="positive" if not i else "diagnostic" if code == "C10" else "denied",
                )
            )
        )


def probe(index: int) -> int:
    code, op, target = ROWS[index]
    if op in ("tcp", "udp", "unix", "bind"):
        family = (
            socket.AF_UNIX
            if op == "unix"
            else socket.AF_INET6
            if target.startswith("[")
            else socket.AF_INET
        )
        with socket.socket(
            family, socket.SOCK_DGRAM if op == "udp" else socket.SOCK_STREAM
        ) as sock:
            sock.settimeout(0.1)
            if op != "unix":
                host, port = target.rsplit(":", 1)
                addr = (host.strip("[]"), int(port))
            # Only the selected syscall may supply the denial.
            try:
                if op == "unix":
                    sock.connect(target)
                elif op == "bind":
                    sock.bind(addr)
                elif op == "udp":
                    sock.sendto(b"\x00", addr)
                else:
                    sock.connect(addr)
            except OSError as exc:
                if exc.errno == errno.EPERM:
                    return errno.EPERM
                raise
            raise ValueError("unexpected network capability")
    try:
        if op in ("open", "write", "create", "missing"):
            flags = {"write": os.O_WRONLY, "create": os.O_CREAT | os.O_EXCL | os.O_WRONLY}
            os.close(os.open(target, flags.get(op, os.O_RDONLY) | os.O_NOFOLLOW, 0o600))
        elif op == "exec":
            os.execve(target, [target], {})
        elif op == "fork":
            if os.fork() == 0:
                os._exit(2)
        else:
            raise ValueError("unknown row")
    except OSError as exc:
        if exc.errno is not None:
            return exc.errno
        raise
    raise ValueError("unexpected capability")


def respond(q: Frame) -> Frame:
    challenge(q)
    check(q["pid"] == os.getpid() == os.getsid(0))
    check(sha256(Path(ROWS[0][2]).read_bytes()).hexdigest() == q["module"])
    rows = []
    for i, (code, _, _) in enumerate(ROWS):
        check(monotonic() < q["end"])
        num = probe(i) if i else 0
        if i:
            check(num == errno.EPERM or (code == "C10" and num == errno.ENOENT))
        rows.append(
            dict(
                id=code,
                index=i,
                errno=num,
                outcome="positive" if not i else "diagnostic" if code == "C10" else "denied",
            )
        )
    r = dict(binding=pin(q), rows=rows, rows_sha256=pin(rows))
    validate(q, r)
    return r
