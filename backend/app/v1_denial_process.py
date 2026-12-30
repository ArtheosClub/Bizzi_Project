"""Denial-only supervisor boundary. Native capabilities belong to a separate release."""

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
    def deny(self, owner: Owner, deadline: float) -> None: ...
    def drain(self, owner: Owner, deadline: float) -> None: ...
    def terminate_group(self, owner: Owner, deadline: float) -> None: ...
    def closed(self, deadline: float) -> bool: ...


def _remaining(deadline: float) -> float:
    left = deadline - monotonic()
    if not 0 < left <= 180:
        raise Refused
    return left


def _probe(path: str, status: int, body: bytes, deadline: float, *, invalid: bool = False) -> None:
    if path not in ("/health", "/tasks"):
        raise Refused
    client = HTTPConnection(HOST, PORT, timeout=min(2.0, _remaining(deadline)))
    try:
        headers = {"Authorization": "Bearer invalid"} if invalid else {}
        client.request("GET", path, headers=headers)
        response = client.getresponse()
        if response.status != status or response.read(len(body) + 1) != body:
            raise Refused
        _remaining(deadline)
    finally:
        client.close()


@dataclass(frozen=True, slots=True)
class DenialProcess:
    supervisor: Supervisor
    generation: str

    def _owned(self, deadline: float, *, serving: bool) -> Owner:
        _remaining(deadline)
        owner = self.supervisor.registered()
        if (
            type(owner) is not Owner or owner.generation != self.generation
            or type(owner.pid) is not int or type(owner.birth) is not int
            or type(owner.group) is not int or owner.pid <= 1 or owner.birth <= 0
            or owner.group != owner.pid
        ):
            raise Refused
        state = self.supervisor.observe(deadline)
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

    def health(self, deadline: float) -> None:
        owner = self._owned(deadline, serving=True)
        _probe("/health", 200, HEALTH, deadline)
        if self._owned(deadline, serving=True) != owner:
            raise Refused

    def check_denials(self, deadline: float) -> None:
        owner = self._owned(deadline, serving=True)
        for invalid in (False, True):
            _probe("/tasks", 401, b"", deadline, invalid=invalid)
            if self._owned(deadline, serving=True) != owner:
                raise Refused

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
