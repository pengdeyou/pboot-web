"""热路径上两处「改读便宜来源」的回归测试。

1. ``PbootAPIRoute`` 的钩子包装：没有注册任何 Flask 钩子时直接进原处理器，
   但路由建好之后再注册钩子仍然要生效。
2. 路由处理器从 ``scope["core.telemetry"]`` 取遥测数据，而不再每请求走一次
   OTel 上下文查询。
"""

from pboot import Pboot, request
from pboot.web.telemetry._asgi import _RequestTelemetry
from pboot.web.testclient import TestClient


def test_hooks_registered_after_routes_still_apply():
    app = Pboot(flask_context=True)

    @app.get("/a")
    async def a():
        return {"a": 1}

    @app.before_request
    def block():
        if request.path == "/a":
            return {"blocked": True}

    @app.after_request
    def tag(response):
        response.headers["x-after"] = "1"
        return response

    with TestClient(app) as client:
        r = client.get("/a")
    assert r.status_code == 200
    assert r.json() == {"blocked": True}
    assert r.headers["x-after"] == "1"


def test_without_hooks_request_is_untouched():
    app = Pboot()

    @app.get("/plain")
    async def plain():
        return {"ok": True}

    with TestClient(app) as client:
        r = client.get("/plain")
    assert r.json() == {"ok": True}
    assert "x-after" not in r.headers


def test_after_this_request_still_runs_without_hooks():
    from pboot import after_this_request

    app = Pboot(flask_context=True)

    @app.get("/b")
    async def b():
        @after_this_request
        def tag(response):
            response.headers["x-this"] = "1"
            return response

        return {"b": 2}

    with TestClient(app) as client:
        r = client.get("/b")
    assert r.json() == {"b": 2}
    assert r.headers["x-this"] == "1"


def test_flask_route_automatic_options():
    app = Pboot(flask_context=True)

    @app.route("/c", methods=["GET"])
    def c():
        return "hello"

    with TestClient(app) as client:
        r = client.request("OPTIONS", "/c")
        assert r.status_code == 200
        assert "GET" in r.headers["allow"]
        assert client.get("/c").text == "hello"


def test_scope_telemetry_helper():
    from pboot.web.routing import _scope_telemetry_data

    telemetry = _RequestTelemetry(span=None, span_method="GET")
    assert _scope_telemetry_data({"pboot.web.telemetry": telemetry}) is telemetry.data
    assert _scope_telemetry_data({}) is None


def test_handler_picks_up_telemetry_from_scope():
    """处理器必须能从 scope 拿到遥测对象，而这条路径不经过 OTel 上下文。"""

    class FakeTelemetryMiddleware:
        def __init__(self, app):
            self.app = app
            self.created = None

        async def __call__(self, scope, receive, send):
            if scope["type"] != "http":
                await self.app(scope, receive, send)
                return
            telemetry = _RequestTelemetry(span=None, span_method=scope["method"])
            scope["pboot.web.telemetry"] = telemetry
            self.created = telemetry
            await self.app(scope, receive, send)

    app = Pboot(flask_context=False)
    app.add_middleware(FakeTelemetryMiddleware)

    @app.get("/t")
    async def t():
        return {"ok": True}

    with TestClient(app) as client:
        assert client.get("/t").json() == {"ok": True}

    # 处理器把 request 写进了 telemetry.data，说明它读到了同一个对象。
    middleware = app.middleware_stack
    while not isinstance(middleware, FakeTelemetryMiddleware):
        middleware = middleware.app
    assert middleware.created is not None
    assert middleware.created.data.request is not None
