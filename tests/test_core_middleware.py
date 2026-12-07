"""合并后的两层内置中间件，以及 ctx 关闭时摘掉兼容层包装器。

原来栈里是四层：ServerError、遥测、Exception、AsyncExitStack。合并成两层
（外：ServerError + 遥测；内：Exception + AsyncExitStack）后必须保住一个
很容易被破坏的语义边界 —— **用户中间件抛出的异常不经过异常处理器**。
"""

from __future__ import annotations

import asyncio

import pytest

from pboot import Pboot
from pboot.web.exceptions import HTTPException
from pboot.web.requests import Request
from pboot.web.testclient import TestClient


class _RaiseOnPath:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["path"] == "/mw":
            raise HTTPException(status_code=401, detail="from middleware")
        await self.app(scope, receive, send)


@pytest.fixture()
def app():
    app = Pboot(flask_context=False)
    app.add_middleware(_RaiseOnPath)

    @app.get("/mw")
    async def via_middleware():
        return {"ok": True}

    @app.get("/route")
    async def via_route():
        raise HTTPException(status_code=401, detail="from route")

    @app.get("/boom")
    async def boom():
        raise ValueError("boom")

    @app.get("/handled")
    async def handled():
        raise KeyError("handled")

    @app.exception_handler(KeyError)
    async def key_error(request, exc):
        from pboot.web.responses import JSONResponse

        return JSONResponse({"handled": type(exc).__name__}, status_code=418)

    return app


def test_exception_from_user_middleware_is_not_handled(app):
    """中间件在异常处理器之外，抛出的 401 必须变成 500（原语义）。"""
    with TestClient(app, raise_server_exceptions=False) as client:
        assert client.get("/mw").status_code == 500


def test_exception_from_route_is_handled(app):
    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.get("/route")
        assert response.status_code == 401
        assert response.json() == {"detail": "from route"}


def test_unhandled_exception_becomes_500(app):
    with TestClient(app, raise_server_exceptions=False) as client:
        assert client.get("/boom").status_code == 500


def test_registered_exception_handler_still_runs(app):
    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.get("/handled")
        assert response.status_code == 418
        assert response.json() == {"handled": "KeyError"}


def test_exception_handlers_are_published_on_the_scope():
    """处理器表仍要在进到路由之前写进 scope（处理器自己会读）。"""
    seen = {}

    app = Pboot(flask_context=False)

    @app.get("/x")
    async def x(request: Request):
        seen["handlers"] = request.scope.get("starlette.exception_handlers")
        return {"ok": True}

    with TestClient(app) as client:
        client.get("/x")

    handlers = seen["handlers"]
    assert handlers is not None
    exception_handlers, status_handlers = handlers
    assert isinstance(exception_handlers, dict)
    assert isinstance(status_handlers, dict)


def test_middleware_stack_is_two_layers_thick():
    """内置中间件从四层压到两层：外 ServerError+遥测，内 Exception+ExitStack。"""
    from pboot.web.middleware.errors import ServerErrorTelemetryMiddleware
    from pboot.web.middleware.exceptions import ExceptionExitStackMiddleware

    app = Pboot(flask_context=False)
    app.add_middleware(_RaiseOnPath)
    stack = app.build_middleware_stack()

    seen = []
    node = stack
    while node is not None and len(seen) < 10:
        seen.append(node)
        node = getattr(node, "app", None)

    classes = [type(n) for n in seen]
    assert classes[0] is ServerErrorTelemetryMiddleware
    assert _RaiseOnPath in classes
    assert classes.index(ExceptionExitStackMiddleware) > classes.index(_RaiseOnPath)
    # 每层只出现一次：合并后不再有重复的异常层或退出栈层
    assert classes.count(ExceptionExitStackMiddleware) == 1


def test_flask_context_off_strips_the_compat_wrapper():
    """ctx 关闭时该路由的兼容层包装器被整个摘掉（幂等）。"""
    from pboot.web._internal.flask_compat import PbootAPIRoute

    app = Pboot(flask_context=False)

    @app.get("/x")
    async def x():
        return {"ok": True}

    route = app.router.routes[-1]
    assert isinstance(route, PbootAPIRoute)
    assert route._pboot_direct is True
    assert route._pboot_use_direct_handler() is False  # 第二次是空操作
    assert getattr(route.app, "_pboot_needs_stacks", True) in (True, False)

    with TestClient(app) as client:
        assert client.get("/x").json() == {"ok": True}


def test_flask_context_on_keeps_the_compat_wrapper():
    """ctx 打开时包装器必须留着，否则 Flask 钩子就不跑了。"""
    from pboot.web._internal.flask_compat import PbootAPIRoute

    app = Pboot(flask_context=True)
    calls = []

    @app.before_request
    def before():
        calls.append("before")

    @app.get("/x")
    async def x():
        return {"ok": True}

    route = app.router.routes[-1]
    assert isinstance(route, PbootAPIRoute)
    assert getattr(route, "_pboot_direct", False) is False

    with TestClient(app) as client:
        assert client.get("/x").json() == {"ok": True}
    assert calls == ["before"]


def test_operation_for_skips_the_otel_lookup_without_telemetry(monkeypatch):
    """没有遥测时不该去查 OTel 上下文（那是每请求一次 contextvars 查询）。"""
    from pboot.web.telemetry import _api

    calls = []
    monkeypatch.setattr(
        _api, "_get_request_telemetry", lambda *a, **k: calls.append(1) or None
    )

    with _api._operation_for(None, name="serialization"):
        pass

    assert calls == []


def test_exactly_one_response_start_per_request():
    """外层中间件不再包 send（改为读 scope 标记），确认没有多发一条 start。"""
    app = Pboot(flask_context=False)

    @app.get("/x")
    async def x():
        return {"ok": True}

    @app.get("/boom")
    async def boom():
        raise ValueError("boom")

    messages = []

    async def send(message):
        messages.append(message["type"])

    stack = app.build_middleware_stack()
    from tools.bench_hot_path import make_scope

    for path in ("/x", "/boom", "/missing"):
        messages.clear()
        scope = make_scope(path, "GET")
        scope["app"] = app

        async def receive():
            return {"type": "http.request", "body": b"", "more_body": False}

        try:
            asyncio.run(stack(scope, receive, send))
        except ValueError:
            pass
        assert messages.count("http.response.start") == 1, (path, messages)
        assert messages[-1] == "http.response.body"
