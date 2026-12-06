from pboot.web.testing import PbootClient, PbootResponse


def test_client_returns_response_wrapper(app, client):
    @app.route("/")
    async def index():
        return "ok"

    rv = client.get("/")
    assert isinstance(rv, PbootResponse)
    assert rv.status_code == 200


def test_response_data_and_text(app, client):
    @app.route("/")
    async def index():
        return "body"

    rv = client.get("/")
    assert rv.data == b"body"
    assert rv.get_data() == b"body"
    assert rv.get_data(as_text=True) == "body"
    assert rv.text == "body"


def test_response_status(app, client):
    @app.route("/")
    async def index():
        return "ok", 201

    rv = client.get("/")
    assert rv.status_code == 201
    assert rv.status.startswith("201")


def test_client_methods(app, client):
    @app.route("/", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
    async def index():
        return "ok"

    for method in ("get", "post", "put", "patch", "delete"):
        assert getattr(client, method)("/").status_code == 200


def test_client_open_with_method(app, client):
    @app.route("/", methods=["GET", "POST"])
    async def index():
        return "ok"

    assert client.open("/", method="POST").status_code == 200


def test_client_headers(app, client):
    @app.route("/")
    async def index():
        from pboot import request

        return request.headers.get("X-Custom", "missing")

    assert client.get("/", headers={"X-Custom": "value"}).data == b"value"


def test_client_query_params(app, client):
    @app.route("/")
    async def index():
        from pboot import request

        return request.args.get("q", "")

    assert client.get("/?q=search").data == b"search"


def test_session_transaction(app, client):
    @app.route("/")
    async def index():
        from pboot import session

        return session.get("value", "missing")

    with client.session_transaction() as sess:
        sess["value"] = "preset"

    assert client.get("/").data == b"preset"


def test_client_cookies(app, client):
    @app.route("/")
    async def index():
        from pboot import request

        return request.cookies.get("token", "missing")

    client.cookies.set("token", "abc")
    assert client.get("/").data == b"abc"


def test_client_as_context_manager(app):
    with app.test_client() as client:

        @app.route("/")
        async def index():
            return "ok"

        assert client.get("/").status_code == 200


def test_client_type(app):
    client = app.test_client()
    assert isinstance(client, PbootClient)


def test_response_flask_methods(app):
    """Flask 风格的响应方法：get_json / mimetype / is_json。"""

    @app.route("/json")
    async def json_view():
        return {"a": 1}

    @app.route("/text")
    async def text_view():
        return "hello"

    client = app.test_client()

    resp = client.get("/json")
    assert resp.get_json() == {"a": 1}
    assert resp.json() == {"a": 1}
    assert resp.mimetype == "application/json"
    assert resp.is_json is True

    resp = client.get("/text")
    assert resp.get_data(as_text=True) == "hello"
    assert resp.mimetype == "text/html"
    assert resp.is_json is False
