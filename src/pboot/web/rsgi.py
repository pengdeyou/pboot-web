"""Granian's RSGI interface, implemented natively.

RSGI is Granian's own server protocol: the server hands the application one
``scope`` object and one ``protocol`` object, and the application answers with a
single ``proto.response_*`` call. There is no ``receive()``/``send()`` message
round trip, so a framework that speaks RSGI avoids the ASGI adapter (one Python
call and a message dict per event) that otherwise sits between Granian and the
application.

``Pboot`` implements the interface itself, which means::

    granian --interface rsgi app:app

serves a pboot application directly; no ``ASGI2RSGI`` wrapper object, no
``rsgi = ...`` alias in the app module.

Differences from the ASGI interface, all of them RSGI's own:

* RSGI has no lifespan protocol. Startup and shutdown ride on Granian's
  ``__rsgi_init__`` / ``__rsgi_del__`` hooks, which run in each worker process
  on that worker's event loop. ``lifespan=`` and ``@app.on_event("startup")``
  therefore still run once per worker, after the loop exists and before the
  worker accepts connections.
* The request body can only be read as a whole (``await proto()``).
  ``request.stream()`` keeps working, but yields a single chunk.
* WebSockets use RSGI's own message objects (``kind`` + ``data``), translated to
  the ASGI messages pboot expects. The ``websocket.http.response`` extension is
  not available, so a WebSocket cannot be rejected with an HTTP response during
  the handshake; ``websocket.close(code=...)`` behaves normally.
* ``http.response.push`` and ``http.response.early_hint`` have no RSGI
  equivalent and are ignored.
"""

from __future__ import annotations

import asyncio
import contextlib
import os
import sys
from typing import Any

__all__ = ["build_scope", "handle", "serve", "shutdown", "startup"]

#: ASGI spec version advertised on the scope. 2.4 tells ``StreamingResponse``
#: and ``FileResponse`` that the server reports a dropped client through
#: ``OSError`` instead of an ``http.disconnect`` message, which is what
#: :func:`_stream_write` does for RSGI's ``ProtocolClosed``.
_ASGI_INFO: dict[str, str] = {"version": "3.0", "spec_version": "2.4"}

_HTTP_EXTENSIONS: dict[str, Any] = {"http.response.pathsend": {}}

#: ``type(proto)`` -> 服务端是否支持只收 bytes 的响应调用。每请求省一次 getattr。
_FAST_PROTO: dict[type, bool] = {}

#: ``type(proto)`` -> 服务端是否支持 ``response_json_b``（自己补 content-length）。
_FAST_JSON: dict[type, bool] = {}

#: ``PBOOT_RSGI_JSON=0`` 关掉「JSON 响应一次 FFI 直出」。
_NO_JSON = os.environ.get("PBOOT_RSGI_JSON") == "0"

#: ``type(proto)`` -> 服务端是否支持 ``response_json``（连 header 都不用传）。
_FAST_JSONP: dict[type, bool] = {}

#: ``PBOOT_RSGI_JSONP=0`` 关掉「JSON 连 header 都不建」的终态捷径（对比用）。
_NO_JSONP = os.environ.get("PBOOT_RSGI_JSONP") == "0"


def _json_headers(body: bytes) -> list[tuple[bytes, bytes]]:
    """-- 兜底路径要的那两个固定头；终态捷径走不到这里。"""
    return [
        (b"content-length", b"%d" % len(body)),
        (b"content-type", b"application/json"),
    ]

#: ``PBOOT_RSGI_ENTRY=0`` 关掉「跳过 ``Pboot.__call__``」的捷径（排查用）。
_NO_ENTRY_SKIP = os.environ.get("PBOOT_RSGI_ENTRY") == "0"

#: ``PBOOT_RSGI_SCOPE=py`` 强制用 Python 侧拼 scope（对比用）。
_SCOPE_PY_ONLY = os.environ.get("PBOOT_RSGI_SCOPE") == "py"

