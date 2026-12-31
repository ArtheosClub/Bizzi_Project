import asyncio
import builtins
import socket

import pytest

from app import v1_denial as denial


def _request(app, path, method="GET", headers=(), raw=None):
    sent = []

    async def send(event):
        sent.append(event)

    async def receive():
        raise AssertionError("request body consumed")

    asyncio.run(app({"type": "http", "path": path, "method": method,
                     "raw_path": path.encode() if raw is None else raw,
                     "headers": headers}, receive, send))
    start, body = sent
    assert dict(start["headers"])[b"cache-control"] == b"no-store"
    assert b"location" not in dict(start["headers"])
    return start["status"], body["body"]


def test_sealed_routes(monkeypatch):
    original = builtins.__import__

    def guarded(name, *args, **kwargs):
        if name.startswith(("app.", "sqlalchemy", "psycopg", "alembic")):
            raise AssertionError("unexpected import")
        return original(name, *args, **kwargs)

    def forbidden(*args, **kwargs):
        raise AssertionError("unexpected I/O")

    monkeypatch.setattr(builtins, "__import__", guarded)
    monkeypatch.setattr(builtins, "open", forbidden)
    monkeypatch.setattr(socket.socket, "connect", forbidden)
    app = denial.create_denial_app()
    assert app.routes == (("GET", "/health"), ("GET", "/tasks"))
    assert _request(app, "/health") == (200, b'{"status":"ok"}')
    assert _request(app, "/tasks") == (401, b"")
    for value in (b"", b"Basic invalid", b"Bearer synthetic.test.only"):
        header = (b"authorization", value)
        assert _request(app, "/tasks", headers=[header]) == (401, b"")
        assert _request(app, "/tasks", headers=[header, header]) == (401, b"")


@pytest.mark.parametrize("path", [
    "/docs", "/openapi.json", "/redoc", "/debug", "/callback", "/docs/oauth2-redirect",
    "/tasks/", "/tasks/1", "/tasks/1/runs", "/business-requests", "/bootstrap", "/health/",
])
def test_closed_surface(path):
    assert _request(denial.create_denial_app(), path) == (404, b"")


def test_no_aliases_or_extra_routes(monkeypatch):
    app = denial.create_denial_app()
    for path in ("/tasks", "/health"):
        for method in ("HEAD", "OPTIONS", "POST", "DELETE", "PATCH", "PUT"):
            assert _request(app, path, method) == (404, b"")
    assert _request(app, "/health", raw=b"/%68ealth") == (404, b"")
    monkeypatch.setattr(denial, "ROUTES", denial.ROUTES + (("GET", "/extra"),))
    with pytest.raises(RuntimeError):
        denial.create_denial_app()

def test_wire_matrix_matches_surface():
    from app.v1_denial_process import MATRIX

    assert len(MATRIX) == 28
    for i, (method, path, status, body) in enumerate(MATRIX):
        headers = [(b"authorization", b"Bearer invalid")] if i == 2 else ()
        assert _request(denial.create_denial_app(), path, method, headers) == (status, body)
