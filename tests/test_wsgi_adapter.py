"""WSGI 适配器：文档里承诺的行为都要能跑出来。

``pboot.web.wsgi`` 是把 pboot 应用挂到 gunicorn sync / waitress / mod_wsgi 下的桥。
这里钉住：状态行与头、请求体读取、HEAD/204 的空 body、异常与 debug 页、逐跳头、
Content-Length 补齐、复用线程事件循环（不每请求新建）、以及真的挂在 wsgiref 上跑通。
"""

from __future__ import annotations

import asyncio
import io
import threading
import typing as t
from http.client import HTTPConnection
from socketserver import ThreadingMixIn
from wsgiref.simple_server import WSGIRequestHandler, WSGIServer, make_server

import pytest

from pboot import Pboot, Request
from pboot.web.responses import PlainTextResponse, StreamingResponse
from pboot.web.wsgi import WSGIAdapter, wsgi_app

if t.TYPE_CHECKING:  # pragma: no cover
    from pboot.web.types import Scope


def environ_for(
    path: str = "/",
    *,
    method: str = "GET",
    query: str = "",
    body: bytes = b"",
    headers: dict[str, str] | None = None,
) -> dict[str, t.Any]:
    """最小可用的 WSGI environ，够 pboot 路由和读请求体。"""
    chunks = [body[i : i + 1024] for i in range(0, len(body), 1024)] or [b""]

    class _Input:
        def read(self, size: int = -1) -> bytes:
            return chunks.pop(0) if chunks else b""

    environ: dict[str, t.Any] = {
        "REQUEST_METHOD": method,
        "SCRIPT_NAME": "",
        "PATH_INFO": path,
        "QUERY_STRING": query,
        "SERVER_NAME": "testserver",
        "SERVER_PORT": "80",
        "SERVER_PROTOCOL": "HTTP/1.1",
        "REMOTE_ADDR": "127.0.0.1",
        "wsgi.url_scheme": "http",
        "wsgi.input": _Input(),
        "wsgi.errors": io.StringIO(),
        "wsgi.version": (1, 0),
        "wsgi.multithread": True,
        "wsgi.multiprocess": False,
        "wsgi.run_once": False,
    }

    if body:
        environ["CONTENT_LENGTH"] = str(len(body))
        environ["CONTENT_TYPE"] = "text/plain"

    for name, value in (headers or {}).items():
        environ["HTTP_" + name.upper().replace("-", "_")] = value

    return environ


def call(application: t.Callable[..., t.Any], environ: dict[str, t.Any]):
    captured: dict[str, t.Any] = {}

    def start_response(status: str, headers: list[tuple[str, str]], exc_info=None):
        captured["status"] = status
        captured["headers"] = headers

    body = b"".join(application(environ, start_response))
    # 头名字大小写不敏感，统一按小写查。
    return (
        captured["status"],
        {name.lower(): value for name, value in captured["headers"]},
        body,
    )


def test_get_returns_body_status_and_content_length(app):
    @app.get("/hi")
    async def hi():
        return {"ok": True}

    status, headers, body = call(app.wsgi_app, environ_for("/hi"))

    assert status == "200 OK"
    assert body == b'{"ok":true}'
    assert headers["content-length"] == str(len(body))
    assert headers["content-type"].startswith("application/json")


def test_query_string_and_request_body_reach_the_handler(app):
    @app.post("/echo")
    async def echo(request: Request):
        body = await request.body()
        return PlainTextResponse(f"{request.query_params['x']}:{body.decode()}")

    status, _headers, body = call(
        app.wsgi_app, environ_for("/echo", method="POST", query="x=7", body=b"hello")
    )

    assert status == "200 OK"
    assert body == b"7:hello"


def test_head_sends_headers_without_body(app):
    @app.route("/hi", methods=["GET", "HEAD"])
    async def hi():
        return PlainTextResponse("hello")

    status, headers, body = call(app.wsgi_app, environ_for("/hi", method="HEAD"))

    assert status == "200 OK"
    assert body == b""
    assert headers["content-length"] == "5"


def test_no_content_drops_content_length(app):
    @app.get("/nothing")
    async def nothing():
        from pboot.web.responses import Response

        return Response(status_code=204)

    status, headers, body = call(app.wsgi_app, environ_for("/nothing"))

    assert status == "204 No Content"
    assert body == b""
    assert "content-length" not in headers


def test_streaming_response_is_buffered_into_one_body(app):
    @app.get("/stream")
    async def stream():
        async def gen():
            for part in ("a", "b", "c"):
                yield part

        return StreamingResponse(gen(), media_type="text/plain")

    status, headers, body = call(app.wsgi_app, environ_for("/stream"))

    assert status == "200 OK"
    assert body == b"abc"
    assert headers["content-length"] == "3"


