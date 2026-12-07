"""文档里的示例必须真的能跑。

每条用例对应 docs/ 下某一节里的代码片段, 防止文档与实现脱节。
"""

import pytest


def test_quickstart_example(app, client):
    """docs/quickstart.md"""

    @app.route("/")
    async def index():
        return "Hello, Pboot!"

    assert client.get("/").data == b"Hello, Pboot!"


def test_two_routing_styles(app, client):
    """docs/quickstart.md 的两种路由风格。"""

    @app.get("/api/users/{user_id}")
    async def read_user(user_id: int):
        return {"user_id": user_id}

    @app.route("/hello/<name>")
    async def hello(name):
        return f"Hello {name}!"

    assert client.get("/api/users/3").json() == {"user_id": 3}
    assert client.get("/hello/pboot").data == b"Hello pboot!"


def test_return_value_table(app, client):
    """docs/quickstart.md 的返回值表。"""

    @app.route("/str")
    async def as_str():
        return "text"

    @app.route("/bytes")
    async def as_bytes():
        return b"raw"

    @app.route("/dict")
    async def as_dict():
        return {"a": 1}

    @app.route("/tuple")
    async def as_tuple():
        return "body", 201, {"X-Test": "1"}

    assert client.get("/str").headers["content-type"].startswith("text/html")
    assert client.get("/bytes").data == b"raw"
    assert client.get("/dict").json() == {"a": 1}

    rv = client.get("/tuple")
    assert rv.status_code == 201
    assert rv.headers["X-Test"] == "1"


def test_config_sources(app, tmp_dir, monkeypatch):
    """docs/quickstart.md 的配置来源。"""

    monkeypatch.setenv("PBOOT_TEST_VALUE", "from-env")
    app.config.from_prefixed_env()
    assert app.config["TEST_VALUE"] == "from-env"

    (tmp_dir / "conf.py").write_text("VALUE = 42\n", encoding="utf-8")
    app.config.from_pyfile(str(tmp_dir / "conf.py"))
    assert app.config["VALUE"] == 42


def test_routing_converters(app, client):
    """docs/routing.md 的路径转换器。"""

    @app.route("/user/<name>")
    async def by_name(name):
        return name

    @app.route("/user/<int:uid>")
    async def by_int(uid):
        return str(uid)

    @app.route("/item/<float:price>")
    async def by_float(price):
        return str(price)

    @app.route("/files/<path:subpath>")
    async def by_path(subpath):
        return subpath

    assert client.get("/user/dave").data == b"dave"
    assert client.get("/user/7").data == b"7"
    assert client.get("/item/1.5").data == b"1.5"
    assert client.get("/files/a/b/c").data == b"a/b/c"


def test_query_parameters(app, client):
    """docs/routing.md 的查询参数。"""

    from typing import Annotated

    from pboot import Query

    @app.get("/search")
    async def search(q: Annotated[str, Query(max_length=50)] = "", page: int = 1):
        return {"q": q, "page": page}

    assert client.get("/search?q=hi&page=2").json() == {"q": "hi", "page": 2}


def test_request_body_and_form(app, client):
    """docs/routing.md 的请求体与表单。"""

    from pboot.validator import BaseModel

    from pboot import File, Form, UploadFile

    class Item(BaseModel):
        name: str
        price: float = 0.0

    @app.post("/items")
    async def create_item(item: Item):
        return item

    @app.post("/upload")
    async def upload(name: str = Form(...), file: UploadFile = File(...)):
        return {"name": name, "filename": file.filename}

    assert client.post("/items", json={"name": "book"}).json() == {
        "name": "book",
        "price": 0.0,
    }
    rv = client.post("/upload", data={"name": "x"}, files={"file": ("a.txt", b"data")})
    assert rv.json() == {"name": "x", "filename": "a.txt"}


def test_dependency_injection(app, client):
    """docs/routing.md 的依赖注入。"""

    from pboot import Depends

    async def token():
        return "secret"

    async def current_user(t: str = Depends(token)):
        return f"user-of-{t}"

    @app.get("/me")
    async def me(user: str = Depends(current_user)):
        return {"user": user}

    assert client.get("/me").json() == {"user": "user-of-secret"}


