"""Core routing and response behaviour."""

import pytest

from pboot import Pboot, Response


def test_simple_route(app, client):
    @app.route("/")
    async def index():
        return "Hello World"

    rv = client.get("/")
    assert rv.status_code == 200
    assert rv.data == b"Hello World"
    assert rv.headers["Content-Type"].startswith("text/html")


def test_sync_view(app, client):
    @app.route("/")
    def index():
        return "sync"

    assert client.get("/").data == b"sync"


@pytest.mark.parametrize("method", ["get", "post", "put", "delete", "patch"])
def test_method_route(app, client, method):
    """The FastAPI style methods return JSON."""
    method_route = getattr(app, method)
    client_method = getattr(client, method)

    @method_route("/")
    async def hello():
        return "Hello"

    assert client_method("/").json() == "Hello"


@pytest.mark.parametrize("method", ["get", "post", "put", "delete", "patch"])
def test_flask_style_method_route(app, client, method):
    """The Flask style routes return HTML."""
    method_route = getattr(app, method)
    client_method = getattr(client, method)

    @method_route("/flask/<int:item_id>")
    async def hello(item_id):
        return "Hello"

    assert client_method("/flask/1").data == b"Hello"


def test_route_with_methods(app, client):
    @app.route("/", methods=["GET", "POST"])
    async def index():
        return "Hello World"

    assert client.get("/").data == b"Hello World"
    assert client.post("/").data == b"Hello World"
    assert client.put("/").status_code == 405


def test_dict_return_is_json(app, client):
    @app.route("/")
    async def index():
        return {"hello": "world"}

    rv = client.get("/")
    assert rv.json() == {"hello": "world"}
    assert rv.headers["Content-Type"].startswith("application/json")


def test_tuple_return(app, client):
    @app.route("/")
    async def index():
        return "body", 201, {"X-Test": "yes"}

    rv = client.get("/")
    assert rv.status_code == 201
    assert rv.data == b"body"
    assert rv.headers["X-Test"] == "yes"


def test_tuple_return_with_headers(app, client):
    @app.route("/")
    async def index():
        return "body", {"X-Test": "yes"}

    rv = client.get("/")
    assert rv.status_code == 200
    assert rv.headers["X-Test"] == "yes"


def test_response_object(app, client):
    @app.route("/")
    async def index():
        return Response("raw", status_code=202)

    rv = client.get("/")
    assert rv.status_code == 202
    assert rv.data == b"raw"


def test_path_parameters(app, client):
    @app.route("/users/<int:user_id>")
    async def show(user_id):
        return f"User {user_id}"

    assert client.get("/users/42").data == b"User 42"


def test_path_parameters_string(app, client):
    @app.route("/users/<name>")
    async def show(name):
        return f"User {name}"

    assert client.get("/users/dave").data == b"User dave"


def test_path_parameters_uuid(app, client):
    @app.route("/users/<uuid:user_id>")
    async def show(user_id):
        return str(user_id)

    value = "12345678-1234-5678-1234-567812345678"
    assert client.get(f"/users/{value}").data == value.encode()


def test_path_parameters_path(app, client):
    @app.route("/files/<path:subpath>")
    async def show(subpath):
        return subpath

    assert client.get("/files/a/b/c").data == b"a/b/c"


def test_int_path_parameter_rejects_non_int(app, client):
    @app.route("/users/<int:user_id>")
    async def show(user_id):
        return str(user_id)

    assert client.get("/users/nope").status_code == 404


def test_add_url_rule(app, client):
    async def index():
        return "added"

    app.add_url_rule("/added", "added", index)
    assert client.get("/added").data == b"added"


def test_add_url_rule_requires_view_func(app):
    with pytest.raises(TypeError):
        app.add_url_rule("/x")


def test_endpoint_decorator(app, client):
    @app.route("/custom")
    @app.endpoint("custom")
    async def index():
        return "custom"

    assert app.url_for("custom") == "/custom"


def test_url_for(app, client):
    @app.route("/target")
    async def target():
        return "target"

    @app.route("/link")
    async def link():
        from pboot import url_for

        return url_for("target")

    assert client.get("/link").data == b"/target"