#: ``type(scope)`` -> 它的 Rust 侧 ``asgi_scope`` 方法，或 None 表示没有。
_SCOPE_BUILDERS: dict[type, Any] = {}

#: ``PBOOT_RSGI_NATIVE=0`` 关掉「静态 lean 路由直通」。
_NO_NATIVE = os.environ.get("PBOOT_RSGI_NATIVE") == "0"


def _decode_headers(headers: list[tuple[bytes, bytes]]) -> list[tuple[str, str]]:
    return [
        (key.decode(_LATIN_1), value.decode(_LATIN_1)) for key, value in headers
    ]

#: RSGI WebSocket message kinds (``granian.rsgi.WebsocketMessageType``).
_WS_CLOSE = 0
_WS_BYTES = 1
_WS_STRING = 2

_LATIN_1 = "latin-1"


#: ``"host:port"`` -> ``(host, port)``. The listening address repeats on every
#: request and keep-alive keeps the peer stable, so the cache hits almost always.
_ADDR_CACHE: dict[str, tuple[str, int]] = {}


def _split_address(value: str | None) -> tuple[str, int] | None:
    """``"127.0.0.1:8000"`` -> ``("127.0.0.1", 8000)``, the ASGI shape.

    RSGI reports the peer and the listening socket as ``"host:port"`` strings,
    including the bracket form for IPv6.
    """
    if not value:
        return None
    cached = _ADDR_CACHE.get(value)
    if cached is not None:
        return cached
    host, separator, port = value.rpartition(":")
    parsed: tuple[str, int]
    if not separator:
        parsed = (value, 0)
    else:
        if host.startswith("[") and host.endswith("]"):
            host = host[1:-1]
        try:
            parsed = (host, int(port))
        except ValueError:  # pragma: no cover - 服务器不会给这种值
            parsed = (value, 0)
    if len(_ADDR_CACHE) > 512:  # 端口扫描之类的异常流量，别让缓存无限长
        _ADDR_CACHE.clear()
    _ADDR_CACHE[value] = parsed
    return parsed


def _subprotocols(headers: list[tuple[bytes, bytes]]) -> list[str]:
    for key, value in headers:
        if key == b"sec-websocket-protocol":
            return [
                item.strip()
                for item in value.decode(_LATIN_1).split(",")
                if item.strip()
            ]
    return []


#: What the server object on the other side can do, keyed by scope class. pboot's
#: own server exposes byte-level accessors that skip the str<->bytes round trip;
#: upstream Granian only has the string ones, so both paths stay supported.
_CAPS: dict[type, tuple[bool, bool, bool]] = {}


def _caps_for(scope: Any) -> tuple[bool, bool, bool]:
    cls = scope.__class__
    caps = _CAPS.get(cls)
    if caps is None:
        caps = _CAPS[cls] = (
            getattr(scope.headers, "items_bytes", None) is not None,
            hasattr(scope, "path_bytes"),
            hasattr(scope, "query_bytes"),
        )
    return caps


def build_scope(
    scope: Any, root_path: str = "", *, websocket: bool = False
) -> dict[str, Any]:
    """Translate an RSGI scope into the mapping pboot's request stack reads.

    The conversion happens once per request: header strings become the raw bytes
    pairs ``Headers`` and ``URL`` already work with, and the peer addresses
    become ``(host, port)`` tuples.
    """
    bytes_headers, has_path_bytes, has_query_bytes = _caps_for(scope)
    if bytes_headers:
        # 服务器已经把 header 存成 bytes，直接拿，省掉逐项 encode。
        headers = scope.headers.items_bytes()
    else:
        headers = [
            (key.encode(_LATIN_1), value.encode(_LATIN_1))
            for key, value in scope.headers.items()
        ]
    path = scope.path
    asgi_scope: dict[str, Any] = {
        "type": "websocket" if websocket else "http",
        "asgi": _ASGI_INFO,
        "http_version": scope.http_version,
        "server": _split_address(scope.server),
        "client": _split_address(scope.client),
        "scheme": scope.scheme,
        "method": scope.method,
        "root_path": root_path,
        "path": path,
        "raw_path": scope.path_bytes if has_path_bytes else path.encode("utf-8"),
        "query_string": (
            scope.query_bytes
            if has_query_bytes
            else scope.query_string.encode("ascii")
        ),
        "headers": headers,
        "state": {},
    }
    if websocket:
        asgi_scope["subprotocols"] = _subprotocols(headers)
        asgi_scope["extensions"] = {}
    else:
        asgi_scope["extensions"] = _HTTP_EXTENSIONS
    return asgi_scope


