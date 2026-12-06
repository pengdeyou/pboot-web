"""The RSGI entry point: request scope, response writing, lifespan, WebSocket."""

from __future__ import annotations

import asyncio
import json
from contextlib import asynccontextmanager

import pytest
from pboot.kernel.responses import FileResponse, StreamingResponse

from pboot import Pboot, Request, Response, WebSocket
from pboot.web import rsgi


class FakeHeaders:
    """The slice of ``granian._granian.RSGIHeaders`` the adapter reads."""

    def __init__(self, items):
        self._items = list(items)

    def items(self):
        return list(self._items)

    def get(self, key, default=None):
        for item_key, value in self._items:
            if item_key == key:
                return value
        return default


class FakeScope:
    def __init__(
        self,
        *,
        proto="http",
        method="GET",
        path="/",
        query_string="",
        headers=(),
        body=b"",
        scheme="http",
        http_version="1.1",
    ):
        self.proto = proto
        self.http_version = http_version
        self.rsgi_version = "1.6"
        self.server = "127.0.0.1:8000"
        self.client = "127.0.0.1:54321"
        self.scheme = scheme
        self.method = method
        self.path = path
        self.query_string = query_string
        self.authority = None
        self.headers = FakeHeaders(headers or [("host", "testserver")])
        self.body = body


class FakeStream:
    def __init__(self):
        self.chunks = []
        self.finished = False

    async def send_bytes(self, data):
        self.chunks.append(data)

    async def send_str(self, data):  # pragma: no cover - pboot 只发 bytes
        self.chunks.append(data.encode())


class FakeProto:
    """Records everything the application writes back."""

    def __init__(self, body=b"", *, closed=False):
        self.body = body
        self.calls = []
        self.status = None
        self.headers = None
        self.response_body = b""
        self.stream = None
        self.disconnected = False
        self.closed = closed

    # -- request side -----------------------------------------------------
    async def __call__(self):
        return self.body

    async def client_disconnect(self):
        self.disconnected = True

    # -- response side ----------------------------------------------------
    def response_empty(self, status, headers):
        self.calls.append("empty")
        self.status, self.headers = status, headers

    def response_str(self, status, headers, body):
        self.calls.append("str")
        self.status, self.headers, self.response_body = status, headers, body.encode()

    def response_bytes(self, status, headers, body):
        self.calls.append("bytes")
        self.status, self.headers, self.response_body = status, headers, body

    def response_file(self, status, headers, file):
        self.calls.append("file")
        self.status, self.headers, self.response_body = status, headers, file

    def response_file_range(self, status, headers, file, start, end):
        self.calls.append("file_range")
        self.status, self.headers = status, headers

    def response_stream(self, status, headers):
        self.calls.append("stream")
        self.status, self.headers = status, headers
        self.stream = FakeStream()
        return self.stream


async def rsgi_request(app, scope):
    proto = FakeProto(scope.body)
    await app.__rsgi__(scope, proto)
    return proto


@pytest.fixture
def rsgi_app():
    app = Pboot("pboot_rsgi")
    return app


@pytest.mark.asyncio
async def test_response_is_one_call(rsgi_app):
    @rsgi_app.get("/json")
    async def json_endpoint():
        return {"ok": True}

    proto = await rsgi_request(rsgi_app, FakeScope(path="/json"))

    assert proto.calls == ["bytes"]
    assert proto.status == 200
    assert json.loads(proto.response_body) == {"ok": True}
    headers = dict(proto.headers)
    assert headers["content-type"] == "application/json"
    assert headers["content-length"] == str(len(proto.response_body))


@pytest.mark.asyncio
async def test_scope_is_built_from_rsgi(rsgi_app):
    @rsgi_app.get("/echo/{item}")
    async def echo(item: str, request: Request):
        return {
            "item": item,
            "query": request.query_params.get("q"),
            "header": request.headers.get("x-token"),
            "client": list(request.client),
            "url": str(request.url),
        }

    proto = await rsgi_request(
        rsgi_app,
        FakeScope(
            path="/echo/42",
            query_string="q=%E4%B8%AD",
            headers=[("host", "example.test"), ("x-token", "abc")],
        ),
    )

    assert json.loads(proto.response_body) == {
        "item": "42",
        "query": "中",
        "header": "abc",
        "client": ["127.0.0.1", 54321],
        "url": "http://example.test/echo/42?q=%E4%B8%AD",
    }


@pytest.mark.asyncio
async def test_request_body_is_read_once(rsgi_app):
    @rsgi_app.post("/items")
    async def create(request: Request):
        payload = await request.json()
        return payload

    proto = await rsgi_request(
        rsgi_app,
        FakeScope(
            method="POST",
            path="/items",
            body=json.dumps({"name": "duck"}).encode(),
            headers=[("host", "testserver"), ("content-type", "application/json")],
        ),
    )

    assert json.loads(proto.response_body) == {"name": "duck"}


