"""Minimal RSGI and ASGI apps with the same response, for protocol-level comparison."""

from __future__ import annotations

BODY = b'{"ok":true,"n":1,"items":[1,2,3],"nested":{"a":"b"}}'
HEADERS = [("content-type", "application/json"), ("content-length", str(len(BODY)))]


class RSC:
    """RSGI application."""

    async def __rsgi__(self, scope, proto):
        proto.response_bytes(200, HEADERS, BODY)

    def __rsgi_init__(self, loop):
        pass

    def __rsgi_del__(self, loop):
        pass


rsc = RSC()


async def asgi(scope, receive, send):
    if scope["type"] != "http":
        return
    await send(
        {
            "type": "http.response.start",
            "status": 200,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(BODY)).encode()),
            ],
        }
    )
    await send({"type": "http.response.body", "body": BODY})
