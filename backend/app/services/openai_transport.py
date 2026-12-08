"""Isolated T-B transport. Live trust must be admitted separately."""

import errno
import ipaddress
import re
import selectors
import socket
import ssl
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import partial
from queue import Queue
from time import monotonic
from typing import Literal

_HOST = "api.openai.com"
_PORT = 443
_PATH = "/v1/responses"
_BUDGET = 120.0
_CLEANUP_RESERVE = 0.05
_IO_SIZE = 16_384
_MAX_REQUEST = 32_256
_MAX_BODY = 1_048_576
_MAX_FRAMING = 32_768
_BEARER = re.compile(r"[A-Za-z0-9._~+/-]+=*")
_HEADER = re.compile(rb"[!#$%&'*+.^_`|~0-9A-Za-z-]+")
_STATUS = re.compile(rb"HTTP/1\.1 ([2-5][0-9]{2})(?: [\x20-\x7e]*)?")

OutcomeKind = Literal["response", "failed_before_write", "uncertain"]
_Address = tuple[str, int] | tuple[str, int, int, int]


@dataclass(frozen=True, slots=True)
class TransportOutcome:
    kind: OutcomeKind
    elapsed_s: float
    status: int | None = None
    body: bytes | None = field(default=None, repr=False)


class _Refused(Exception):
    """Fixed local failure with no wire detail."""


@dataclass(slots=True)
class _Deadline:
    end: float

    def remaining(self) -> float:
        remaining = self.end - monotonic()
        if remaining <= 0:
            raise TimeoutError
        return remaining


def _lookup_host() -> tuple[int, _Address]:
    for family, _, _, _, address in socket.getaddrinfo(_HOST, _PORT, type=socket.SOCK_STREAM):
        if len(address) == 2 and isinstance(address[0], str) and isinstance(address[1], int):
            if family == socket.AF_INET:
                return family, (address[0], address[1])
        elif len(address) == 4 and family == socket.AF_INET6:
            return family, address
    raise _Refused


@dataclass(slots=True)
class _Lookup:
    done: threading.Event = field(default_factory=threading.Event)
    result: tuple[int, _Address] | None = None


def _resolve(inbox: Queue[_Lookup | None], occupied: threading.Lock) -> None:
    while (job := inbox.get()) is not None:
        try:
            job.result = _lookup_host()
        except Exception:
            # DNS exceptions can contain platform-specific text.
            job.result = None
        finally:
            occupied.release()
            job.done.set()


class _Resolver:
    def __init__(self) -> None:
        # Start outside the invocation deadline. The worker sees no sender or credentials.
        self._inbox: Queue[_Lookup | None] = Queue()
        self._occupied = threading.Lock()
        threading.Thread(
            target=_resolve, args=(self._inbox, self._occupied), daemon=True,
        ).start()

    def lookup(self, deadline: _Deadline) -> tuple[int, _Address]:
        deadline.remaining()
        if not self._occupied.acquire(blocking=False):
            raise _Refused
        job = _Lookup()
        self._inbox.put_nowait(job)
        if not job.done.wait(deadline.remaining()):
            raise TimeoutError
        deadline.remaining()
        if job.result is None:
            raise _Refused
        return job.result

    def close(self) -> None:
        # A stuck system resolver may finish later, but can neither connect nor send.
        self._inbox.put_nowait(None)


def _ca_pem() -> str | None:
    # Only the offline test supplies explicit fixture CA bytes.
    return None


def _verified_context() -> ssl.SSLContext | None:
    pem = _ca_pem()
    if pem is None:
        return None
    if not 0 < len(pem) <= _MAX_FRAMING:
        raise _Refused
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.verify_mode = ssl.CERT_REQUIRED
    context.check_hostname = True
    context.load_verify_locations(cadata=pem)
    return context


def _with_port(address: _Address) -> _Address:
    if len(address) == 2:
        return address[0], _PORT
    return address[0], _PORT, address[2], address[3]


def _numeric_address(family: int, address: _Address) -> _Address:
    ip = ipaddress.ip_address(address[0])
    if (
        (family, ip.version, len(address)) not in (
            (socket.AF_INET, 4, 2), (socket.AF_INET6, 6, 4),
        )
        or "%" in address[0]
    ):
        raise _Refused
    return _with_port(address)


