"""Darwin denial child. Only the unreaped direct child is signalable."""

import ctypes
import ipaddress
import os
import re
import secrets
import signal
import socket
import struct
import subprocess
import threading
from collections.abc import Callable
from http.client import HTTPConnection
from time import monotonic, sleep

from app.v1_denial import DenialApp, create_denial_app
from app.v1_denial_canary import SPEC as SPEC
from app.v1_denial_canary import receive, respond, send
from app.v1_denial_canary import validate as validate
from app.v1_denial_evidence import Object, boundary, digest, require
from app.v1_denial_process import HOST, PORT, SURFACE, Observation, _remaining
from app.v1_denial_process import Owner as Owner

SANDBOX = "/usr/bin/sandbox-exec"
ROOT = "/Users/andrew/BizziV1/v1"
PYTHON = ROOT + "/runtime/bin/python3.13"
BOOT = (
    "import sys; sys.path[:0]=['/Users/andrew/BizziV1/v1/lib/product',"
    "'/Users/andrew/BizziV1/v1/lib/site']; "
    "from app.v1_denial_native import child; child()"
)
ADDRESS = (HOST, PORT)


def command(deadline: float, *args: str, closure: bool = False) -> str:
    run = subprocess.run(
        args,
        timeout=min(1.0, _remaining(deadline)),
        check=True,
        env={},
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=not closure,
    )
    require(not run.stderr)
    if closure:
        require(0 < len(run.stdout) <= 4_000_000)
        return bytes(run.stdout).decode("ascii")
    return str(run.stdout)


@boundary("lsof")
def listeners(deadline: float) -> list[tuple[int, int, str]]:
    # Validate unrelated groups too. Here 8765 can be a live, owned listener.
    raw = command(deadline, "/usr/sbin/lsof", "-nP", "-iTCP", "-sTCP:LISTEN", "-Fpfn")
    require(0 < len(raw) < 4_000_000 and raw.endswith("\n"))
    pid = fd = -1
    complete = False
    found = []
    for line in raw[:-1].split("\n"):
        if re.fullmatch(r"p[1-9][0-9]*", line):
            require(fd < 0 and (pid < 0 or complete))
            pid, complete = int(line[1:]), False
        elif re.fullmatch(r"f[0-9]+[urw]?", line):
            require(pid > 0 and fd < 0)
            fd = int(line[1:].rstrip("urw"))
        else:
            require(fd >= 0 and line.startswith("n"))
            host, sep, number = line[1:].rpartition(":")
            require(sep == ":" and bool(re.fullmatch("[0-9]{1,5}", number)))
            if host.startswith("[") and host.endswith("]"):
                require(bool(re.fullmatch(r"[0-9A-Fa-f:.]+(?:%[A-Za-z0-9_.-]+)?", host[1:-1])))
                ipaddress.IPv6Address(host[1:-1])
            elif host != "*":
                ipaddress.IPv4Address(host)
            require(0 < int(number) <= 65535)
            if int(number) == PORT:
                found.append((pid, fd, line[1:]))
            fd, complete = -1, True
    require(complete and fd < 0)
    return found


def identity(pid: int, generation: str, deadline: float) -> Owner:
    lib = ctypes.CDLL("/usr/lib/libproc.dylib")
    data = ctypes.create_string_buffer(136)
    require(lib.proc_pidinfo(pid, 3, 0, data, 136) == 136)
    actual, parent, uid = struct.unpack_from("=III", data, 12)
    sec, usec = struct.unpack_from("=QQ", data, 120)
    require((actual, parent, uid) == (pid, os.getpid(), 501) and pid > 1 and sec > 0)
    require(os.getpgid(pid) == os.getsid(pid) == pid)
    listing = command(deadline, "/bin/ps", "-axo", "pid=,ppid=,pgid=")
    members = [tuple(map(int, line.split())) for line in listing.splitlines()]
    require([p for p, pp, g in members if g == pid or pp == pid] == [pid])
    return Owner(pid, pid, sec * 1_000_000 + usec, generation)


