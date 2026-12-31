"""Denial-only supervisor boundary. Only the fixed denial profile is admitted."""

from collections.abc import Callable
from dataclasses import dataclass
from http.client import HTTPConnection
from time import monotonic
from typing import Final, Protocol

from app.v1_denial import HEALTH, DenialApp, create_denial_app

HOST: Final = "127.0.0.1"
PORT: Final = 8765
SURFACE: Final = (("GET", "/health"), ("GET", "/tasks"))


class Refused(Exception):
    pass


@dataclass(frozen=True, slots=True)
class Owner:
    pid: int
    group: int
    birth: int
    generation: str


@dataclass(frozen=True, slots=True)
class Observation:
    owner: Owner
    listeners: tuple[tuple[str, int], ...]
    routes: tuple[tuple[str, str], ...]
    sessions: int


class Supervisor(Protocol):
    """Trusted, generation-scoped capabilities. No command, PID or URL from CLI.

    spawn must register ownership atomically before binding one isolated listener.
    No inherited descriptors, proxy, logs, reload, debug or external egress.
    All actions, including drain, must recheck the owned handle atomically and
    respect their monotonic deadline. closed covers children, sockets and sessions.
    """

    def spawn(self, app: DenialApp, host: str, port: int, deadline: float) -> None: ...
    def registered(self) -> Owner | None: ...
    def observe(self, deadline: float) -> Observation: ...
    def peer(self, owner: Owner, client: HTTPConnection, deadline: float) -> None: ...
    def deny(self, owner: Owner, deadline: float) -> None: ...
    def drain(self, owner: Owner, deadline: float) -> None: ...
    def terminate_group(self, owner: Owner, deadline: float) -> None: ...
    def closed(self, deadline: float) -> bool: ...


def _remaining(deadline: float) -> float:
    left = deadline - monotonic()
    if not 0 < left <= 180:
        raise Refused
    return left


NEGATIVE = (
    "/docs",
    "/openapi.json",
    "/redoc",
    "/debug",
    "/callback",
    "/docs/oauth2-redirect",
    "/tasks/",
    "/tasks/1",
    "/tasks/1/runs",
    "/business-requests",
    "/bootstrap",
    "/health/",
)
MATRIX = (
    ("GET", "/health", 200, HEALTH),
    ("GET", "/tasks", 401, b""),
    ("GET", "/tasks", 401, b""),
    *(("GET", path, 404, b"") for path in NEGATIVE),
    *(
        (method, path, 404, b"")
        for path in ("/tasks", "/health")
        for method in ("HEAD", "OPTIONS", "POST", "DELETE", "PATCH", "PUT")
    ),
    ("GET", "/%68ealth", 404, b""),
)


@dataclass(frozen=True, slots=True)
class DenialProcess:
    supervisor: Supervisor
    generation: str

    report: Callable[[int], None]
    active: Callable[[], bool]
    original: list[Owner]

    def _owned(self, deadline: float, *, serving: bool) -> Owner:
        _remaining(deadline)
        owner = self.supervisor.registered()
        if (
            type(owner) is not Owner
            or owner.generation != self.generation
            or type(owner.pid) is not int
            or type(owner.birth) is not int
            or type(owner.group) is not int
            or owner.pid <= 1
            or owner.birth <= 0
            or owner.group != owner.pid
        ):
            raise Refused
        state = self.supervisor.observe(deadline)
        if self.original and owner != self.original[0]:
            raise Refused
        if not self.original:
            self.original.append(owner)
        if state.owner != owner:
            raise Refused
        if serving and (
            state.listeners != ((HOST, PORT),) or state.routes != SURFACE or state.sessions != 0
        ):
            raise Refused
        return owner

    def launch(self, deadline: float) -> None:
        _remaining(deadline)
        if self.supervisor.closed(deadline) is not True:
            raise Refused
        self.supervisor.spawn(create_denial_app(), HOST, PORT, deadline)
        self._owned(deadline, serving=True)

    def _probe(self, index: int, deadline: float) -> None:
        expiry = min(deadline, monotonic() + 2)
        owner = self._owned(expiry, serving=True)
        method, path, status, body = MATRIX[index]
        client = HTTPConnection(HOST, PORT, timeout=_remaining(expiry))
        try:
            client.connect()
            self.supervisor.peer(owner, client, expiry)
            if client.sock is None:
                raise Refused
            client.sock.settimeout(_remaining(expiry))
            headers = {"Authorization": "Bearer invalid"} if index == 2 else {}
            client.request(method, path, headers=headers)
            response = client.getresponse()
            if (
                response.status != status
                or response.getheader("Location") is not None
                or response.getheader("Content-Length") != str(len(body))
                or response.getheader("Transfer-Encoding") is not None
                or response.read(len(body) + 1) != body
            ):
                raise Refused
        finally:
            client.close()
        self._owned(expiry, serving=True)
        _remaining(expiry)
        self.report(index)

    def health(self, deadline: float) -> None:
        self._probe(0, deadline)

    def check_denials(self, deadline: float) -> None:
        for index in range(1, len(MATRIX)):
            if not self.active():
                raise Refused
            self._probe(index, deadline)

    def stop(self, deadline: float, *, fast: bool) -> None:
        _remaining(deadline)
        if self.supervisor.closed(deadline) is True:
            return
        owner = self._owned(deadline, serving=False)
        self.supervisor.deny(owner, deadline)
        if not fast:
            # Escalation requires a separately checked fast-stop grant.
            self.supervisor.drain(owner, min(deadline, monotonic() + 10))
        if self.supervisor.closed(deadline) is not True:
            if not fast or self._owned(deadline, serving=False) != owner:
                raise Refused
            self.supervisor.terminate_group(owner, deadline)
        if self.supervisor.closed(deadline) is not True:
            raise Refused
        _remaining(deadline)