def test_flask_style_view_receives_request(app, client):
    """docs/routing.md 里 Flask 风格视图拿请求对象。"""

    @app.route("/items/<int:item_id>")
    async def read_item(item_id, request):
        return {"path": request.path}

    assert client.get("/items/1").json() == {"path": "/items/1"}


def test_response_model_filters_fields(app, client):
    """docs/routing.md 的响应模型。"""

    from pboot.validator import BaseModel

    class Out(BaseModel):
        id: int
        name: str

    @app.get("/out", response_model=Out)
    async def read():
        return {"id": 1, "name": "x", "secret": "dropped"}

    assert client.get("/out").json() == {"id": 1, "name": "x"}


def test_http_exception_and_abort(app, client):
    """docs/routing.md 的异常。"""

    from pboot import HTTPException, abort

    @app.get("/a")
    async def a():
        raise HTTPException(status_code=404, detail="没有这个资源")

    @app.get("/b")
    async def b():
        abort(404, "没有这个资源")

    assert client.get("/a").json() == {"detail": "没有这个资源"}
    assert client.get("/b").json() == {"detail": "没有这个资源"}


def test_error_handlers(app, client):
    """docs/routing.md 的错误处理。"""

    @app.errorhandler(404)
    async def not_found(exc):
        return {"error": "not found"}, 404

    @app.errorhandler(ValueError)
    async def value_error(exc):
        return {"error": str(exc)}, 400

    @app.get("/boom")
    async def boom():
        raise ValueError("bad")

    assert client.get("/missing").json() == {"error": "not found"}
    assert client.get("/boom").json() == {"error": "bad"}


def test_background_tasks(app, client):
    """docs/routing.md 的后台任务。"""

    from pboot import BackgroundTasks

    done = []

    @app.post("/send")
    async def send(tasks: BackgroundTasks):
        tasks.add_task(done.append, "finished")
        return {"scheduled": True}

    assert client.post("/send").json() == {"scheduled": True}
    assert done == ["finished"]


def test_url_for_named_route(app):
    """docs/routing.md 的反向查找。"""

    from pboot import url_for

    @app.get("/items/{item_id}", name="item")
    async def read_item(item_id: int): ...

    with app.test_request_context():
        assert url_for("item", item_id=3) == "/items/3"


def test_websocket_route(app):
    """docs/routing.md 的 WebSocket。"""

    from pboot import WebSocket

    @app.websocket("/ws")
    async def ws(socket: WebSocket):
        await socket.accept()
        await socket.send_text("hello")
        await socket.close()

    with app.test_client().websocket_connect("/ws") as websocket:
        assert websocket.receive_text() == "hello"


def test_context_and_session(app, client):
    """docs/context-and-sessions.md"""

    from pboot import current_app, g, has_app_context, session

    @app.before_request
    async def load_user():
        g.user = "alice"

    @app.route("/me")
    async def me():
        return {"user": g.user, "app": current_app.name}

    @app.route("/login", methods=["POST"])
    async def login():
        session["user"] = "alice"
        return "ok"

    with app.app_context():
        assert has_app_context()

    assert client.get("/me").json()["user"] == "alice"
    client.post("/login")
    assert client.get("/me").json()["app"] == app.name


def test_flash_messages(app, client):
    """docs/context-and-sessions.md 的闪存消息。"""

    from pboot import flash, get_flashed_messages

    @app.route("/submit", methods=["POST"])
    async def submit():
        flash("提交成功")
        return "ok"

    @app.route("/")
    async def index():
        return {"messages": get_flashed_messages()}

    client.post("/submit")
    assert client.get("/").json() == {"messages": ["提交成功"]}
    # 读取后清空
    assert client.get("/").json() == {"messages": []}


def test_request_hooks(app, client):
    """docs/context-and-sessions.md 的请求钩子。"""

    @app.before_request
    async def before(): ...

    @app.after_request
    async def after(response):
        response.headers["X-Frame-Options"] = "DENY"
        return response

    @app.teardown_request
    async def teardown(exc=None): ...

    @app.teardown_appcontext
    async def teardown_app(exc=None): ...

    assert client.get("/").headers["X-Frame-Options"] == "DENY"