class _Channel:
    def __init__(
        self,
        sock: socket.socket,
        selector: selectors.BaseSelector,
        context: ssl.SSLContext,
        deadline: _Deadline,
    ) -> None:
        self.sock = sock
        self.selector = selector
        self.deadline = deadline
        self.incoming, self.outgoing = ssl.MemoryBIO(), ssl.MemoryBIO()
        self.tls = context.wrap_bio(self.incoming, self.outgoing, server_hostname=_HOST)
        self.handshake_bytes = 0
        self.established = False

    def connect(self, address: _Address) -> None:
        self.sock.setblocking(False)
        self.selector.register(self.sock, selectors.EVENT_WRITE)
        self.deadline.remaining()
        result = self.sock.connect_ex(address)
        if result not in (0, errno.EINPROGRESS, errno.EWOULDBLOCK, errno.EINTR):
            raise _Refused
        if result:
            self._wait(selectors.EVENT_WRITE)
        self.deadline.remaining()
        if self.sock.getsockopt(socket.SOL_SOCKET, socket.SO_ERROR):
            raise _Refused

    def _wait(self, events: int) -> None:
        self.selector.modify(self.sock, events)
        if not self.selector.select(self.deadline.remaining()):
            raise TimeoutError
        self.deadline.remaining()

    def _flush(self) -> None:
        while self.outgoing.pending:
            remaining = memoryview(self.outgoing.read(_IO_SIZE))
            while remaining:
                self.deadline.remaining()
                try:
                    sent = self.sock.send(remaining)
                except BlockingIOError:
                    self._wait(selectors.EVENT_WRITE)
                    continue
                if sent <= 0:
                    raise _Refused
                remaining = remaining[sent:]

    def _receive(self) -> None:
        while True:
            self.deadline.remaining()
            try:
                wire = self.sock.recv(_IO_SIZE)
                break
            except BlockingIOError:
                self._wait(selectors.EVENT_READ)
        if not wire:
            raise _Refused
        if not self.established:
            self.handshake_bytes += len(wire)
            if self.handshake_bytes > _MAX_BODY:
                raise _Refused
        self.incoming.write(wire)

    def _drive[T](self, step: Callable[[], T]) -> T:
        while True:
            self.deadline.remaining()
            try:
                value = step()
            except ssl.SSLWantReadError:
                self._flush()
                self._receive()
            except ssl.SSLWantWriteError:
                if not self.outgoing.pending:
                    raise _Refused from None
                self._flush()
            else:
                self._flush()
                self.deadline.remaining()
                return value

    def handshake(self) -> None:
        self._drive(self.tls.do_handshake)
        self.established = True

    def write(self, request: bytes) -> None:
        for offset in range(0, len(request), _IO_SIZE):
            chunk = request[offset:offset + _IO_SIZE]
            if self._drive(partial(self.tls.write, chunk)) != len(chunk):
                raise _Refused

    def read(self) -> bytes:
        result = self._drive(lambda: self.tls.read(_IO_SIZE))
        if not result:
            raise _Refused
        return result


class _Reader:
    def __init__(self, read: Callable[[], bytes], deadline: _Deadline) -> None:
        self.read = read
        self.deadline = deadline
        self.pending = bytearray()

    def line(self, limit: int) -> bytes:
        while True:
            self.deadline.remaining()
            end = self.pending.find(b"\r\n")
            if end >= 0:
                if end + 2 > limit:
                    raise _Refused
                data = bytes(self.pending[:end])
                del self.pending[:end + 2]
                return data
            if len(self.pending) >= limit:
                raise _Refused
            self.pending.extend(self.read())

    def exact(self, count: int) -> bytes:
        while len(self.pending) < count:
            self.deadline.remaining()
            self.pending.extend(self.read())
        self.deadline.remaining()
        data = bytes(self.pending[:count])
        del self.pending[:count]
        return data


