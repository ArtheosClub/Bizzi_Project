"""Closed P6 HTTP surface. No body parsing, identity or application dependencies."""

from typing import Final

from starlette.types import Receive, Scope, Send

HEALTH: Final = b'{"status":"ok"}'
ROUTES: Final = (("GET", "/health"), ("GET", "/tasks"))


class DenialApp:
    __slots__ = ()

    @property
    def routes(self) -> tuple[tuple[str, str], ...]:
        return ROUTES

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            raise RuntimeError("HTTP only")
        path = scope["path"]
        status, body = 404, b""
        if scope.get("raw_path") == path.encode("ascii", "replace") and path.isascii():
            if (scope["method"], path) in self.routes:
                if path == "/health" and not scope.get("query_string"):
                    status, body = 200, HEALTH
                elif path == "/tasks":
                    # Never consume, parse, reflect or forward credentials, even valid ones.
                    status = 401
        await send({
            "type": "http.response.start", "status": status,
            "headers": [(b"content-type", b"application/json"),
                        (b"content-length", str(len(body)).encode("ascii")),
                        (b"cache-control", b"no-store")],
        })
        await send({"type": "http.response.body", "body": body})


def create_denial_app() -> DenialApp:
    app = DenialApp()
    if app.routes != (("GET", "/health"), ("GET", "/tasks")):
        raise RuntimeError("Unexpected surface")
    return app