def test_after_this_request(app, client):
    """docs/context-and-sessions.md 的单请求响应修改。"""

    from pboot import after_this_request

    @app.route("/")
    async def index():
        @after_this_request
        def add_header(response):
            response.headers["X-Extra"] = "1"

        return "ok"

    assert client.get("/").headers["X-Extra"] == "1"


def test_signals(app, client):
    """docs/context-and-sessions.md 的信号。"""

    from pboot.web.signals import request_finished, request_started

    events = []

    def on_started(sender, **extra):
        events.append("started")

    def on_finished(sender, **extra):
        events.append("finished")

    request_started.connect(on_started)
    request_finished.connect(on_finished)

    try:
        client.get("/")
    finally:
        request_started.disconnect(on_started)
        request_finished.disconnect(on_finished)

    assert events == ["started", "finished"]


def test_template_examples(templated_app, client):
    """docs/templates.md"""

    from pboot import render_template, render_template_string

    @templated_app.context_processor
    def inject():
        return {"current_user": "alice"}

    @templated_app.template_filter("shout")
    def shout(value):
        return value.upper()

    @templated_app.template_test("even")
    def is_even(value):
        return value % 2 == 0

    @templated_app.template_global("answer")
    def answer():
        return 42

    @templated_app.route("/t")
    async def t():
        return render_template_string(
            "{{ current_user }}|{{ 'hi'|shout }}|{{ 2 is even }}|{{ answer() }}"
        )

    assert client.get("/t").data == b"alice|HI|True|42"


def test_blueprint_examples(app, client):
    """docs/blueprints.md"""

    from pboot import Blueprint

    parent = Blueprint("parent", __name__, url_prefix="/parent")
    child = Blueprint("child", __name__, url_prefix="/child")

    @child.get("/items")
    async def items():
        return {"ok": True}

    @child.route("/hello/<name>")
    async def hello(name):
        return f"Hello {name}"

    parent.register_blueprint(child)
    app.register_blueprint(parent)

    assert client.get("/parent/child/items").json() == {"ok": True}
    assert client.get("/parent/child/hello/pboot").data == b"Hello pboot"

    from pboot import url_for

    with app.test_request_context():
        assert url_for("parent.child.items") == "/parent/child/items"


def test_blueprint_app_hooks(app, client):
    """docs/blueprints.md 的应用级蓝图钩子。"""

    from pboot import Blueprint

    bp = Blueprint("bp", __name__)

    @bp.before_app_request
    async def before(): ...

    @bp.after_app_request
    async def after(response):
        response.headers["X-App-Hook"] = "1"
        return response

    app.register_blueprint(bp)

    assert client.get("/").headers["X-App-Hook"] == "1"


def test_cli_examples(tmp_dir, monkeypatch):
    """docs/cli.md 的自定义命令。"""

    from pboot.cli import main as cli
    from pboot.cli.testing import CliRunner

    module_dir = tmp_dir / "clicmd_docs"
    if not module_dir.exists():
        module_dir.mkdir()
    (module_dir / "__init__.py").write_text("", encoding="utf-8")
    (module_dir / "main.py").write_text(
        "from pboot import Pboot\n\n"
        "app = Pboot(__name__, flask_context=True)\n\n"
        "@app.cli.command()\n"
        "def seed():\n"
        '    """填充数据库。"""\n'
        "    from pboot import current_app\n"
        "    print(f'seeding {current_app.name}')\n",
        encoding="utf-8",
    )
    monkeypatch.syspath_prepend(str(tmp_dir))

    runner = CliRunner()
    result = runner.invoke(cli, ["--app", "clicmd_docs.main:app", "seed"])

    assert result.exit_code == 0, result.output
    assert "seeding" in result.output


def test_testing_examples(app, client):
    """docs/testing.md"""

    from pboot import Depends

    async def current_user():
        return "real"

    @app.get("/me")
    async def me(user: str = Depends(current_user)):
        return {"user": user}

    app.dependency_overrides[current_user] = lambda: "fake"

    try:
        assert client.get("/me").json() == {"user": "fake"}
    finally:
        app.dependency_overrides.clear()