@pytest.mark.asyncio
async def test_body_stops_being_reported_after_it_is_consumed(rsgi_app):
    @rsgi_app.post("/drain")
    async def drain(request: Request):
        await request.body()
        return {"disconnected": await request.is_disconnected()}

    proto = await rsgi_request(
        rsgi_app, FakeScope(method="POST", path="/drain", body=b"x")
    )

    assert json.loads(proto.response_body) == {"disconnected": True}
    assert proto.disconnected is True


@pytest.mark.asyncio
async def test_not_found_uses_the_exception_handler(rsgi_app):
    proto = await rsgi_request(rsgi_app, FakeScope(path="/missing"))

    assert proto.status == 404
    assert json.loads(proto.response_body) == {"detail": "Not Found"}


@pytest.mark.asyncio
async def test_method_not_allowed(rsgi_app):
    @rsgi_app.get("/only-get")
    async def only_get():
        return "ok"

    proto = await rsgi_request(rsgi_app, FakeScope(method="POST", path="/only-get"))

    assert proto.status == 405


@pytest.mark.asyncio
async def test_unhandled_exception_becomes_500(rsgi_app):
    @rsgi_app.get("/boom")
    async def boom():
        raise RuntimeError("boom")

    proto = FakeProto()
    with pytest.raises(RuntimeError, match="boom"):
        await rsgi_app.__rsgi__(FakeScope(path="/boom"), proto)

    # 响应已经写出去了, 异常只是交给服务器记日志, 和 ASGI 服务器一致
    assert proto.status == 500


@pytest.mark.asyncio
async def test_streaming_response_opens_a_stream(rsgi_app):
    @rsgi_app.get("/stream")
    async def stream():
        async def chunks():
            for index in range(3):
                yield f"chunk{index}".encode()

        return StreamingResponse(chunks(), media_type="text/plain")

    proto = await rsgi_request(rsgi_app, FakeScope(path="/stream"))

    assert proto.calls == ["stream"]
    assert proto.stream.chunks == [b"chunk0", b"chunk1", b"chunk2"]


@pytest.mark.asyncio
async def test_head_response_skips_the_body(rsgi_app):
    @rsgi_app.get("/text")
    @rsgi_app.head("/text")
    async def text():
        return "hello"

    proto = await rsgi_request(rsgi_app, FakeScope(method="HEAD", path="/text"))

    assert proto.calls == ["empty"]
    assert dict(proto.headers)["content-length"] == "7"  # '"hello"' 是 JSON
    assert proto.response_body == b""


@pytest.mark.asyncio
async def test_file_response_uses_the_pathsend_extension(rsgi_app, tmp_path):
    target = tmp_path / "file.txt"
    target.write_bytes(b"filedata")

    @rsgi_app.get("/file")
    async def file_endpoint():
        return FileResponse(target)

    proto = await rsgi_request(rsgi_app, FakeScope(path="/file"))

    assert proto.calls == ["file"]
    assert proto.response_body == str(target)


@pytest.mark.asyncio
async def test_empty_response(rsgi_app):
    @rsgi_app.get("/empty")
    async def empty():
        return Response(b"", status_code=204)

    proto = await rsgi_request(rsgi_app, FakeScope(path="/empty"))

    assert proto.calls == ["empty"]
    assert proto.status == 204


@pytest.mark.asyncio
async def test_middleware_still_runs(rsgi_app):
    @rsgi_app.get("/cors")
    async def cors():
        return "ok"

    from pboot.web.middleware.cors import CORSMiddleware

    rsgi_app.add_middleware(CORSMiddleware, allow_origins=["*"])

    proto = await rsgi_request(
        rsgi_app,
        FakeScope(
            path="/cors", headers=[("host", "testserver"), ("origin", "https://a.test")]
        ),
    )

    assert dict(proto.headers)["access-control-allow-origin"] == "*"


def test_build_scope_shape():
    scope = rsgi.build_scope(
        FakeScope(path="/a b", query_string="x=1", scheme="https"), "/prefix"
    )

    assert scope["type"] == "http"
    assert scope["path"] == "/a b"
    assert scope["raw_path"] == b"/a b"
    assert scope["query_string"] == b"x=1"
    assert scope["root_path"] == "/prefix"
    assert scope["scheme"] == "https"
    assert scope["client"] == ("127.0.0.1", 54321)
    assert scope["server"] == ("127.0.0.1", 8000)
    assert scope["headers"] == [(b"host", b"testserver")]
    assert "http.response.pathsend" in scope["extensions"]


def test_build_scope_websocket():
    scope = rsgi.build_scope(
        FakeScope(
            proto="websocket",
            path="/ws",
            headers=[("host", "testserver"), ("sec-websocket-protocol", "chat, super")],
        ),
        websocket=True,
    )

    assert scope["type"] == "websocket"
    assert scope["subprotocols"] == ["chat", "super"]
    assert scope["extensions"] == {}


