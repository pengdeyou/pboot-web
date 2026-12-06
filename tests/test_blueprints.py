from pboot import Blueprint


def test_blueprint_route(app, client):
    bp = Blueprint("bp", __name__)

    @bp.route("/hello")
    async def hello():
        return "hello"

    app.register_blueprint(bp)

    assert client.get("/hello").data == b"hello"


def test_blueprint_url_prefix(app, client):
    bp = Blueprint("bp", __name__, url_prefix="/api")

    @bp.route("/hello")
    async def hello():
        return "hello"

    app.register_blueprint(bp)

    assert client.get("/api/hello").data == b"hello"
    assert client.get("/hello").status_code == 404


def test_blueprint_url_prefix_at_registration(app, client):
    bp = Blueprint("bp", __name__)

    @bp.route("/hello")
    async def hello():
        return "hello"

    app.register_blueprint(bp, url_prefix="/v2")

    assert client.get("/v2/hello").data == b"hello"


def test_blueprint_endpoint_name(app, client):
    bp = Blueprint("bp", __name__)

    @bp.route("/hello")
    async def hello():
        return "hello"

    app.register_blueprint(bp)

    assert app.url_for("bp.hello") == "/hello"


def test_blueprint_nested(app, client):
    parent = Blueprint("parent", __name__, url_prefix="/parent")
    child = Blueprint("child", __name__, url_prefix="/child")

    @child.route("/hello")
    async def hello():
        return "nested"

    parent.register_blueprint(child)
    app.register_blueprint(parent)

    assert client.get("/parent/child/hello").data == b"nested"


def test_blueprint_hooks(app, client):
    bp = Blueprint("bp", __name__)

    @bp.before_request
    async def before():
        from pboot import g

        g.bp = True

    @bp.after_request
    async def after(response):
        response.headers["X-Bp"] = "1"
        return response

    @bp.route("/hello")
    async def hello():
        from pboot import g

        assert g.bp is True
        return "hello"

    @app.route("/other")
    async def other():
        return "other"

    app.register_blueprint(bp)

    assert client.get("/hello").headers["X-Bp"] == "1"
    assert "X-Bp" not in client.get("/other").headers


def test_blueprint_context_processor(app, client):
    bp = Blueprint("bp", __name__)

    @bp.context_processor
    def inject():
        return {"injected": "value"}

    @bp.route("/hello")
    async def hello():
        from pboot import current_app

        context = current_app.update_template_context({})
        assert context["injected"] == "value"
        return "hello"

    app.register_blueprint(bp)

    assert client.get("/hello").status_code == 200


def test_blueprint_error_handler(app, client):
    bp = Blueprint("bp", __name__)

    @bp.errorhandler(404)
    async def not_found(exc):
        return {"error": "bp not found"}, 404

    @bp.route("/missing")
    async def missing():
        from pboot import abort

        abort(404)

    app.register_blueprint(bp)

    rv = client.get("/missing")
    assert rv.status_code == 404
    assert rv.json() == {"error": "bp not found"}


def test_blueprint_record(app, client):
    bp = Blueprint("bp", __name__)

    def record(state):
        state.app.add_url_rule("/recorded", "recorded", recorded)

    async def recorded():
        return "recorded"

    bp.record(record)
    app.register_blueprint(bp)

    assert client.get("/recorded").data == b"recorded"


def test_blueprint_registered_in_app(app):
    bp = Blueprint("bp", __name__)
    app.register_blueprint(bp)

    assert "bp" in app.blueprints
    assert list(app.iter_blueprints()) == [bp]


def test_blueprint_static_and_template_folders():
    bp = Blueprint("bp", __name__, static_folder="static", template_folder="templates")
    assert bp.static_folder == "static"
    assert bp.template_folder == "templates"


def test_blueprint_fastapi_style_route(app, client):
    bp = Blueprint("api", __name__, url_prefix="/api")

    @bp.get("/items/{item_id}")
    async def item(item_id: int):
        return {"id": item_id}

    app.register_blueprint(bp)

    rv = client.get("/api/items/7")
    assert rv.json() == {"id": 7}
    assert "/api/items/{item_id}" in client.get("/openapi.json").json()["paths"]