def test_session_transaction_example(app, client):
    """docs/testing.md 的会话事务。"""

    @app.route("/me")
    async def me():
        from pboot import session

        return {"user": session.get("user")}

    with client.session_transaction() as sess:
        sess["user"] = "alice"

    assert client.get("/me").json() == {"user": "alice"}


def test_deployment_examples(app, client):
    """docs/deployment.md"""

    @app.route("/health")
    async def health():
        return {"status": "ok"}

    assert client.get("/health").json() == {"status": "ok"}
    assert app.root_path == ""


def test_reference_flask_compat_surface(app):
    """docs/reference.md 里列出的 Flask 兼容 API 都要在。"""

    names = [
        "config",
        "config_class",
        "default_config",
        "debug",
        "testing",
        "secret_key",
        "logger",
        "route",
        "get",
        "post",
        "put",
        "patch",
        "delete",
        "head",
        "options",
        "trace",
        "query",
        "add_url_rule",
        "endpoint",
        "url_for",
        "url_path_for",
        "url_defaults",
        "url_value_preprocessor",
        "before_request",
        "after_request",
        "teardown_request",
        "teardown_appcontext",
        "context_processor",
        "errorhandler",
        "register_error_handler",
        "handle_http_exception",
        "handle_user_exception",
        "handle_exception",
        "should_ignore_error",
        "register_blueprint",
        "iter_blueprints",
        "jinja_env",
        "jinja_loader",
        "jinja_environment",
        "jinja_options",
        "create_jinja_environment",
        "create_global_jinja_loader",
        "select_jinja_autoescape",
        "template_filter",
        "template_test",
        "template_global",
        "add_template_filter",
        "add_template_test",
        "add_template_global",
        "update_template_context",
        "app_context",
        "request_context",
        "test_request_context",
        "static_folder",
        "static_url_path",
        "has_static_folder",
        "send_static_file",
        "get_send_file_max_age",
        "open_resource",
        "open_instance_resource",
        "instance_path",
        "auto_find_instance_path",
        "make_response",
        "redirect",
        "session_interface",
        "session_interface_class",
        "permanent_session_lifetime",
        "test_client",
        "test_cli_runner",
        "cli",
        "make_shell_context",
        "run",
        "asgi_app",
    ]

    missing = [n for n in names if not hasattr(app, n)]
    assert not missing, f"缺少 Flask 兼容 API: {missing}"


def test_reference_blueprint_surface(app):
    """docs/reference.md 里列出的蓝图兼容 API 都要在。"""

    from pboot import Blueprint

    bp = Blueprint("bp", __name__)

    names = [
        "route",
        "get",
        "post",
        "put",
        "patch",
        "delete",
        "head",
        "options",
        "trace",
        "query",
        "add_url_rule",
        "endpoint",
        "before_request",
        "after_request",
        "teardown_request",
        "teardown_appcontext",
        "before_app_request",
        "after_app_request",
        "teardown_app_request",
        "context_processor",
        "app_context_processor",
        "url_defaults",
        "app_url_defaults",
        "url_value_preprocessor",
        "app_url_value_preprocessor",
        "errorhandler",
        "app_errorhandler",
        "register_error_handler",
        "record",
        "record_once",
        "register_blueprint",
        "template_folder",
        "static_folder",
        "static_url_path",
        "has_static_folder",
        "open_resource",
        "send_static_file",
        "get_send_file_max_age",
        "make_setup_state",
        "add_app_template_filter",
        "add_app_template_test",
        "add_app_template_global",
    ]

    missing = [n for n in names if not hasattr(bp, n)]
    assert not missing, f"缺少蓝图兼容 API: {missing}"


def test_sse_example(app, client):
    """docs/reference.md 的 SSE 与 WebSocket 示例。"""
    from pboot import EventSourceResponse, ServerSentEvent

    @app.get("/events", response_class=EventSourceResponse)
    async def events():
        yield ServerSentEvent(data={"count": 3})

    resp = client.get("/events")
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/event-stream")
    assert '"count":3' in resp.text.replace(" ", "")


