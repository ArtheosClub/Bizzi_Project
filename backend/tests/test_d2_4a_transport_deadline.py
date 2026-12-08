"""Offline and IPv4 loopback proof for the isolated transport."""

import errno
import selectors
import socket
import ssl
import threading
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from app.services import openai_transport as transport

_HOST = "api.openai.com"
_SENTINEL = "fixture-secret-sentinel"
_REPLY = b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\n{}"


@pytest.fixture(autouse=True)
def loopback_only(monkeypatch):
    clients = []
    original = socket.socket

    class LoopbackSocket(original):
        @staticmethod
        def _assert_local(address):
            if not isinstance(address, tuple) or address[0] != "127.0.0.1":
                pytest.fail("A test attempted a non-loopback socket operation")

        def connect(self, address):
            self._assert_local(address)
            return super().connect(address)

        def connect_ex(self, address):
            self._assert_local(address)
            clients.append(self)
            return super().connect_ex(address)

        def bind(self, address):
            self._assert_local(address)
            return super().bind(address)

    def unexpected_dns(*args, **kwargs):
        pytest.fail("A test attempted system DNS")

    monkeypatch.setattr(socket, "socket", LoopbackSocket)
    monkeypatch.setattr(socket, "getaddrinfo", unexpected_dns)
    yield clients
    assert all(client.fileno() == -1 for client in clients)


@pytest.fixture
def tls_fixture(tmp_path):
    now = datetime.now(UTC)
    ca_key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "transport fixture CA")])
    ca = (
        x509.CertificateBuilder()
        .subject_name(name).issuer_name(name).public_key(ca_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=10)).not_valid_after(now + timedelta(days=10))
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .sign(ca_key, hashes.SHA256())
    )
    ca_pem = ca.public_bytes(serialization.Encoding.PEM).decode("ascii")

    def build(host, expired, version, received_sni):
        key = ec.generate_private_key(ec.SECP256R1())
        leaf = (
            x509.CertificateBuilder()
            .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, host)]))
            .issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - timedelta(days=5))
            .not_valid_after(now + timedelta(days=-1 if expired else 1))
            .add_extension(x509.SubjectAlternativeName([x509.DNSName(host)]), critical=False)
            .sign(ca_key, hashes.SHA256())
        )
        cert_path = tmp_path / "leaf.pem"
        cert_path.write_bytes(leaf.public_bytes(serialization.Encoding.PEM))
        key_path = tmp_path / "leaf.key"
        key_path.write_bytes(key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        ))
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.minimum_version = version
        context.maximum_version = version
        context.load_cert_chain(cert_path, key_path)
        context.set_servername_callback(
            lambda sock, server_name, ctx: received_sni.append(server_name),
        )
        return context

    return ca_pem, build


def _serve(listener, context, response, received, errors, mode):
    try:
        raw, _ = listener.accept()
        with raw:
            raw.settimeout(4)
            if mode == "stall_tls":
                # Wait for the client's shutdown without handing bytes to TLS.
                while raw.recv(4096):
                    pass
                return
            with context.wrap_socket(raw, server_side=True) as conn:
                wire = bytearray()
                while b"\r\n\r\n" not in wire:
                    packet = conn.recv(4096)
                    if not packet:
                        return
                    wire.extend(packet)
                head, body = bytes(wire).split(b"\r\n\r\n", 1)
                length_line, = (
                    line for line in head.split(b"\r\n") if line.startswith(b"Content-Length:")
                )
                count = int(length_line.split(b":", 1)[1])
                while len(body) < count:
                    packet = conn.recv(4096)
                    if not packet:
                        return
                    body += packet
                received.append(head + b"\r\n\r\n" + body)
                if mode == "trickle":
                    for byte in response:
                        conn.sendall(bytes((byte,)))
                        threading.Event().wait(0.08)
                else:
                    conn.sendall(response)
    except OSError as exc:
        # Trust failures and deadline-driven disconnects are observed at the client.
        errors.append(type(exc))