def test_hop_by_hop_headers_are_dropped(app):
    @app.get("/h")
    async def h():
        from pboot.web.responses import Response

        return Response(
            b"x",
            headers={"Connection": "close", "X-Keep": "1"},
        )

    _status, headers, _body = call(app.wsgi_app, environ_for("/h"))

    assert "connection" not in headers
    assert headers["x-keep"] == "1"


def test_exception_propagates_when_debug_is_off():
    app = Pboot("wsgi_errors")
    app.debug = False

    @app.get("/boom")
    async def boom():
        raise RuntimeError("nope")

    adapter = WSGIAdapter(app)

    with pytest.raises(RuntimeError, match="nope"):
        call(adapter, environ_for("/boom"))


def test_exception_renders_500_text_when_debug_is_on(app):
    app.debug = True

    @app.get("/boom")
    async def boom():
        raise RuntimeError("nope")

    status, headers, body = call(app.wsgi_app, environ_for("/boom"))

    assert status == "500 Internal Server Error"
    assert headers["content-type"].startswith("text/plain")
    assert b"RuntimeError: nope" in body


def test_unmatched_route_is_still_the_framework_404(app):
    status, _headers, _body = call(app.wsgi_app, environ_for("/missing"))

    assert status == "404 Not Found"


def test_sync_handlers_run_too(app):
    @app.route("/sync")
    def sync_view():
        return "done"

    status, _headers, body = call(app.wsgi_app, environ_for("/sync"))

    assert status == "200 OK"
    assert body == b"done"


def test_handlers_that_really_wait_still_work(app):
    """快路径只跑「已经就绪」的回调，真等 I/O 时必须退回正常的事件循环。"""

    @app.get("/sleep")
    async def sleep_view():
        await asyncio.sleep(0.01)
        return {"ok": True}

    status, _headers, body = call(app.wsgi_app, environ_for("/sleep"))

    assert status == "200 OK"
    assert body == b'{"ok":true}'


def test_zero_delay_yields_are_driven_without_blocking(app):
    @app.get("/yield")
    async def yield_view():
        for _ in range(3):
            await asyncio.sleep(0)
        return {"done": 3}

    status, _headers, body = call(app.wsgi_app, environ_for("/yield"))

    assert status == "200 OK"
    assert body == b'{"done":3}'


def test_the_thread_event_loop_is_reused_across_requests(app):
    seen: list[int] = []

    @app.get("/loop")
    async def loop_id():
        seen.append(id(asyncio.get_running_loop()))
        return {"ok": True}

    for _ in range(3):
        call(app.wsgi_app, environ_for("/loop"))

    assert len(set(seen)) == 1


def test_wsgi_app_property_is_stable(app):
    assert app.wsgi_app is app.wsgi_app
    assert isinstance(app.wsgi_app, WSGIAdapter)
    assert wsgi_app(app).app is app


def test_deployment_doc_documents_the_wsgi_path():
    """文档里说的入口必须和代码对得上，否则照文档部署的人会撞空。"""
    import pathlib

    doc = pathlib.Path(__file__).resolve().parent.parent / "docs" / "deployment.md"
    text = doc.read_text(encoding="utf-8")

    assert "from pboot.web.wsgi import wsgi_app" in text
    assert "application = wsgi_app(app)" in text
    assert "--interface wsgi" in text
    assert "gunicorn wsgi:application" in text


def test_serves_a_real_wsgiref_server_in_threads():
    app = Pboot("wsgi_server")

    @app.get("/whoami")
    async def whoami(request: Request):
        return PlainTextResponse(request.headers.get("x-tag", "none"))

    class ThreadingWSGIServer(ThreadingMixIn, WSGIServer):
        daemon_threads = True

    class QuietHandler(WSGIRequestHandler):
        def log_message(self, *args):  # noqa: D102 - 测试里不要访问日志
            pass

    server = make_server(
        "127.0.0.1",
        0,
        wsgi_app(app),
        server_class=ThreadingWSGIServer,
        handler_class=QuietHandler,
    )
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    try:
        results: list[bytes] = []

        def hit(tag: str) -> None:
            conn = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
            conn.request("GET", "/whoami", headers={"X-Tag": tag})
            response = conn.getresponse()
            results.append(response.read())
            conn.close()

        workers = [threading.Thread(target=hit, args=(f"t{i}",)) for i in range(4)]
        for worker in workers:
            worker.start()
        for worker in workers:
            worker.join(timeout=10)
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=10)

    assert sorted(results) == [b"t0", b"t1", b"t2", b"t3"]