def test_template_and_static_folder_arguments(tmp_dir):
    """docs/migration-from-flask.md 的构造参数示例。"""
    from pboot import Pboot

    (tmp_dir / "templates").mkdir()
    (tmp_dir / "templates" / "hi.html").write_text("hi {{ name }}", encoding="utf-8")
    (tmp_dir / "static").mkdir()
    (tmp_dir / "static" / "a.css").write_text("body{}", encoding="utf-8")

    application = Pboot(
        "pboot_docs_example",
        flask_context=True,
        template_folder=str(tmp_dir / "templates"),
        static_folder=str(tmp_dir / "static"),
        static_url_path="/assets",
    )

    assert application.template_folder == str(tmp_dir / "templates")
    assert application.static_folder == str(tmp_dir / "static")
    assert application.static_url_path == "/assets"
    assert application.url_for("static", filename="a.css") == "/assets/a.css"


def test_register_blueprint_with_api_router(app, client):
    """docs/reference.md 的 register_blueprint 接受 APIRouter。"""
    from pboot import APIRouter

    router = APIRouter(prefix="/api")

    @router.get("/ping")
    async def ping():
        return {"msg": "pong"}

    app.register_blueprint(router)

    assert client.get("/api/ping").json() == {"msg": "pong"}


def test_upgrade_from_fastapi_minimal(app, client):
    """docs/upgrade-from-fastapi.md 的最小迁移示例。"""
    from pboot.validator import BaseModel

    from pboot import Depends, HTTPException, Pboot

    class Order(BaseModel):
        id: int
        amount: float

    def get_token() -> str:
        return "demo-token"

    application = Pboot(flask_context=True, title="订单服务")

    @application.get("/orders/{order_id}", response_model=Order)
    async def read_order(order_id: int, token: str = Depends(get_token)) -> Order:
        if order_id <= 0:
            raise HTTPException(status_code=404, detail="订单不存在")
        return Order(id=order_id, amount=99.9)

    assert application.title == "订单服务"

    with application.test_client() as test_client:
        resp = test_client.get("/orders/7")
        assert resp.status_code == 200
        assert resp.json() == {"id": 7, "amount": 99.9}

        resp = test_client.get("/orders/0")
        assert resp.status_code == 404


def test_upgrade_from_fastapi_redirect_codes(app, client):
    """docs/upgrade-from-fastapi.md 的重定向差异。"""
    from pboot import redirect
    from pboot.web.responses import RedirectResponse

    @app.get("/old")
    async def old():
        return redirect("/new")

    @app.get("/old-307")
    async def old_307():
        return redirect("/new", code=307)

    resp = client.get("/old")
    assert resp.status_code == 302
    assert resp.headers["location"] == "/new"

    resp = client.get("/old-307")
    assert resp.status_code == 307

    assert RedirectResponse("/new").status_code == 307


def test_upgrade_from_fastapi_json_output(app, client):
    """docs/upgrade-from-fastapi.md 的 JSON 输出差异。"""

    @app.get("/api/x")
    async def api_style():
        return {"a": 1}

    @app.route("/flask-style")
    async def flask_style():
        return {"a": 1}

    assert client.get("/api/x").text == '{"a":1}'
    assert client.get("/flask-style").text == '{"a":1}\n'


def test_upgrade_from_fastapi_test_client_redirects(app, client):
    """docs/upgrade-from-fastapi.md：测试客户端默认不跟随重定向。"""

    @app.get("/login")
    async def login():
        from pboot import redirect

        return redirect("/target")

    @app.get("/target")
    async def target():
        return "ok"

    resp = client.get("/login")
    assert resp.status_code == 302

    resp = client.get("/login", follow_redirects=True)
    assert resp.status_code == 200


def test_upgrade_from_fastapi_lifespan():
    """docs/upgrade-from-fastapi.md 的 lifespan 写法。"""
    from contextlib import asynccontextmanager

    from pboot import Pboot

    events = []

    @asynccontextmanager
    async def lifespan(app: Pboot):
        events.append("startup")
        yield
        events.append("shutdown")

    application = Pboot(flask_context=True, lifespan=lifespan)

    with application.test_client() as client:
        client.get("/")

    assert events == ["startup", "shutdown"]