def _roundtrip(
    monkeypatch, tls_fixture, *, response=_REPLY, host=_HOST, expired=False,
    version=ssl.TLSVersion.TLSv1_2, mode="reply", trust=None,
):
    ca, build_context = tls_fixture
    seen_sni = []
    context = build_context(host, expired, version, seen_sni)
    received, errors = [], []
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        listener.settimeout(4)
        port = listener.getsockname()[1]
        monkeypatch.setattr(
            transport, "_lookup_host", lambda: (socket.AF_INET, ("127.0.0.1", port)),
        )
        monkeypatch.setattr(transport, "_PORT", port)
        monkeypatch.setattr(transport, "_ca_pem", lambda: ca if trust is None else trust)
        if mode in {"stall_tls", "trickle"}:
            monkeypatch.setattr(transport, "_BUDGET", 0.50)
        worker = threading.Thread(
            target=_serve, args=(listener, context, response, received, errors, mode), daemon=True,
        )
        runner = transport._Transport()
        worker.start()
        try:
            result = runner.send(b"{}", _SENTINEL)
        finally:
            runner.close()
            worker.join(timeout=5)
        assert not worker.is_alive()
    return result, received, seen_sni, errors


def test_default_refusal_has_fixed_route_and_no_trust(monkeypatch):
    assert (transport._HOST, transport._PORT, transport._PATH, transport._BUDGET) == (
        _HOST, 443, "/v1/responses", 120.0,
    )
    monkeypatch.setattr(transport, "_lookup_host", lambda: pytest.fail("DNS before trust"))
    runner = transport._Transport()
    assert runner.send(b"{}", _SENTINEL).kind == "failed_before_write"


@pytest.mark.parametrize("version", [ssl.TLSVersion.TLSv1_2, ssl.TLSVersion.TLSv1_3])
@pytest.mark.parametrize("suffix", [
    b"Content-Length: 2\r\n\r\n{}",
    b"Transfer-Encoding: chunked\r\n\r\n2\r\n{}\r\n0\r\n\r\n",
])
def test_verified_loopback_exact_bytes(monkeypatch, tls_fixture, loopback_only, version, suffix):
    assert version != ssl.TLSVersion.TLSv1_3 or ssl.HAS_TLSv1_3
    result, received, sni, errors = _roundtrip(
        monkeypatch, tls_fixture, version=version, response=b"HTTP/1.1 200 OK\r\n" + suffix,
    )
    assert (result.kind, result.status, result.body) == ("response", 200, b"{}")
    assert sni == [_HOST]
    expected = (
        f"POST /v1/responses HTTP/1.1\r\nHost: {_HOST}\r\nAuthorization: Bearer {_SENTINEL}\r\n"
        "Content-Type: application/json\r\nContent-Length: 2\r\n"
        "Accept-Encoding: identity\r\nConnection: close\r\nUser-Agent: bizzi-d4/1\r\n\r\n{}"
    ).encode()
    assert not errors and received == [expected] and len(loopback_only) == 1


