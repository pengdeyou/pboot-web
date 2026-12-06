"""The byte-level RSGI fast path.

pboot's own server exposes ``headers.items_bytes()``, ``scope.path_bytes``,
``scope.query_bytes`` and ``response_bytes_b`` / ``response_empty_b``. The
framework uses them when present and falls back to the plain string API that a
string-only server provides, so both paths must produce the same ASGI scope and
the same response.
"""

from __future__ import annotations

import asyncio

from pboot import Pboot, Response
from pboot.web import rsgi


class BytesHeaders:
    def __init__(self, items):
        self._items = items

    def items(self):
        return [(k.decode("latin-1"), v.decode("latin-1")) for k, v in self._items]

    def items_bytes(self):
        return list(self._items)


class StrHeaders:
    def __init__(self, items):
        self._items = items

    def items(self):
        return [(k.decode("latin-1"), v.decode("latin-1")) for k, v in self._items]


class BytesScope:
    def __init__(self, *, path="/items/7", query="", headers=()):
        self.proto = "http"
        self.http_version = "1.1"
        self.server = "127.0.0.1:8000"
        self.client = "127.0.0.1:54321"
        self.scheme = "http"
        self.method = "GET"
        self._path = path
        self._query = query
        self.headers = BytesHeaders(headers or [(b"host", b"testserver")])
        self.path_byte_reads = 0
        self.query_byte_reads = 0

    @property
    def path(self):
        return self._path

    @property
    def path_bytes(self):
        self.path_byte_reads += 1
        return self._path.encode("utf-8")

    @property
    def query_string(self):
        return self._query

    @property
    def query_bytes(self):
        self.query_byte_reads += 1
        return self._query.encode("ascii")


class StrScope(BytesScope):
    """A server that only speaks the string API."""

    headers: StrHeaders  # type: ignore[assignment]

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.headers = StrHeaders(list(self.headers.items_bytes()))

    path_bytes = None  # 不存在
    query_bytes = None

    def __getattribute__(self, name):
        if name in ("path_bytes", "query_bytes"):
            raise AttributeError(name)
        return object.__getattribute__(self, name)


class StrProto:
    """A server that offers only the string response API."""

    def __init__(self):
        self.calls = []
        self.status = None
        self.headers = None
        self.body = b""

    async def __call__(self):
        return b""

    async def client_disconnect(self):  # pragma: no cover - 未使用
        return None

    def response_bytes(self, status, headers, body):
        self.calls.append("bytes")
        self.status, self.headers, self.body = status, headers, bytes(body)

    def response_empty(self, status, headers):
        self.calls.append("empty")
        self.status, self.headers = status, headers

    def response_str(self, status, headers, body):  # pragma: no cover
        self.calls.append("str")
        self.status, self.headers, self.body = status, headers, body.encode()


    def response_stream(self, status, headers):  # pragma: no cover
        raise AssertionError("streaming is not used in these tests")

    def response_file(self, status, headers, path):  # pragma: no cover
        raise AssertionError("file responses are not used in these tests")


class RecordingProto(StrProto):
    """pboot's server: the string API plus the byte-level one."""

    def response_bytes_b(self, status, headers, body):
        self.calls.append("bytes_b")
        self.status, self.headers, self.body = status, list(headers), bytes(body)

    def response_empty_b(self, status, headers):
        self.calls.append("empty_b")
        self.status, self.headers = status, list(headers)


def _app() -> Pboot:
    app = Pboot("bytes")

    @app.get("/items/{item_id}")
    async def item(item_id: int):
        return {"item_id": item_id}

    return app


def test_build_scope_uses_bytes_accessors():
    scope = BytesScope(
        path="/items/7",
        query="a=1",
        headers=[(b"host", b"x"), (b"x-test", b"1")],
    )
    asgi = rsgi.build_scope(scope)
    assert asgi["headers"] == [(b"host", b"x"), (b"x-test", b"1")]
    assert asgi["raw_path"] == b"/items/7"
    assert asgi["query_string"] == b"a=1"
    # 能力探测按类做一次，会实例化一次 getter；之后每次请求只读一次。
    assert scope.path_byte_reads >= 1
    assert scope.query_byte_reads >= 1


def test_build_scope_falls_back_to_strings():
    scope = StrScope(path="/items/7", query="a=1", headers=[(b"host", b"x")])
    asgi = rsgi.build_scope(scope)
    assert asgi["headers"] == [(b"host", b"x")]
    assert asgi["raw_path"] == b"/items/7"
    assert asgi["query_string"] == b"a=1"


def test_fast_path_response_matches_slow_path():
    app = _app()
    slow, fast = StrProto(), RecordingProto()

    asyncio.run(rsgi.handle(app, StrScope(path="/items/7"), slow))
    asyncio.run(rsgi.handle(app, BytesScope(path="/items/7"), fast))

    assert slow.calls == ["bytes"]
    assert fast.calls == ["bytes_b"]
    assert slow.status == fast.status == 200
    assert slow.body == fast.body
    # Bytes 版收到的是原始 bytes 对，str 版收到的是解码后的字符串对。
    assert [(k.decode(), v.decode()) for k, v in fast.headers] == slow.headers


def test_fast_path_empty_body():
    app = Pboot("bytes-empty")

    @app.get("/ping")
    async def ping():
        return Response(status_code=204)

    proto = RecordingProto()
    asyncio.run(rsgi.handle(app, BytesScope(path="/ping"), proto))
    assert proto.calls == ["empty_b"]
    assert proto.status == 204