def test_upgrade_from_fastapi_add_event_handler(app, client):
    """docs/upgrade-from-fastapi.md：add_event_handler 仍然可用。"""
    events = []

    async def on_start() -> None:
        events.append("startup")

    app.add_event_handler("startup", on_start)

    with app.test_client() as client:
        client.get("/")

    assert events == ["startup"]


def test_upgrade_from_fastapi_static_folder(tmp_dir):
    """docs/upgrade-from-fastapi.md：static 目录自动挂载。"""
    from pboot import Pboot

    static = tmp_dir / "static"
    static.mkdir()
    (static / "app.css").write_text("body{}", encoding="utf-8")

    application = Pboot("pboot_docs", flask_context=True, static_folder=str(static))

    with application.test_client() as client:
        resp = client.get("/static/app.css")
        assert resp.status_code == 200
        assert resp.text == "body{}"


def test_upgrade_from_fastapi_static_conflict(tmp_dir):
    """docs/upgrade-from-fastapi.md：自动挂载会盖住同路径的自定义挂载。"""
    from pboot import Pboot
    from pboot.web.staticfiles import StaticFiles

    static = tmp_dir / "static"
    static.mkdir()
    (static / "a.css").write_text("A", encoding="utf-8")

    other = tmp_dir / "other"
    other.mkdir()
    (other / "b.css").write_text("B", encoding="utf-8")

    application = Pboot("pboot_docs", flask_context=True, static_folder=str(static))
    application.mount("/static", StaticFiles(directory=str(other)), name="custom")

    with application.test_client() as client:
        assert client.get("/static/a.css").text == "A"
        # 自定义挂载被自动挂载盖住了
        assert client.get("/static/b.css").status_code == 404


def test_upgrade_from_fastapi_static_folder_can_be_disabled(tmp_dir):
    """docs/upgrade-from-fastapi.md：static_folder=None 关闭自动挂载。"""
    from pboot import Pboot
    from pboot.web.staticfiles import StaticFiles

    other = tmp_dir / "other"
    other.mkdir()
    (other / "b.css").write_text("B", encoding="utf-8")

    application = Pboot("pboot_docs", flask_context=True, static_folder=None)
    assert application.static_folder is None

    application.mount("/static", StaticFiles(directory=str(other)), name="static")

    with application.test_client() as client:
        resp = client.get("/static/b.css")
        assert resp.status_code == 200
        assert resp.text == "B"


def test_upgrade_from_flask_error_page(app, client):
    """docs/upgrade-from-flask.md：Flask 风格的路由返回 HTML 错误页。"""
    from pboot import abort

    @app.route("/abort")
    async def do_abort():
        abort(404)

    resp = client.get("/abort")
    assert resp.status_code == 404
    assert resp.headers["content-type"].startswith("text/html")
    assert "Not Found" in resp.text


def test_upgrade_from_flask_two_routing_styles(app, client):
    """docs/upgrade-from-flask.md：两种路由风格混用。"""

    @app.route("/legacy/<int:id>")
    async def legacy(id: int):
        return f"id={id}"

    @app.get("/modern/{id}")
    async def modern(id: int):
        return {"id": id}

    assert client.get("/legacy/3").text == "id=3"
    assert client.get("/modern/3").json() == {"id": 3}


def test_upgrade_from_flask_forms_work_out_of_the_box(app, client):
    """docs/upgrade-from-flask.md：表单解析开箱即用。"""

    @app.route("/login", methods=["POST"])
    async def login():
        from pboot import request

        form = await request.form()
        return {"name": form["name"]}

    resp = client.post("/login", data={"name": "alice"})
    assert resp.status_code == 200
    assert resp.json() == {"name": "alice"}


def test_upgrade_from_flask_jsonify_format(app, client):
    """docs/upgrade-from-flask.md：jsonify 的输出格式与 Flask 一致。"""

    @app.route("/api")
    async def api():
        from pboot import jsonify

        return jsonify({"a": 1})

    assert client.get("/api").text == '{"a":1}\n'

    app.debug = True
    assert client.get("/api").text == '{\n  "a": 1\n}\n'
