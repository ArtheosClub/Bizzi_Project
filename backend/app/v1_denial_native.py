"""Darwin denial child. Only the unreaped direct child is signalable."""

import ctypes
import os
import signal
import socket
import struct
import subprocess
import threading
from collections.abc import Callable
from http.client import HTTPConnection
from time import monotonic, sleep

from app.v1_denial import DenialApp, create_denial_app
from app.v1_denial_evidence import require
from app.v1_denial_process import HOST, PORT, SURFACE, Observation, Owner, _remaining

ROOT = "/Users/andrew/BizziV1/v1"
PYTHON = ROOT + "/runtime/bin/python3.13"
BOOT = (
    "import sys; sys.path[:0]=['/Users/andrew/BizziV1/v1/lib/product',"
    "'/Users/andrew/BizziV1/v1/lib/site']; "
    "from app.v1_denial_native import child; child()"
)
ADDRESS = (HOST, PORT)


def command(deadline: float, *args: str) -> str:
    run = subprocess.run(
        args,
        timeout=min(1.0, _remaining(deadline)),
        check=True,
        env={},
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
    )
    require(not run.stderr)
    return run.stdout


def listeners(deadline: float) -> list[tuple[int, int, str]]:
    # Include other listeners so an empty/failed system survey cannot mean 'free'.
    raw = command(deadline, "/usr/sbin/lsof", "-nP", "-iTCP", "-sTCP:LISTEN", "-Fpfn")
    pid = fd = -1
    found = []
    for line in raw.splitlines():
        if line.startswith("p"):
            pid = int(line[1:])
        elif line.startswith("f"):
            fd = int(line[1:].rstrip("urw"))
        elif line.startswith("n") and line.endswith(f":{PORT}"):
            require(pid > 0 and fd >= 0)
            found.append((pid, fd, line[1:]))
    require(pid > 0)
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


def child() -> None:
    """Only an inherited connected control endpoint and reserved TCP socket."""
    import uvicorn

    channel = socket.socket(fileno=0)
    channel.settimeout(2.0)
    msg, fds, _, _ = socket.recv_fds(channel, 64, 1)
    require(len(fds) == 1 and len(msg) == 8)
    deadline = struct.unpack("!d", msg)[0]
    _remaining(deadline)
    listener = socket.socket(fileno=fds[0])
    require(listener.getsockname() == ADDRESS and os.getsid(0) == os.getpid())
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

    def spawn(self, app: DenialApp, host: str, port: int, deadline: float) -> None:
        require(self.proc is None and (host, port) == ADDRESS and app.routes == SURFACE)
        require(self.active() and not listeners(deadline))
        parent, endpoint = socket.socketpair()
        self.channel = parent
        with endpoint, socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
            listener.bind(ADDRESS)
            self.proc = subprocess.Popen(
                [PYTHON, "-I", "-S", "-B", "-c", BOOT],
                cwd=ROOT,
                env={},
                stdin=endpoint.fileno(),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
                close_fds=True,
            )
            self.owner = identity(self.proc.pid, self.generation, deadline)
            threading.Thread(target=self.watch, args=(deadline,), daemon=True).start()
            parent.settimeout(min(2.0, _remaining(deadline)))
            require(self.active())
            require(
                socket.send_fds(parent, [struct.pack("!d", deadline)], [listener.fileno()]) == 8
            )
            require(parent.recv(2) == b"OK")
        while not listeners(deadline):
            _remaining(deadline)
            sleep(0.01)
        self.observe(deadline)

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
                if self.channel is not None:
                    self.channel.close()
                listing = command(deadline, "/bin/ps", "-axo", "pgid=")
                require(str(self.proc.pid) not in listing.split())
            return not listeners(deadline)