def _scope_fast(root_path: str, scope: Any) -> dict[str, Any]:
    """Build the ASGI scope, preferring the server-side one-shot builder.

    ``build_scope`` crosses the boundary eight times or so per request (each
    property, plus the two address strings it splits again).  The Rust scope
    object can fill the whole 14-key dict in one call; the answer only depends
    on the scope type, so the method is looked up once per type.
    """
    cls = type(scope)
    builder = _SCOPE_BUILDERS.get(cls)
    if builder is None:
        # 必须取「类上的函数」再传 scope，不能缓存绑定方法：绑定方法会把第一个
        # 请求的 scope 一起记下来，之后每个请求都拿到第一份数据（症状是响应串台）。
        builder = None if _SCOPE_PY_ONLY else getattr(cls, "asgi_scope", None)
        _SCOPE_BUILDERS[cls] = builder
    if builder is None:
        return build_scope(scope, root_path)
    return builder(scope, root_path, _ASGI_INFO, _HTTP_EXTENSIONS)


class _Body:
    """``receive`` for RSGI: the body arrives whole, then the stream waits."""

    __slots__ = ("_proto", "_read")

    def __init__(self, proto: Any) -> None:
        self._proto = proto
        self._read = False

    async def __call__(self) -> dict[str, Any]:
        if self._read:
            # Same contract as after an ASGI body: the next message is the
            # client going away, so block until it actually does.
            await self._proto.client_disconnect()
            return {"type": "http.disconnect"}
        self._read = True
        body = await self._proto()
        return {"type": "http.request", "body": body, "more_body": False}


async def _stream_write(stream: Any, body: bytes | memoryview) -> None:
    """Write one chunk, surfacing a dropped client the way ASGI servers do."""
    try:
        await stream.send_bytes(body)
    except Exception as exc:  # noqa: BLE001 - granian 用自定义异常类型
        if type(exc).__name__ == "RSGIProtocolClosed":
            raise OSError("client disconnected") from None
        raise


