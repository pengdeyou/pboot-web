"""Adapter that lets an ASGI 3 application run behind the pboot server's RSGI interface."""

from __future__ import annotations

from typing import Any

BODY_MISSING = object()


class ASGI2RSGI:
    def __init__(self, asgi_app: Any) -> None:
        self.asgi_app = asgi_app

    async def __rsgi__(self, scope: Any, proto: Any) -> None:
        if scope.method == "GET" or scope.method == "HEAD":
            body = b""
        else:
            body = await proto()

        asgi_scope = {
            "type": "http",
            "asgi": {"version": "3.0", "spec_version": "2.3"},
            "http_version": "1.1",
            "method": scope.method,
            "scheme": "http",
            "path": scope.path,
            "raw_path": scope.path.encode(),
            "root_path": "",
            "query_string": scope.query_string.encode()
            if isinstance(scope.query_string, str)
            else scope.query_string,
            # RSGI exposes headers as a name -> value mapping.
            "headers": [
                (str(k).lower().encode(), str(v).encode())
                for k, v in scope.headers.items()
            ],
            "server": (scope.server[0], scope.server[1]) if scope.server else None,
            "client": (scope.client[0], scope.client[1]) if scope.client else None,
        }

        sent = False

        async def receive() -> dict[str, Any]:
            nonlocal sent
            if sent:
                return {"type": "http.disconnect"}
            sent = True
            return {"type": "http.request", "body": body, "more_body": False}

        state: dict[str, Any] = {"status": 500, "headers": []}
        pending = bytearray()

        async def send(message: dict[str, Any]) -> None:
            kind = message["type"]
            if kind == "http.response.start":
                state["status"] = message["status"]
                state["headers"] = [
                    (k.decode("latin-1"), v.decode("latin-1"))
                    for k, v in message.get("headers", [])
                ]
            elif kind == "http.response.body":
                chunk = message.get("body", b"")
                if chunk:
                    pending.extend(chunk)
                if not message.get("more_body", False):
                    proto.response_bytes(
                        state["status"], state["headers"], bytes(pending)
                    )
            elif kind == "http.response.pathsend":
                proto.response_file(
                    state["status"], state["headers"], str(message["path"])
                )

        await self.asgi_app(asgi_scope, receive, send)

    def __rsgi_init__(self, loop: Any) -> None:
        pass

    def __rsgi_del__(self, loop: Any) -> None:
        pass
