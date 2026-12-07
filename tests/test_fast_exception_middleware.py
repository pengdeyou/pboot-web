"""``FastExceptionMiddleware`` 的语义对齐测试。

对照 ``starlette.middleware.exceptions.ExceptionMiddleware``：状态码处理器、
异常类处理器、同步处理器线程池、已开始响应后的报错、traceback 清理。
"""

import pytest

from pboot import Pboot
from pboot.web.testclient import TestClient


class Boom(Exception):
    pass


def build():
    app = Pboot(flask_context=False)

    @app.get("/raise-http")
    async def raise_http():
        raise __import__(
            "pboot.kernel.exceptions", fromlist=["HTTPException"]
        ).HTTPException(status_code=418, detail="teapot", headers={"x-tea": "1"})

    @app.get("/raise-boom")
    async def raise_boom():
        raise Boom("kaboom")

    @app.get("/ok")
    async def ok():
        return {"ok": True}

    return app


def test_http_exception_default_handler():
    with TestClient(build()) as client:
        r = client.get("/raise-http")
        assert r.status_code == 418
        assert r.json() == {"detail": "teapot"}
        assert r.headers["x-tea"] == "1"


def test_status_handler_overrides_http_exception():
    app = build()

    async def handler(request, exc):
        from pboot.kernel.responses import JSONResponse

        return JSONResponse({"custom": exc.status_code}, status_code=418)

    app.add_exception_handler(418, handler)
    with TestClient(app) as client:
        r = client.get("/raise-http")
        assert r.json() == {"custom": 418}


def test_exception_class_handler_async():
    app = build()

    async def handler(request, exc):
        from pboot.kernel.responses import PlainTextResponse

        assert isinstance(exc, Boom)
        return PlainTextResponse("handled:" + str(exc), status_code=400)

    app.add_exception_handler(Boom, handler)
    with TestClient(app) as client:
        r = client.get("/raise-boom")
        assert r.status_code == 400
        assert r.text == "handled:kaboom"


def test_exception_class_handler_sync_runs_in_threadpool():
    app = build()
    seen = {}

    def handler(request, exc):
        import threading

        from pboot.kernel.responses import PlainTextResponse

        seen["thread"] = threading.current_thread()
        return PlainTextResponse("sync", status_code=400)

    app.add_exception_handler(Boom, handler)
    with TestClient(app) as client:
        r = client.get("/raise-boom")
        assert r.status_code == 400
        assert r.text == "sync"
        assert seen["thread"] is not None


def test_unhandled_exception_still_500():
    app = build()
    with TestClient(app, raise_server_exceptions=False) as client:
        r = client.get("/raise-boom")
        assert r.status_code == 500


def test_handler_missing_reraises():
    app = build()
    with TestClient(app, raise_server_exceptions=True) as client:
        with pytest.raises(Boom):
            client.get("/raise-boom")


def test_normal_path_unaffected():
    with TestClient(build()) as client:
        assert client.get("/ok").json() == {"ok": True}
        assert client.get("/nope").status_code == 404


def test_response_started_handler_not_applied():
    """响应已开始后异常不再走处理器（与 PbootApp 一致：报 RuntimeError）。"""
    app = Pboot(flask_context=False)
    called = []

    @app.get("/half")
    async def half():
        from pboot.kernel.responses import StreamingResponse

        async def gen():
            yield b"a"
            raise Boom("late")

        return StreamingResponse(gen(), media_type="text/plain")

    async def handler(request, exc):
        from pboot.kernel.responses import PlainTextResponse

        called.append(True)
        return PlainTextResponse("handled", status_code=400)

    app.add_exception_handler(Boom, handler)
    with TestClient(app, raise_server_exceptions=False) as client:
        r = client.get("/half")
        assert r.status_code == 200
    assert called == []


def test_traceback_cleared_after_handling():
    app = build()
    captured = {}

    async def handler(request, exc):
        from pboot.kernel.responses import PlainTextResponse

        captured["exc"] = exc
        return PlainTextResponse("handled", status_code=400)

    app.add_exception_handler(Boom, handler)
    with TestClient(app) as client:
        client.get("/raise-boom")
    assert captured["exc"].__traceback__ is None