def _framing_headers(reader: _Reader) -> dict[bytes, bytes]:
    headers: dict[bytes, bytes] = {}
    framing = (b"content-length", b"transfer-encoding", b"content-encoding")
    budget = _MAX_FRAMING
    for _ in range(101):
        line = reader.line(budget)
        budget -= len(line) + 2
        if not line:
            return headers
        name, sep, value = line.partition(b":")
        if not sep or not _HEADER.fullmatch(name) or not re.fullmatch(rb"[\t\x20-\x7e]*", value):
            raise _Refused
        name = name.lower()
        if name in framing:
            if name in headers:
                raise _Refused
            headers[name] = value.strip(b" \t").lower()
    raise _Refused


def _chunks(reader: _Reader) -> bytes:
    body = bytearray()
    framing_left = _MAX_FRAMING
    while True:
        line = reader.line(min(10, framing_left))
        framing_left -= len(line) + 4
        if framing_left < 0 or not re.fullmatch(rb"[0-9a-fA-F]{1,8}", line):
            raise _Refused
        count = int(line, 16)
        if count > _MAX_BODY - len(body):
            raise _Refused
        if count:
            body.extend(reader.exact(count))
        if reader.exact(2) != b"\r\n":
            raise _Refused
        if count == 0:
            return bytes(body)


def _response(reader: _Reader) -> tuple[int, bytes]:
    match = _STATUS.fullmatch(reader.line(1024))
    if match is None:
        raise _Refused
    status = int(match[1])
    headers = _framing_headers(reader)
    encoding = headers.get(b"content-encoding", b"identity")
    length = headers.get(b"content-length")
    transfer = headers.get(b"transfer-encoding")
    if encoding != b"identity" or (length is not None and transfer is not None):
        raise _Refused
    if length is not None and not re.fullmatch(rb"[0-9]{1,7}", length):
        raise _Refused
    if status in (204, 304):
        if transfer is not None or (length is not None and int(length) != 0):
            raise _Refused
        body = b""
    elif transfer == b"chunked":
        body = _chunks(reader)
    elif length is not None and int(length) <= _MAX_BODY:
        body = reader.exact(int(length))
    else:
        raise _Refused
    if reader.pending:
        raise _Refused
    return status, body


def _request(body: bytes, bearer: str) -> bytes:
    if (
        type(body) is not bytes
        or not 1 <= len(body) <= _MAX_REQUEST
        or type(bearer) is not str
        or not 1 <= len(bearer) <= 512
        or not _BEARER.fullmatch(bearer)
    ):
        raise _Refused
    return (
        f"POST {_PATH} HTTP/1.1\r\nHost: {_HOST}\r\nAuthorization: Bearer {bearer}\r\n"
        f"Content-Type: application/json\r\nContent-Length: {len(body)}\r\n"
        "Accept-Encoding: identity\r\nConnection: close\r\nUser-Agent: bizzi-d4/1\r\n\r\n"
    ).encode("ascii") + body


class _Transport:
    def __init__(self) -> None:
        self._context = _verified_context()
        self._resolver = None if self._context is None else _Resolver()

    def close(self) -> None:
        resolver, self._resolver = self._resolver, None
        if resolver is not None:
            resolver.close()

    def send(self, body: bytes, bearer: str) -> TransportOutcome:
        start = monotonic()
        end = start + _BUDGET
        deadline = _Deadline(end - _CLEANUP_RESERVE)
        possible_send = False
        try:
            context, resolver = self._context, self._resolver
            if context is None or resolver is None:
                raise _Refused
            request = _request(body, bearer)
            family, address = resolver.lookup(deadline)
            destination = _numeric_address(family, address)
            deadline.remaining()
            with socket.socket(family, socket.SOCK_STREAM) as sock:
                with selectors.DefaultSelector() as selector:
                    channel = _Channel(sock, selector, context, deadline)
                    channel.connect(destination)
                    channel.handshake()
                    deadline.remaining()
                    # Any subsequent TLS flush may carry some of the request, including headers.
                    possible_send = True
                    channel.write(request)
                    status, reply = _response(_Reader(channel.read, deadline))
            _Deadline(end).remaining()
            return TransportOutcome("response", monotonic() - start, status, reply)
        except Exception:
            # Drop wire and exception details on every unsuccessful branch.
            kind: OutcomeKind = "uncertain" if possible_send else "failed_before_write"
            return TransportOutcome(kind, monotonic() - start)
