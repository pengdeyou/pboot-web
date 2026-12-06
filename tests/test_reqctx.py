"""Request context behaviour."""

import pytest

from pboot import has_app_context, has_request_context
from pboot.web.globals import request


def test_request_context_proxy(app, client):
    @app.route("/")
    async def index():
        assert request.path == "/"
        assert request.method == "GET"
        assert request.method == "GET"
        return "ok"

    assert client.get("/").status_code == 200


def test_request_query_args(app, client):
    @app.route("/")
    async def index():
        assert request.args["a"] == "1"
        assert request.query_params["a"] == "1"
        return "ok"

    assert client.get("/?a=1").status_code == 200


def test_request_headers_and_cookies(app, client):
    @app.route("/")
    async def index():
        assert request.headers["X-Test"] == "yes"
        assert request.cookies["foo"] == "bar"
        return "ok"

    client.cookies.set("foo", "bar")
    assert client.get("/", headers={"X-Test": "yes"}).status_code == 200


def test_request_endpoint_and_blueprint(app, client):
    @app.route("/")
    async def index():
        assert request.endpoint == "index"
        assert request.blueprint is None
        assert request.view_args == {}
        return "ok"

    assert client.get("/").status_code == 200


def test_request_body(app, client):
    @app.route("/", methods=["POST"])
    async def index():
        data = await request.json()
        assert data == {"a": 1}
        return "ok"

    assert client.post("/", json={"a": 1}).status_code == 200


def test_request_form(app, client):
    @app.route("/", methods=["POST"])
    async def index():
        form = await request.form()
        assert form["name"] == "pboot"
        return "ok"

    assert client.post("/", data={"name": "pboot"}).status_code == 200


def test_request_values(app, client):
    @app.route("/", methods=["POST"])
    async def index():
        values = await request.values()
        assert values["a"] == "1"
        assert values["b"] == "2"
        return "ok"

    assert client.post("/?a=1", data={"b": "2"}).status_code == 200


def test_has_request_context_outside(app):
    assert has_request_context() is False


def test_has_app_context_outside(app):
    assert has_app_context() is False


def test_request_context_manually(app):
    with app.test_request_context("/path?q=1") as ctx:
        assert has_request_context()
        assert ctx.request.path == "/path"
        assert ctx.request.args["q"] == "1"


def test_g_is_request_scoped(app, client):
    @app.route("/set")
    async def set_value():
        from pboot import g

        g.value = "one"
        return "ok"

    @app.route("/get")
    async def get_value():
        from pboot import g

        return getattr(g, "value", "missing")

    client.get("/set")
    assert client.get("/get").data == b"missing"


def test_after_this_request_requires_context(app):
    from pboot import after_this_request

    with pytest.raises(RuntimeError):
        after_this_request(lambda response: response)


def test_copy_current_request_context(app, client):
    from pboot import copy_current_request_context

    seen = {}

    @app.route("/")
    async def index():
        @copy_current_request_context
        async def worker():
            seen["path"] = request.path

        await worker()
        return "ok"

    client.get("/")
    assert seen["path"] == "/"


def test_request_context_not_leaked(app, client):
    @app.route("/")
    async def index():
        return "ok"

    client.get("/")
    assert has_request_context() is False
    assert has_app_context() is False