def test_url_for_with_values(app):
    @app.route("/users/<int:user_id>")
    async def show(user_id):
        return ""

    assert app.url_for("show", user_id=3) == "/users/3"


def test_url_for_static_file(app, tmp_dir):
    from pboot.kernel.staticfiles import StaticFiles

    (tmp_dir / "style.css").write_text("body {}", encoding="utf-8")
    app.mount("/static", StaticFiles(directory=str(tmp_dir)), name="static")

    assert app.url_for("static", filename="style.css") == "/static/style.css"


def test_url_for_unknown_endpoint(app):
    from pboot.web.helpers import BuildError

    with pytest.raises(BuildError):
        app.url_for("does-not-exist")


def test_uploaded_files_are_closed_after_the_request(app, client):
    captured = {}

    @app.route("/upload", methods=["POST"])
    async def upload():
        from pboot import request

        form = await request.form()
        captured["file"] = form["file"].file
        return "ok"

    resp = client.post("/upload", files={"file": ("a.txt", b"hello", "text/plain")})
    assert resp.status_code == 200
    assert captured["file"].closed


def test_404(app, client):
    assert client.get("/missing").status_code == 404


def test_405(app, client):
    @app.route("/only-get")
    async def index():
        return "ok"

    assert client.post("/only-get").status_code == 405


def test_head_request(app, client):
    @app.route("/")
    async def index():
        return "body"

    rv = client.head("/")
    assert rv.status_code == 200
    assert rv.data == b""


def test_request_context_is_active(app, client):
    from pboot import has_request_context, request

    @app.route("/")
    async def index():
        assert has_request_context()
        assert request.path == "/"
        return "ok"

    assert client.get("/").status_code == 200


def test_app_context_is_active(app, client):
    from pboot import current_app, has_app_context

    @app.route("/")
    async def index():
        assert has_app_context()
        assert current_app._get_current_object() is app
        return "ok"

    assert client.get("/").status_code == 200


def test_before_and_after_request(app, client):
    @app.before_request
    async def before():
        from pboot import g

        g.value = "before"

    @app.after_request
    async def after(response):
        response.headers["X-Before"] = "yes"
        return response

    @app.route("/")
    async def index():
        from pboot import g

        assert g.value == "before"
        return "ok"

    rv = client.get("/")
    assert rv.headers["X-Before"] == "yes"


def test_before_request_can_short_circuit(app, client):
    @app.before_request
    async def before():
        return "short", 401

    @app.route("/")
    async def index():
        raise AssertionError("should not be called")

    rv = client.get("/")
    assert rv.status_code == 401
    assert rv.data == b"short"


def test_after_this_request(app, client):
    from pboot import after_this_request

    @app.route("/")
    async def index():
        @after_this_request
        def add_header(response):
            response.headers["X-Extra"] = "1"

        return "ok"

    rv = client.get("/")
    assert rv.headers["X-Extra"] == "1"


def test_teardown_request(app, client):
    calls = []

    @app.teardown_request
    async def teardown(exc=None):
        calls.append(exc)

    @app.route("/")
    async def index():
        return "ok"

    assert client.get("/").status_code == 200
    assert len(calls) == 1


def test_subclassing(app):
    class MyPboot(Pboot):
        pass

    my_app = MyPboot(__name__, flask_context=True)
    assert my_app.name == __name__
    assert isinstance(my_app.config, dict)


def test_app_is_asgi_app(app, client):
    @app.route("/")
    async def index():
        return "ok"

    # The app is an ASGI callable.
    assert callable(app)


def test_static_files(tmp_dir):
    static = tmp_dir / "static"
    static.mkdir()
    (static / "file.txt").write_text("static content", encoding="utf-8")

    app = Pboot("pboot_test", flask_context=True)
    app.app_root_path = str(tmp_dir)
    app._register_static_route()

    client = app.test_client()
    rv = client.get("/static/file.txt")
    assert rv.status_code == 200
    assert rv.data == b"static content"


def test_app_root_path(app):
    import os

    assert os.path.isdir(app.app_root_path)


def test_automatic_options(app, client):
    @app.route("/", methods=["GET", "POST"])
    async def index():
        return "Hello World"

    rv = client.open("/", method="OPTIONS")
    assert rv.status_code == 200
    assert "GET" in rv.headers["Allow"]
    assert "POST" in rv.headers["Allow"]