class _Send:
    """``send`` for RSGI: ASGI response messages written straight to the protocol.

    The common case - one ``http.response.start`` followed by one
    ``http.response.body`` - ends in a single ``response_bytes`` call. Streaming
    responses open a ``response_stream`` on the first non-final chunk, file
    responses go through ``response_file`` when the framework asks for
    ``http.response.pathsend``.
    """

    __slots__ = (
        "_proto",
        "_method",
        "_status",
        "_headers",
        "_headers_bytes",
        "_fast",
        "_json",
        "_jsonp",
        "_stream",
        "_done",
    )

    def __init__(self, proto: Any, method: str) -> None:
        self._proto = proto
        self._method = method
        self._status = 200
        self._headers: list[tuple[str, str]] | None = None
        self._headers_bytes: list[tuple[bytes, bytes]] = []
        # pboot's server answers headers as bytes directly; upstream Granian only
        # takes strings. The answer depends on the protocol type alone, so it is
        # probed once per type instead of once per request.
        cls = proto.__class__
        fast = _FAST_PROTO.get(cls)
        if fast is None:
            fast = _FAST_PROTO[cls] = getattr(proto, "response_bytes_b", None) is not None
        self._fast = fast
        if fast and not _NO_JSON:
            json_fast = _FAST_JSON.get(cls)
            if json_fast is None:
                json_fast = _FAST_JSON[cls] = (
                    getattr(proto, "response_json_b", None) is not None
                )
        else:
            json_fast = False
        self._json = json_fast
        if fast and not _NO_JSONP:
            json_plain = _FAST_JSONP.get(cls)
            if json_plain is None:
                json_plain = _FAST_JSONP[cls] = (
                    getattr(proto, "response_json", None) is not None
                )
        else:
            json_plain = False
        self._jsonp = json_plain
        self._stream: Any = None
        self._done = False

    @property
    def done(self) -> bool:
        return self._done

    def finalize(self) -> None:
        """Answer 500 when the application returned without responding."""
        if self._done or self._stream is not None:
            return
        self._done = True
        with contextlib.suppress(Exception):
            self._proto.response_empty(500, [("content-length", "0")])

    def fast_json(self, status: int, body: bytes) -> None:
        """写出一条已经定下来的 JSON 响应，Python 侧不再建任何 header 对象。

        终态是 ``proto.response_json``：content-type 固定、content-length 由
        Rust 按 body 长度补，一次 FFI 调用、零个 Python 元组。服务端没有这个
        方法时退回 ``response_json_b`` / ``response_bytes``。
        """
        self._status = status
        self._headers = None
        self._done = True
        proto = self._proto
        if not self._fast:
            self._headers_bytes = _json_headers(body)
            decoded = _decode_headers(self._headers_bytes)
            if self._method == "HEAD":
                proto.response_empty(status, decoded)
            else:
                proto.response_bytes(status, decoded, body)
            return
        if self._jsonp and self._method != "HEAD":
            proto.response_json(status, body)
            return
        headers = self._headers_bytes = _json_headers(body)
        if self._method == "HEAD":
            proto.response_empty_b(status, headers)
        elif (
            self._json
            and headers[0][0] == b"content-length"
            and headers[1][0] == b"content-type"
        ):
            proto.response_json_b(status, headers[1][1], body)
        else:
            proto.response_bytes_b(status, headers, body)

    async def __call__(self, message: dict[str, Any]) -> None:
        kind = message["type"]
        if kind == "http.response.start":
            self._status = message["status"]
            # Keep the framework's bytes pairs and decode only if a slower RSGI
            # path (stream / file) needs strings.
            self._headers_bytes = message["headers"]
            self._headers = None
            return
        if kind == "http.response.body":
            body = message.get("body") or b""
            more_body = message.get("more_body", False)
            if self._stream is not None:
                if body:
                    await _stream_write(self._stream, body)
                if not more_body:
                    self._done = True
                return
            if more_body:
                self._stream = self._proto.response_stream(
                    self._status, self._str_headers()
                )
                if body:
                    await _stream_write(self._stream, body)
                return
            self._finish(body)
            return
        if kind == "http.response.pathsend":
            self._done = True
            self._proto.response_file(
                self._status, self._str_headers(), str(message["path"])
            )
            return
        # http.response.push / http.response.early_hint: no RSGI equivalent.
        # websocket.* messages never reach this sender.

    def _str_headers(self) -> list[tuple[str, str]]:
        headers = self._headers
        if headers is None:
            headers = self._headers = [
                (key.decode(_LATIN_1), value.decode(_LATIN_1))
                for key, value in self._headers_bytes
            ]
        return headers

    def _finish(self, body: bytes | memoryview) -> None:
        self._done = True
        proto = self._proto
        empty = not body or self._method == "HEAD"
        if empty:
            # Granian drops the body of a HEAD response anyway; not passing it
            # keeps the copy out of the hot path.
            if self._fast:
                proto.response_empty_b(self._status, self._headers_bytes)
            else:
                proto.response_empty(self._status, self._str_headers())
            return
        if type(body) is not bytes:
            body = bytes(body)
        if self._fast:
            proto.response_bytes_b(self._status, self._headers_bytes, body)
        else:
            proto.response_bytes(self._status, self._str_headers(), body)