def test_scope_fast_keeps_scopes_apart():
    """缓存的是类上的函数，不是绑定方法。

    曾经把 ``scope.asgi_scope`` 这个**绑定方法**缓存起来，等于把第一个请求的
    scope 一起记住了：之后每个走这条路的请求都拿到第一份数据，症状是查询串丢
    失、405 变成 200、甚至把上一个请求的响应原样返回。
    """
    rsgi._SCOPE_BUILDERS.clear()

    class ScopedScope(FakeScope):
        def asgi_scope(self, root_path, asgi, extensions):
            return {
                "type": "http",
                "path": self.path,
                "query_string": self.query_string.encode("ascii"),
            }

    first = rsgi._scope_fast("", ScopedScope(path="/a", query_string="x=1"))
    second = rsgi._scope_fast("", ScopedScope(path="/b"))

    assert first["path"] == "/a"
    assert first["query_string"] == b"x=1"
    assert second["path"] == "/b"
    assert second["query_string"] == b""
    rsgi._SCOPE_BUILDERS.clear()


def test_lifespan_startup_and_shutdown():
    events = []

    @asynccontextmanager
    async def lifespan(_app):
        events.append("startup")
        yield
        events.append("shutdown")

    app = Pboot("pboot_rsgi_lifespan", lifespan=lifespan)

    loop = asyncio.new_event_loop()
    try:
        rsgi.startup(app, loop)
        assert events == ["startup"]
        rsgi.shutdown(app, loop)
    finally:
        loop.close()

    assert events == ["startup", "shutdown"]


def test_lifespan_failure_surfaces():
    @asynccontextmanager
    async def lifespan(_app):
        raise RuntimeError("no start")
        yield  # pragma: no cover

    app = Pboot("pboot_rsgi_lifespan_failure", lifespan=lifespan)

    loop = asyncio.new_event_loop()
    try:
        with pytest.raises(RuntimeError, match="no start"):
            rsgi.startup(app, loop)
    finally:
        loop.close()


class FakeWebsocketProto:
    def __init__(self, incoming):
        self.incoming = list(incoming)
        self.accepted = False
        self.closed = None
        self.sent = []

    async def accept(self):
        self.accepted = True
        return self

    async def receive(self):
        kind, data = self.incoming.pop(0)
        message = type("Message", (), {})()
        message.kind = kind
        message.data = data
        return message

    async def send_bytes(self, data):
        self.sent.append(data)

    async def send_str(self, data):
        self.sent.append(data.encode())

    def close(self, status=None):
        self.closed = status
        return (status or 1000, True)


@pytest.mark.asyncio
async def test_websocket_echo(rsgi_app):
    @rsgi_app.websocket("/ws")
    async def ws(socket: WebSocket):
        await socket.accept()
        text = await socket.receive_text()
        await socket.send_text(text.upper())
        await socket.close()

    proto = FakeWebsocketProto(
        [
            (rsgi._WS_STRING, "hello"),
            (rsgi._WS_CLOSE, 1000),
        ]
    )
    await rsgi_app.__rsgi__(FakeScope(proto="websocket", path="/ws"), proto)

    assert proto.accepted is True
    assert proto.sent == [b"HELLO"]
    assert proto.closed == 1000


class FakeFastProto(FakeProto):
    """``FakeProto`` with the bytes-only response API the runtime really has."""

    def response_bytes_b(self, status, headers, body):
        self.calls.append("bytes_b")
        self.status, self.headers, self.response_body = status, headers, body

    def response_json_b(self, status, content_type, body):
        self.calls.append("json_b")
        self.status, self.response_body = status, body
        self.headers = [(b"content-type", content_type)]

    def response_empty_b(self, status, headers):
        self.calls.append("empty")
        self.status, self.headers = status, headers

    def response_json(self, status, body):
        # 终态：Python 只给 body，content-type/length 都由 Rust 补。
        self.calls.append("json")
        self.status, self.response_body = status, body


def test_fast_json_sends_body_only():
    proto = FakeFastProto()
    send = rsgi._Send(proto, "GET")
    send.fast_json(200, b'{"a":1}')
    assert proto.calls == ["json"]
    assert proto.status == 200
    assert proto.response_body == b'{"a":1}'
    assert send.done is True


def test_fast_json_head_falls_back_to_empty_b():
    proto = FakeFastProto()
    send = rsgi._Send(proto, "HEAD")
    send.fast_json(200, b'{"a":1}')
    assert proto.calls == ["empty"]
    assert send.done is True


def test_fast_json_without_final_shortcut_uses_json_b():
    class NoPlain(FakeFastProto):
        response_json = None

    proto = NoPlain()
    send = rsgi._Send(proto, "GET")
    send.fast_json(200, b'{"a":1}')
    assert proto.calls == ["json_b"]
    assert proto.headers == [(b"content-type", b"application/json")]


def test_fast_json_on_legacy_proto_decodes_headers():
    proto = FakeProto()
    send = rsgi._Send(proto, "GET")
    send.fast_json(201, b'{"a":1}')
    assert proto.calls == ["bytes"]
    assert dict(proto.headers) == {
        "content-length": "7",
        "content-type": "application/json",
    }