def sockets(pid: int) -> dict[int, tuple[int, int, int]]:
    """Darwin arm64 proc_info.h. Check ABI, IPv4 TCP ports and kernel generation."""
    lib = ctypes.CDLL("/usr/lib/libproc.dylib")
    listing = ctypes.create_string_buffer(8192)
    size = lib.proc_pidinfo(pid, 1, 0, listing, len(listing))
    require(0 < size < len(listing) and size % 8 == 0)
    result = {}
    for fd, kind in struct.iter_unpack("=iI", listing.raw[:size]):
        if kind != 2:
            continue
        buf = ctypes.create_string_buffer(2048)
        require(lib.proc_pidfdinfo(pid, fd, 3, buf, len(buf)) >= 328)
        family = struct.unpack_from("=i", buf, 184)[0]
        if family == socket.AF_UNIX:
            continue
        require(family == socket.AF_INET and struct.unpack_from("=i", buf, 256)[0] == 2)
        foreign, local, gen = struct.unpack_from("=IIQ", buf, 264)
        require(gen > 0 and buf.raw[324:328] == socket.inet_aton(HOST))
        result[fd] = (socket.ntohs(local), socket.ntohs(foreign), gen)
    return result


def image(pid: int) -> None:
    lib = ctypes.CDLL("/usr/lib/libproc.dylib")
    buf = ctypes.create_string_buffer(4096)
    require(lib.proc_pidpath(pid, buf, len(buf)) > 0 and buf.value == PYTHON.encode())


def startup_fds(pid: int) -> None:
    lib = ctypes.CDLL("/usr/lib/libproc.dylib")
    buf = ctypes.create_string_buffer(8192)
    n = lib.proc_pidinfo(pid, 1, 0, buf, len(buf))
    require(n == 24 and sorted(struct.iter_unpack("=iI", buf.raw[:n])) == [(0, 2), (1, 1), (2, 1)])


def child() -> None:
    channel = socket.socket(fileno=0)
    require(channel.family == socket.AF_UNIX)
    ready_end = monotonic() + 2
    channel.settimeout(_remaining(ready_end))
    channel.sendall(b"R")
    q = receive(channel, ready_end)
    send(channel, respond(q), q["end"])
    channel.settimeout(_remaining(q["end"]))
    msg, fds, flags, _ = socket.recv_fds(channel, 64, 1)
    require(len(fds) == 1 and flags == 0 and msg == bytes.fromhex(q["nonce"]))
    deadline = q["work"]
    _remaining(q["end"])
    listener = socket.socket(fileno=fds[0])
    require(listener.family == socket.AF_INET and listener.type == socket.SOCK_STREAM)
    require(listener.getsockname() == ADDRESS and os.getsid(0) == os.getpid())
    import uvicorn

    app = create_denial_app()
    require(app.routes == SURFACE)
    config = uvicorn.Config(
        app,
        host=HOST,
        port=PORT,
        loop="asyncio",
        http="h11",
        interface="asgi3",
        lifespan="off",
        ws="none",
        proxy_headers=False,
        access_log=False,
        log_config=None,
        server_header=False,
        date_header=False,
        timeout_graceful_shutdown=5,
    )
    server = uvicorn.Server(config)

    def guard() -> None:
        channel.settimeout(max(0.001, deadline - monotonic()))
        try:
            if channel.recv(1) == b"D":
                server.should_exit = True
                channel.settimeout(max(0.001, deadline + 60 - monotonic()))
                channel.recv(1)
        finally:
            os._exit(2)

    threading.Thread(target=guard, daemon=True).start()
    channel.sendall(b"OK")
    server.run(sockets=[listener])