def test_automatic_options_can_be_disabled(app, client):
    @app.route("/", provide_automatic_options=False)
    async def index():
        return "Hello World"

    assert client.open("/", method="OPTIONS").status_code == 405


def test_url_value_preprocessor(app, client):
    from pboot import request

    @app.url_value_preprocessor
    def process(request):
        request.path_params["extra"] = "value"

    @app.route("/items/<item_id>")
    async def item(item_id):
        return {"extra": request.path_params.get("extra")}

    assert client.get("/items/1").json() == {"extra": "value"}


def test_url_defaults(app):
    @app.url_defaults
    def defaults(endpoint, values):
        if endpoint == "target":
            values.setdefault("item_id", 7)
        return values

    @app.route("/items/<int:item_id>")
    async def target(item_id):
        return ""

    assert app.url_for("target") == "/items/7"


def test_open_resource(app, tmp_dir):
    (tmp_dir / "data.txt").write_text("content", encoding="utf-8")
    app.app_root_path = str(tmp_dir)

    with app.open_resource("data.txt") as f:
        assert f.read() == b"content"


def test_instance_path(app):
    assert isinstance(app.instance_path, str)


def test_response_status_string(app, client):
    from pboot.web.wrappers import Response

    assert Response("x", status_code=201).status == "201 Created"
    assert Response("x", status_code=404).status == "404 Not Found"
    # 非标准状态码也不应该抛异常。
    assert Response("x", status_code=599).status.startswith("599")


def test_url_defaults_on_blueprint(app, client):
    from pboot import Blueprint

    bp = Blueprint("bp", __name__)

    @bp.url_defaults
    def defaults(endpoint, values):
        if endpoint.endswith("target"):
            values.setdefault("item_id", 7)
        return values

    @bp.route("/items/<int:item_id>")
    async def target(item_id):
        return str(item_id)

    app.register_blueprint(bp)

    assert client.get("/items/3").data == b"3"
    assert app.url_for("bp.target") == "/items/7"


def test_logger_can_emit(app):
    import logging

    from pboot.web.logging import default_handler

    record = logging.LogRecord("pboot", logging.INFO, "f", 1, "msg", None, None)
    default_handler.emit(record)


def test_json_serializes_date(app):
    import datetime

    with app.app_context():
        assert "2024" in app.json.dumps(datetime.date(2024, 1, 1))


def test_flask_route_with_blueprint_registered(app, client):
    """回归: 同时存在 Flask 风格路由与蓝图路由时, 两者都要能匹配。"""
    from pboot import Blueprint

    bp = Blueprint("api", __name__, url_prefix="/api")

    @bp.get("/items/{item_id}")
    async def item(item_id: int):
        return {"id": item_id}

    @app.route("/hello/<name>")
    async def hello(name):
        return f"Hello {name}"

    @app.route("/date")
    async def date_route():
        return "date"

    app.register_blueprint(bp)

    assert client.get("/hello/pboot").status_code == 200
    assert client.get("/api/items/9").status_code == 200
    assert client.get("/date").status_code == 200


def test_openapi_version_matches_package_version(app, client):
    import pboot

    info = client.get("/openapi.json").json()["info"]
    assert info["version"] == pboot.__version__


def test_url_for_static_file_without_static_folder(app):
    """静态目录不存在时，URL 依然可以生成。"""
    app.static_folder = "static"
    app.static_url_path = "/static"

    assert app.url_for("static", filename="a.css") == "/static/a.css"


def test_url_for_external(app, client):
    from pboot import url_for

    @app.route("/index")
    async def index():
        return ""

    @app.route("/link")
    async def link():
        return url_for("index", _external=True)

    resp = client.get("/link", headers={"host": "example.com"})
    assert resp.text == "http://example.com/index"


def test_url_for_anchor_and_method(app):
    @app.route("/index")
    async def index():
        return ""

    assert app.url_for("index", _anchor="top") == "/index#top"
    assert app.url_for("index", _method="POST") == "/index?_method=POST"
    assert app.url_for("index", _external=True, _scheme="https").startswith("https://")