def _http_entry(app: Any) -> Any:
    """返回这条 HTTP 请求该调用的 ASGI 入口。

    正常情况下 ``Pboot.__call__`` 只是转一手：检查 root_path（``build_scope`` 已经
    按 ``app.root_path`` 填过）、判断要不要记遥测，然后交给中间件栈。没有配置遥测
    时这一帧纯属白烧，直接指向中间件栈即可；配置了遥测就走原路，语义不变。
    """
    if _NO_ENTRY_SKIP:
        return app
    passthrough = app.__dict__.get("_rsgi_passthrough")
    if passthrough is None:
        try:
            passthrough = not app._telemetry_enabled_cached()
        except Exception:  # pragma: no cover - 非 Pboot 应用
            passthrough = False
        app.__dict__["_rsgi_passthrough"] = passthrough
    if not passthrough:
        return app
    stack = app.middleware_stack
    if stack is None:
        stack = app.middleware_stack = app.build_middleware_stack()
    return stack


def _native(app: Any) -> tuple[dict[Any, Any], Any]:
    """静态路径的精简路由做成一张 ``(方法, 路径) -> 处理器`` 表。

    命中就绕过三层中间件和路由器的匹配，直接调那个 lean 处理器；没命中（404、405、
    带路径参数、重定向）一律回原路，行为一字不改。只有「没有用户中间件、没有遥测」
    的应用才建表——那种情况下这三层中间件本来就只是在做异常兜底。

    缓存跟着路由条数走：``add_api_route`` 之后自动重建，不必手动失效。
    """
    sig = len(app.router.routes)
    cached = app.__dict__.get("_rsgi_native")
    if cached is not None and cached[0] == sig:
        return cached[1], cached[2]

    table: dict[Any, Any] = {}
    handlers: Any = None
    try:
        if not app.user_middleware and not app._telemetry_enabled_cached():
            node: Any = _http_entry(app)
            while node is not None and not hasattr(node, "_exception_handlers"):
                node = getattr(node, "app", None)
            if node is not None:
                handlers = (node._exception_handlers, node._status_handlers)
                blocked: set[Any] = set()
                for route in app.router.routes:
                    handler = getattr(route, "app", None)
                    if getattr(handler, "_pboot_lean", None) is None:
                        continue
                    path = getattr(route, "path", None)
                    if not path or "{" in path:
                        continue
                    for method in getattr(route, "methods", None) or ():
                        key = (method, path)
                        if key in blocked:
                            continue
                        if key in table:
                            # 同一路径注册了两次：路由器按顺序取第一条，这里让位。
                            table.pop(key)
                            blocked.add(key)
                            continue
                        table[key] = (handler, route)
    except Exception:  # pragma: no cover - 拿不到就整条别用
        table, handlers = {}, None
    if handlers is None:
        table = {}
    app.__dict__["_rsgi_native"] = (sig, table, handlers)
    return table, handlers


async def _handle_native(
    app: Any, scope: Any, proto: Any, entry: Any, handlers: Any
) -> None:
    """直调 lean 处理器：不建中间件帧、不进路由器匹配。"""
    handler, route = entry
    asgi_scope = _scope_fast(app.root_path, scope)
    asgi_scope["app"] = app
    asgi_scope["starlette.exception_handlers"] = handlers
    # 路由层本来会写这两个键，有些处理器会读，补上。
    asgi_scope["route"] = route
    asgi_scope["endpoint"] = route.endpoint
    send = _Send(proto, asgi_scope["method"])
    try:
        await handler(asgi_scope, _Body(proto), send)
    except Exception:
        send.finalize()  # 还没发就补 500，和中间件那一层的行为一致
        raise
    finally:
        send.finalize()