class Native:
    def __init__(self, generation: str, active: Callable[[], bool]):
        self.controls: Callable[[str, float], Object] | None = None
        self.profile = b""
        self.module = ""
        self.startup = 0.0
        self.persist: Callable[[Object], None] | None = None
        self.generation = generation
        self.active = active
        self.owner: Owner | None = None
        self.proc: subprocess.Popen[bytes] | None = None
        self.channel: socket.socket | None = None
        self.lock = threading.RLock()
        self.finished = threading.Event()
        self.key: tuple[int, int] | None = None

    def registered(self) -> Owner | None:
        return self.owner

    def verify(self, owner: Owner, deadline: float) -> None:
        _remaining(deadline)
        with self.lock:
            proc = self.proc
            if proc is None or proc.poll() is not None:
                raise ValueError("not a direct child")
            require(self.owner == owner == identity(proc.pid, self.generation, deadline))
            _remaining(deadline)

    def handshake(self, parent: socket.socket, owner: Owner, end: float, work: float) -> None:
        require(self.persist is not None)
        q = dict(
            pid=owner.pid,
            group=owner.group,
            birth=owner.birth,
            generation=self.generation,
            nonce=secrets.token_hex(32),
            profile=digest(self.profile),
            module=self.module,
            spec=SPEC,
            end=end,
            work=work,
        )
        controls = self.controls
        if controls is None:
            raise ValueError("mandatory controls absent")
        parent.settimeout(_remaining(end))
        require(parent.recv(1) == b"R")
        self.verify(owner, end)
        image(owner.pid)
        startup_fds(owner.pid)
        require(not sockets(owner.pid) and self.active())
        before = controls("before", end)
        send(parent, q, end)
        reply = receive(parent, end)
        validate(q, reply)
        after = controls("after", end)
        self.verify(owner, end)
        image(owner.pid)
        startup_fds(owner.pid)
        require(not sockets(owner.pid) and self.active())
        if self.persist is None:
            raise ValueError("no recorder")
        self.persist(
            dict(
                challenge=q,
                reply=reply,
                controls=dict(before=before, after=after, binding=reply["binding"]),
                owner_sha256=digest(repr(owner).encode()),
            )
        )
        self.verify(owner, end)
        require(self.active() and not listeners(end))
        image(owner.pid)
        startup_fds(owner.pid)
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
            _remaining(end)
            listener.bind(ADDRESS)
            require(
                listener.getsockname() == ADDRESS
                and not listener.getsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR)
            )
            self.verify(owner, end)
            require(self.active())
            self.verify(owner, end)
            image(owner.pid)
            startup_fds(owner.pid)
            parent.settimeout(_remaining(end))
            require(
                socket.send_fds(parent, [bytes.fromhex(str(q["nonce"]))], [listener.fileno()]) == 32
            )
            parent.settimeout(_remaining(end))
            require(parent.recv(2) == b"OK")

    def spawn(self, app: DenialApp, host: str, port: int, deadline: float) -> None:
        require(self.proc is None and (host, port) == ADDRESS and app.routes == SURFACE)
        require(self.active() and not listeners(deadline))
        work = deadline
        deadline = min(work, self.startup)
        _remaining(deadline)
        profile = self.profile.decode("ascii")
        require(bool(profile) and profile.encode() == self.profile and self.persist is not None)
        parent, endpoint = socket.socketpair()
        self.channel = parent
        with endpoint:
            self.proc = subprocess.Popen(
                [SANDBOX, "-p", profile, PYTHON, "-I", "-S", "-B", "-c", BOOT],
                cwd=ROOT,
                env={},
                stdin=endpoint.fileno(),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
                close_fds=True,
            )
        try:
            self.owner = identity(self.proc.pid, self.generation, deadline)
            threading.Thread(target=self.watch, args=(work,), daemon=True).start()
            self.handshake(parent, self.owner, deadline, work)
            while not listeners(deadline):
                _remaining(deadline)
                sleep(0.01)
            self.observe(deadline)
        except Exception:
            parent.close()
            try:
                self.proc.wait(timeout=min(1.0, _remaining(work + 60)))
            except subprocess.TimeoutExpired:
                if self.owner is not None:
                    self.terminate_group(self.owner, work + 60)
            raise

    def watch(self, work: float) -> None:
        try:
            while not self.finished.wait(0.1) and monotonic() < work and self.active():
                pass
        finally:
            if not self.finished.is_set() and self.channel is not None:
                self.channel.close()  # EOF stops serving even if the controller is wedged.

    def observe(self, deadline: float) -> Observation:
        owner = self.owner
        if owner is None:
            raise ValueError("unregistered")
        self.verify(owner, deadline)
        image(owner.pid)
        rows = listeners(deadline)
        if not rows:
            return Observation(owner, (), (), 0)
        require(len(rows) == 1)
        pid, fd, name = rows[0]
        require(pid == owner.pid and name == f"{HOST}:{PORT}")
        data = sockets(pid)
        local, foreign, gen = data[fd]
        require((local, foreign) == (PORT, 0))
        if self.key is None:
            self.key = (fd, gen)
        require(self.key == (fd, gen))
        self.verify(owner, deadline)
        return Observation(owner, (ADDRESS,), SURFACE, len(data) - 1)

    def peer(self, owner: Owner, client: HTTPConnection, deadline: float) -> None:
        sock = client.sock
        if sock is None or sock.getpeername() != ADDRESS:
            raise ValueError("wrong peer")
        port = sock.getsockname()[1]
        while True:
            self.verify(owner, deadline)
            image(owner.pid)
            data = sockets(owner.pid)
            if len(data) == 2 and any(pair[:2] == (PORT, port) for pair in data.values()):
                require(self.key is not None and data[self.key[0]] == (PORT, 0, self.key[1]))
                return
            require(len(data) <= 2)
            sleep(0.005)

    def deny(self, owner: Owner, deadline: float) -> None:
        self.verify(owner, deadline)
        if self.channel is None:
            raise ValueError("no control")
        self.channel.settimeout(_remaining(deadline))
        self.channel.sendall(b"D")

    def drain(self, owner: Owner, deadline: float) -> None:
        require(self.owner == owner)
        while not self.closed(deadline):
            _remaining(deadline)
            sleep(0.02)

    def terminate_group(self, owner: Owner, deadline: float) -> None:
        with self.lock:
            self.verify(owner, deadline)
            # Unreaped singleton only. Never signal a numeric group from disk.
            os.kill(owner.pid, signal.SIGKILL)
        self.drain(owner, deadline)

    def closed(self, deadline: float) -> bool:
        with self.lock:
            if self.proc is not None:
                if self.proc.poll() is None:
                    return False
                self.finished.set()
                require(self.proc.returncode in (0, 2, -signal.SIGKILL))
                if self.channel is not None:
                    self.channel.close()
                # A successful but empty process listing cannot prove closure.
                child = self.proc.pid
                witness = (os.getpid(), os.getppid(), os.getpgrp())
                require(child > 0 and witness[0] > 0 and witness[2] > 0)
                listing = command(deadline, "/bin/ps", "-axo", "pid=,ppid=,pgid=", closure=True)
                require(listing.endswith("\n"))
                seen: set[int] = set()
                for line in listing[:-1].split("\n"):
                    require(0 < len(line) <= 128)
                    fields = [f for f in line.replace("\t", " ").split(" ") if f]
                    require(
                        len(fields) == 3 and all(len(f) <= 10 and f.isdecimal() for f in fields)
                    )
                    pid, parent, group = map(int, fields)
                    require(max(pid, parent, group) <= 2_147_483_647 and pid not in seen)
                    seen.add(pid)
                    require(child not in (pid, parent, group))
                    if pid == witness[0]:
                        require((pid, parent, group) == witness)
                require(witness[0] in seen and witness == (os.getpid(), os.getppid(), os.getpgrp()))
                _remaining(deadline)
            vacant = not listeners(deadline)
            if self.proc is not None:
                _remaining(deadline)
            return vacant