def test_blueprint_flask_style_route(app, client):
    bp = Blueprint("api", __name__, url_prefix="/api")

    @bp.route("/hello/<name>")
    async def hello(name):
        return f"Hello {name}"

    app.register_blueprint(bp)

    assert client.get("/api/hello/pboot").data == b"Hello pboot"


def test_blueprint_method_decorators(app, client):
    bp = Blueprint("api", __name__)

    @bp.post("/create")
    async def create():
        return {"created": True}

    @bp.delete("/remove")
    async def remove():
        return {"removed": True}

    app.register_blueprint(bp)

    assert client.post("/create").json() == {"created": True}
    assert client.delete("/remove").json() == {"removed": True}


def test_blueprint_url_for_fastapi_style(app):
    bp = Blueprint("api", __name__, url_prefix="/api")

    @bp.get("/items/{item_id}")
    async def item(item_id: int):
        return {"id": item_id}

    app.register_blueprint(bp)

    assert app.url_for("api.item", item_id=3) == "/api/items/3"


def test_blueprint_url_for_flask_style(app):
    bp = Blueprint("api", __name__, url_prefix="/api")

    @bp.route("/hello/<name>")
    async def hello(name):
        return name

    app.register_blueprint(bp)

    assert app.url_for("api.hello", name="x") == "/api/hello/x"


def test_register_blueprint_accepts_api_router(app, client):
    from pboot import APIRouter

    router = APIRouter(prefix="/api")

    @router.get("/ping")
    async def ping():
        return {"msg": "pong"}

    app.register_blueprint(router)

    resp = client.get("/api/ping")
    assert resp.status_code == 200
    assert resp.json() == {"msg": "pong"}
    assert app.url_for("ping") == "/api/ping"


def test_blueprint_static_folder(app, client, tmp_dir):
    """蓝图带静态目录时，会挂到 {url_prefix}/{static_url_path}/<filename>。"""
    from pboot import Blueprint

    static_dir = tmp_dir / "assets"
    static_dir.mkdir()
    (static_dir / "app.css").write_text("body{}", encoding="utf-8")

    bp = Blueprint(
        "cdn",
        __name__,
        static_folder=str(static_dir),
        root_path=str(tmp_dir),
    )
    app.register_blueprint(bp, url_prefix="/assets")

    resp = client.get("/assets/assets/app.css")
    assert resp.status_code == 200
    assert resp.text == "body{}"
    assert app.url_for("cdn.static", filename="app.css") == "/assets/assets/app.css"


def test_before_request_runs_for_fastapi_style_blueprint_routes(app, client):
    """FastAPI 风格的蓝图路由也要跑 before_request 钩子。

    否则应用级的鉴权钩子会被绕过。
    """
    from pboot import Blueprint

    calls = []

    @app.before_request
    async def guard():
        calls.append("app")

    bp = Blueprint("api", __name__, url_prefix="/api")

    @bp.get("/list")
    async def api_list():
        return {"ok": True}

    @bp.route("/legacy/<int:pk>")
    async def legacy(pk: int):
        return {"ok": True}

    app.register_blueprint(bp)

    calls.clear()
    assert client.get("/api/list").status_code == 200
    assert calls == ["app"]

    calls.clear()
    assert client.get("/api/legacy/1").status_code == 200
    assert calls == ["app"]


def test_blueprint_before_request_runs_for_fastapi_style_routes(app, client):
    """蓝图自己的钩子对 FastAPI 风格路由同样生效。"""
    from pboot import Blueprint

    calls = []

    bp = Blueprint("api", __name__, url_prefix="/api")

    @bp.get("/list")
    async def api_list():
        return {"ok": True}

    @bp.before_request
    async def bp_guard():
        calls.append("bp")

    app.register_blueprint(bp)

    calls.clear()
    assert client.get("/api/list").status_code == 200
    assert calls == ["bp"]


def test_before_request_can_block_fastapi_style_routes(app, client):
    """before_request 返回响应时可以短路请求。"""
    from pboot import Blueprint, Response

    bp = Blueprint("api", __name__, url_prefix="/api")

    @bp.get("/list")
    async def api_list():
        return {"ok": True}

    @app.before_request
    async def guard():
        return Response("denied", status_code=401)

    app.register_blueprint(bp)

    resp = client.get("/api/list")
    assert resp.status_code == 401
    assert resp.text == "denied"
