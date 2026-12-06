"""与真实 Flask 的行为对照测试。

这些用例把同一个应用分别跑在 Flask 和 Pboot 上，
比较两者对外的表现是否一致。没有安装 Flask 时自动跳过。

    pip install flask
"""

from __future__ import annotations

import pytest

flask = pytest.importorskip("flask")

from pboot import Pboot  # noqa: E402


@pytest.fixture()
def flask_app():
    app = flask.Flask(__name__)
    app.config["SECRET_KEY"] = "test key"

    @app.route("/hello/<name>")
    def hello(name):
        return f"Hello {name}!"

    @app.route("/redirect")
    def do_redirect():
        return flask.redirect("/hello/pboot")

    @app.route("/json")
    def as_json():
        return flask.jsonify({"a": 1})

    @app.route("/link")
    def link():
        return flask.url_for("hello", name="pboot")

    @app.route("/external")
    def external():
        return flask.url_for("hello", name="pboot", _external=True)

    @app.route("/anchor")
    def anchor():
        return flask.url_for("hello", name="pboot", _anchor="top")

    @app.route("/session")
    def write_session():
        flask.session["user"] = "x"
        return "ok"

    @app.route("/missing")
    def missing():
        flask.abort(404)

    return app


@pytest.fixture()
def pboot_app():
    app = Pboot(__name__, flask_context=True)
    app.config["SECRET_KEY"] = "test key"

    @app.route("/hello/<name>")
    async def hello(name):
        return f"Hello {name}!"

    @app.route("/redirect")
    async def do_redirect():
        from pboot import redirect

        return redirect("/hello/pboot")

    @app.route("/json")
    async def as_json():
        return {"a": 1}

    @app.route("/link")
    async def link():
        from pboot import url_for

        return url_for("hello", name="pboot")

    @app.route("/external")
    async def external():
        from pboot import url_for

        return url_for("hello", name="pboot", _external=True)

    @app.route("/anchor")
    async def anchor():
        from pboot import url_for

        return url_for("hello", name="pboot", _anchor="top")

    @app.route("/session")
    async def write_session():
        from pboot import session

        session["user"] = "x"
        return "ok"

    @app.route("/missing")
    async def missing():
        from pboot import abort

        abort(404)

    return app


def _get(app, path, **kwargs):
    """请求一次，返回 (状态码, 正文, 响应头)。

    响应头统一转成小写键，避免 Werkzeug 与 httpx 的大小写差异。
    """
    with app.test_client() as client:
        resp = client.get(path, **kwargs)
        headers = {key.lower(): value for key, value in resp.headers.items()}
        return resp.status_code, resp.text, headers


def test_path_parameters(flask_app, pboot_app):
    assert _get(flask_app, "/hello/world") == _get(pboot_app, "/hello/world")


def test_redirect_status(flask_app, pboot_app):
    flask_status, _, flask_headers = _get(flask_app, "/redirect")
    pboot_status, _, pboot_headers = _get(pboot_app, "/redirect")

    assert flask_status == pboot_status == 302
    assert flask_headers["location"] == pboot_headers["location"]


def test_json_response(flask_app, pboot_app):
    assert _get(flask_app, "/json")[1] == _get(pboot_app, "/json")[1]


def test_url_for(flask_app, pboot_app):
    assert _get(flask_app, "/link")[1] == _get(pboot_app, "/link")[1] == "/hello/pboot"


def test_url_for_external(flask_app, pboot_app):
    flask_result = _get(flask_app, "/external", headers={"host": "example.com"})
    pboot_result = _get(pboot_app, "/external", headers={"host": "example.com"})

    assert flask_result == pboot_result
    assert flask_result[1].startswith("http://example.com/hello/pboot")


def test_url_for_anchor(flask_app, pboot_app):
    assert _get(flask_app, "/anchor")[1] == _get(pboot_app, "/anchor")[1]
    assert _get(flask_app, "/anchor")[1].endswith("#top")


def test_session_cookie_attributes(flask_app, pboot_app):
    _, _, flask_headers = _get(flask_app, "/session")
    _, _, pboot_headers = _get(pboot_app, "/session")

    flask_attrs = {
        part.strip().lower() for part in flask_headers["set-cookie"].split(";")[1:]
    }
    pboot_attrs = {
        part.strip().lower() for part in pboot_headers["set-cookie"].split(";")[1:]
    }

    assert "httponly" in flask_attrs
    assert "httponly" in pboot_attrs
    assert flask_attrs == pboot_attrs


def test_404(flask_app, pboot_app):
    flask_status, _, _ = _get(flask_app, "/missing")
    pboot_status, _, _ = _get(pboot_app, "/missing")

    assert flask_status == pboot_status == 404


@pytest.mark.filterwarnings("ignore::ResourceWarning")
def test_send_file_disposition(flask_app, pboot_app, tmp_dir):
    """``send_file`` 默认内联展示，加 ``as_attachment`` 才是附件。

    Werkzeug 的 ``send_file`` 在测试客户端里不会关闭文件句柄，
    这里忽略它带来的 ResourceWarning。
    """
    path = tmp_dir / "a.txt"
    path.write_text("hello", encoding="utf-8")

    @flask_app.route("/download")
    def download():
        return flask.send_file(path)

    @pboot_app.route("/download")
    async def download_pboot():
        from pboot import send_file

        return send_file(str(path))

    _, _, flask_headers = _get(flask_app, "/download")
    _, _, pboot_headers = _get(pboot_app, "/download")

    assert flask_headers["content-disposition"].startswith("inline")
    assert pboot_headers["content-disposition"].startswith("inline")