@pytest.mark.parametrize("fault", ["wrong-host", "expired", "wrong-ca"])
def test_tls_refuses_before_write(monkeypatch, tls_fixture, fault):
    ca, build = tls_fixture
    trust = None
    if fault == "wrong-ca":
        cert = x509.load_pem_x509_certificate(ca.encode())
        other_key = ec.generate_private_key(ec.SECP256R1())
        trust = (
            x509.CertificateBuilder().subject_name(cert.subject).issuer_name(cert.issuer)
            .public_key(other_key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(cert.not_valid_before_utc).not_valid_after(cert.not_valid_after_utc)
            .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
            .sign(other_key, hashes.SHA256())
            .public_bytes(serialization.Encoding.PEM).decode("ascii")
        )
    result, received, _, _ = _roundtrip(
        monkeypatch, (ca, build), host="bad.invalid" if fault == "wrong-host" else _HOST,
        expired=fault == "expired", trust=trust,
    )
    assert result.kind == "failed_before_write" and not received


@pytest.mark.parametrize(("mode", "kind"), [
    ("stall_tls", "failed_before_write"), ("trickle", "uncertain"),
])
def test_loopback_deadline(monkeypatch, tls_fixture, loopback_only, mode, kind):
    result, received, _, _ = _roundtrip(monkeypatch, tls_fixture, mode=mode)
    assert result.kind == kind and result.body is None
    assert bool(received) == (mode == "trickle")
    assert len(loopback_only) == 1


@pytest.mark.parametrize("status", [301, 302, 307, 429, 500, 503])
def test_final_status_does_not_retry(monkeypatch, tls_fixture, loopback_only, status):
    answer = f"HTTP/1.1 {status} Fixture\r\nContent-Length: 0\r\n\r\n".encode()
    result, received, _, _ = _roundtrip(monkeypatch, tls_fixture, response=answer)
    assert (result.kind, result.status) == ("response", status)
    assert len(received) == len(loopback_only) == 1


def test_custody_and_environment(monkeypatch, tls_fixture, tmp_path, caplog):
    keylog = tmp_path / "wire.log"
    monkeypatch.setenv("SSLKEYLOGFILE", str(keylog))
    monkeypatch.setenv("SSL_CERT_FILE", "/nonexistent")
    monkeypatch.setenv("SSL_CERT_DIR", "/nonexistent")
    monkeypatch.setenv("HTTPS_PROXY", "http://192.0.2.1:3128")
    response = f"HTTP/1.1 200 OK\r\nContent-Length: {len(_SENTINEL)}\r\n\r\n{_SENTINEL}".encode()
    result, _, _, _ = _roundtrip(monkeypatch, tls_fixture, response=response)
    assert result.body == _SENTINEL.encode()
    assert _SENTINEL not in repr(result) + caplog.text
    assert not keylog.exists()


@pytest.mark.parametrize("wire", [
    b"http/1.1 200 OK\r\n\r\n", b"HTTP/1.1 100 Continue\r\n\r\n",
    b"HTTP/1.1 200 " + b"x" * 1024 + b"\r\n\r\n",
    b"HTTP/1.1 200 OK\r\nX: " + b"x" * 32768 + b"\r\n\r\n",
    b"HTTP/1.1 200 OK\r\n" + b"X: y\r\n" * 101 + b"\r\n",
    b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\nContent-Length: 2\r\n\r\n{}",
    b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\nTransfer-Encoding: chunked\r\n\r\n",
    b"HTTP/1.1 200 OK\r\nContent-Encoding: gzip\r\nContent-Length: 0\r\n\r\n",
    b"HTTP/1.1 200 OK\r\nContent-Length: 1048577\r\n\r\n",
    b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\n{",
    b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n2;ext\r\n{}\r\n0\r\n\r\n",
    b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n2\r\n{}xx0\r\n\r\n",
    b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n0\r\nX: trailer\r\n\r\n",
    b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n" + b"1\r\nx\r\n" * 7000,
    b"HTTP/1.1 200 OK\r\n\r\n{}",
])
def test_bounded_bad_framing(wire):
    pieces = iter(wire[i:i + 1024] for i in range(0, len(wire), 1024))
    reader = transport._Reader(lambda: next(pieces), transport._Deadline(transport.monotonic() + 2))
    with pytest.raises((transport._Refused, StopIteration)):
        transport._response(reader)


@pytest.mark.parametrize(("body", "bearer"), [
    (b"", _SENTINEL), (b"x" * 32257, _SENTINEL), (b"{}", "x\r\ny"),
])
def test_invalid_input_never_resolves(monkeypatch, tls_fixture, loopback_only, body, bearer):
    monkeypatch.setattr(transport, "_ca_pem", lambda: tls_fixture[0])
    monkeypatch.setattr(transport, "_lookup_host", lambda: pytest.fail("DNS after input refusal"))
    runner = transport._Transport()
    try:
        assert runner.send(body, bearer).kind == "failed_before_write"
        assert not loopback_only
    finally:
        runner.close()


def test_stuck_lookup_slot_and_late_result(monkeypatch, tls_fixture, loopback_only):
    entered, release, completed = threading.Event(), threading.Event(), threading.Event()
    calls = []

    def delayed():
        calls.append(True)
        entered.set()
        try:
            assert release.wait(5)
            return socket.AF_INET, ("127.0.0.1", 1)
        finally:
            completed.set()

    monkeypatch.setattr(transport, "_ca_pem", lambda: tls_fixture[0])
    monkeypatch.setattr(transport, "_lookup_host", delayed)
    monkeypatch.setattr(transport, "_BUDGET", 0.25)
    runner = transport._Transport()
    try:
        assert runner.send(b"{}", _SENTINEL).kind == "failed_before_write"
        assert entered.wait(1)
        assert runner.send(b"{}", _SENTINEL).kind == "failed_before_write"
        assert calls == [True] and not loopback_only
    finally:
        release.set()
        runner.close()
    assert completed.wait(1) and not loopback_only


def test_partial_flush_never_writes_after_deadline(monkeypatch):
    clock = [0.0]
    monkeypatch.setattr(transport, "monotonic", lambda: clock[0])
    writes = []

    class Socket:
        def send(self, data):
            writes.append(bytes(data))
            if len(writes) == 1:
                return 1
            raise BlockingIOError

    class Selector:
        def modify(self, sock, events):
            assert events == selectors.EVENT_WRITE

        def select(self, timeout):
            assert timeout == 120
            clock[0] = 120.0
            return [True]

    channel = transport._Channel(
        Socket(), Selector(), ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT), transport._Deadline(120),
    )
    channel.outgoing.write(b"fixture-encrypted-bytes")
    with pytest.raises(TimeoutError):
        channel._flush()
    assert writes == [b"fixture-encrypted-bytes", b"ixture-encrypted-bytes"]


@pytest.mark.parametrize(("error", "kind"), [
    ("dns", "failed_before_write"), ("connect", "failed_before_write"),
    ("tls", "failed_before_write"), ("write", "uncertain"), ("late_cleanup", "uncertain"),
])
def test_one_clock_and_sanitized_phase(monkeypatch, tls_fixture, error, kind):
    clock = [10.0]
    steps = []
    monkeypatch.setattr(transport, "monotonic", lambda: clock[0])
    monkeypatch.setattr(transport, "_ca_pem", lambda: tls_fixture[0])

    class Resolver:
        def lookup(self, deadline):
            assert deadline.end == pytest.approx(129.95)
            clock[0] += 20
            if error == "dns":
                raise OSError(_SENTINEL)
            return socket.AF_INET, ("127.0.0.1", 443)

        def close(self):
            pass

    class Channel:
        def __init__(self, sock, selector, context, deadline):
            self.deadline = deadline

        def proceed(self, step):
            steps.append(step)
            clock[0] += 20
            assert self.deadline.end == pytest.approx(129.95)
            self.deadline.remaining()
            if error == step:
                raise OSError(errno.ECONNRESET, _SENTINEL)

        def connect(self, address):
            self.proceed("connect")

        def handshake(self):
            self.proceed("tls")

        def write(self, request):
            self.proceed("write")

        def read(self):
            self.proceed("read")
            return _REPLY

    class LateSelector:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            if error == "late_cleanup":
                clock[0] = 130

    monkeypatch.setattr(transport, "_Resolver", Resolver)
    monkeypatch.setattr(transport, "_Channel", Channel)
    monkeypatch.setattr(transport.selectors, "DefaultSelector", LateSelector)
    runner = transport._Transport()
    try:
        result = runner.send(b"{}", _SENTINEL)
    finally:
        runner.close()
    assert result.kind == kind and result.status is None and _SENTINEL not in repr(result)
    assert bool({"write", "read"}.intersection(steps)) == (kind == "uncertain")


@pytest.mark.parametrize("cut", [0, len(b"HTTP/1.1 200 OK\r\n"), len(_REPLY) - 2])
def test_trickled_message_uses_one_deadline(monkeypatch, cut):
    clock = [0.0]
    monkeypatch.setattr(transport, "monotonic", lambda: clock[0])
    data: Iterator[tuple[int, int]] = iter(enumerate(_REPLY))

    def read():
        offset, byte = next(data)
        clock[0] += 120 if offset == cut else 1
        return bytes((byte,))

    with pytest.raises(TimeoutError):
        transport._response(transport._Reader(read, transport._Deadline(120)))
    assert clock[0] == 120 + cut


@pytest.mark.parametrize("connection_error", [0, errno.ECONNREFUSED])
def test_nonblocking_connect_checks_so_error(monkeypatch, connection_error):
    clock = [10.0]
    steps = []
    monkeypatch.setattr(transport, "monotonic", lambda: clock[0])

    class Socket:
        def setblocking(self, value):
            assert value is False
            steps.append("nonblocking")

        def connect_ex(self, address):
            assert address == ("127.0.0.1", 443)
            assert steps == ["nonblocking", "register"]
            return errno.EINPROGRESS

        def getsockopt(self, level, option):
            assert (level, option) == (socket.SOL_SOCKET, socket.SO_ERROR)
            steps.append("so_error")
            return connection_error

    class Selector:
        def register(self, sock, events):
            assert events == selectors.EVENT_WRITE
            steps.append("register")

        def modify(self, sock, events):
            assert events == selectors.EVENT_WRITE

        def select(self, timeout):
            assert timeout == 120
            steps.append("ready")
            clock[0] += 7
            return [True]

    channel = transport._Channel(
        Socket(), Selector(), ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT), transport._Deadline(130),
    )
    if connection_error:
        with pytest.raises(transport._Refused):
            channel.connect(("127.0.0.1", 443))
    else:
        channel.connect(("127.0.0.1", 443))
    assert steps == ["nonblocking", "register", "ready", "so_error"]