async def _http(app: Any, scope: Any, proto: Any) -> None:
    asgi_scope = _scope_fast(app.root_path, scope)
    asgi_scope["app"] = app
    send = _Send(proto, asgi_scope["method"])
    try:
        await _http_entry(app)(asgi_scope, _Body(proto), send)
    finally:
        send.finalize()


async def _websocket(app: Any, scope: Any, proto: Any) -> None:
    asgi_scope = build_scope(scope, app.root_path, websocket=True)
    asgi_scope["app"] = app
    state: dict[str, Any] = {"transport": None, "connected": False, "closed": False}

    async def receive() -> dict[str, Any]:
        if not state["connected"]:
            state["connected"] = True
            return {"type": "websocket.connect"}
        transport = state["transport"]
        if transport is None:  # pragma: no cover - pboot 不会先收后发
            raise RuntimeError("websocket.accept must be sent before receiving")
        message = await transport.receive()
        kind = message.kind
        if kind == _WS_CLOSE:
            code = message.data if isinstance(message.data, int) else 1000
            return {"type": "websocket.disconnect", "code": code, "reason": ""}
        if kind == _WS_STRING:
            return {"type": "websocket.receive", "text": message.data}
        return {"type": "websocket.receive", "bytes": message.data}

    async def send(message: dict[str, Any]) -> None:
        kind = message["type"]
        if kind == "websocket.accept":
            state["transport"] = await proto.accept()
            return
        if kind == "websocket.send":
            transport = state["transport"]
            if transport is None:  # pragma: no cover - pboot 保证先 accept
                raise RuntimeError(
                    "websocket.accept must be sent before websocket.send"
                )
            data = message.get("bytes")
            if data is not None:
                await transport.send_bytes(data)
            else:
                await transport.send_str(message.get("text") or "")
            return
        if kind == "websocket.close":
            state["closed"] = True
            with contextlib.suppress(Exception):
                proto.close(message.get("code", 1000))
            return
        raise RuntimeError(
            f"{kind!r} is not supported over the RSGI WebSocket protocol"
        )

    try:
        await app(asgi_scope, receive, send)
    finally:
        if state["transport"] is not None and not state["closed"]:
            state["closed"] = True
            with contextlib.suppress(Exception):
                proto.close(1000)


async def handle(app: Any, scope: Any, proto: Any) -> None:
    """Entry point behind ``Pboot.__rsgi__``."""
    if scope.proto == "websocket":
        await _websocket(app, scope, proto)
        return
    if not _NO_NATIVE:
        table, handlers = _native(app)
        if table:
            path = scope.path
            root_path = app.root_path
            if root_path and path.startswith(root_path):
                path = path[len(root_path):] or "/"
            method = scope.method
            entry = table.get((method, path))
            if entry is None and method == "HEAD":
                entry = table.get(("GET", path))
            if entry is not None:
                await _handle_native(app, scope, proto, entry, handlers)
                return
    await _http(app, scope, proto)


class _Lifespan:
    """Drive pboot's ASGI lifespan context from Granian's worker hooks."""

    __slots__ = ("_app", "_started", "_stop", "_finished", "_task", "_error")

    def __init__(self, app: Any) -> None:
        self._app = app
        self._started = asyncio.Event()
        self._stop = asyncio.Event()
        self._finished = asyncio.Event()
        self._task: asyncio.Future[None] | None = None
        self._error: BaseException | None = None

    async def _run(self) -> None:
        pending = [{"type": "lifespan.startup"}]

        async def receive() -> dict[str, Any]:
            if pending:
                return pending.pop()
            await self._stop.wait()
            return {"type": "lifespan.shutdown"}

        async def send(message: dict[str, Any]) -> None:
            kind = message["type"]
            if kind == "lifespan.startup.complete":
                self._started.set()
            elif kind == "lifespan.startup.failed":
                self._error = RuntimeError(
                    message.get("message") or "lifespan startup failed"
                )
                self._started.set()
            elif kind in ("lifespan.shutdown.complete", "lifespan.shutdown.failed"):
                self._finished.set()

        try:
            await self._app(
                {"type": "lifespan", "asgi": _ASGI_INFO, "state": {}, "app": self._app},
                receive,
                send,
            )
        except BaseException as exc:  # noqa: BLE001 - 启动失败要报到 worker 外面
            self._error = exc
        finally:
            self._started.set()
            self._finished.set()

    async def startup(self) -> None:
        self._task = asyncio.ensure_future(self._run())
        await self._started.wait()
        if self._error is not None:
            raise self._error

    async def shutdown(self) -> None:
        self._stop.set()
        with contextlib.suppress(asyncio.TimeoutError):
            await asyncio.wait_for(self._finished.wait(), 30)
        if self._task is not None:
            with contextlib.suppress(BaseException):
                await self._task


def _lifespan_for(app: Any) -> _Lifespan:
    lifespan = app.__dict__.get("_rsgi_lifespan")
    if lifespan is None:
        lifespan = app.__dict__["_rsgi_lifespan"] = _Lifespan(app)
    return lifespan


def _run_hook(coroutine: Any, loop: Any) -> Any:
    """Run a coroutine to completion from Granian's synchronous worker hooks."""
    try:
        running = asyncio.get_running_loop()
    except RuntimeError:
        running = None

    if running is loop:
        # 已经在同一个 loop 里（嵌入式用法），不能同步等待，交给任务。
        loop.create_task(coroutine)
        return None
    if loop.is_running():
        # Worker hooks run before the loop starts; anything else means the loop
        # is alive in another thread, so hand the coroutine over and wait.
        return asyncio.run_coroutine_threadsafe(coroutine, loop).result()
    return loop.run_until_complete(coroutine)


def startup(app: Any, loop: Any) -> None:
    """``__rsgi_init__``: enter the lifespan context before serving."""
    _run_hook(_lifespan_for(app).startup(), loop)


def shutdown(app: Any, loop: Any) -> None:
    """``__rsgi_del__``: leave the lifespan context, flushing telemetry."""
    lifespan = app.__dict__.get("_rsgi_lifespan")
    if lifespan is None:  # pragma: no cover - startup 一定先跑过
        return
    _run_hook(lifespan.shutdown(), loop)


def serve(
    app: Any,
    *,
    host: str = "127.0.0.1",
    port: int = 8000,
    interface: str = "rsgi",
    workers: int = 1,
    runtime_threads: int = 1,
    reload: bool = False,
    access_log: bool = False,
    root_path: str = "",
    import_string: str | None = None,
    factory: bool = False,
) -> None:
    """Run ``app`` on Granian, RSGI by default.

    Granian loads the application per worker process, so anything beyond a
    single worker - or ``--reload`` - needs ``import_string`` ("module:app").
    """
    try:
        from granian import Granian
        from granian.constants import Interfaces
    except ImportError as exc:  # pragma: no cover - 取决于安装的可选依赖
        raise RuntimeError(
            'The "granian" package is required to serve a pboot application over RSGI. '
            'Install it with "pip install pboot[rsgi]".'
        ) from exc

    if root_path:
        app.root_path = root_path

    loader = None
    target = import_string
    if target is None and (workers > 1 or reload):
        raise RuntimeError(
            "Granian loads the application by import string; pass import_string=... "
            "to run more than one worker or with reload."
        )
    if target is None:
        loader = lambda _target: app  # noqa: E731 - Granian 的签名就是一个参数

    server = Granian(
        target=target or "app:app",
        address=host,
        port=port,
        interface=Interfaces.RSGI if interface == "rsgi" else Interfaces.ASGI,
        workers=workers,
        runtime_threads=runtime_threads,
        url_path_prefix=root_path or None,
        reload=reload,
        factory=factory,
        log_access=access_log,
    )
    try:
        server.serve(target_loader=loader)
    except KeyboardInterrupt:  # pragma: no cover - 交互式退出
        print("Stopping...", file=sys.stderr)
