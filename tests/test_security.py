"""安全相关的回归测试。

覆盖路径穿越、请求体大小限制、会话与模板转义这些
一旦出问题就属于安全漏洞的地方。
"""

from __future__ import annotations

import pathlib

import pytest

from pboot import Blueprint, Pboot, send_file, send_from_directory


@pytest.fixture()
def dirs(tmp_dir):
    """一个 public 目录和一个不能被访问的 secret 文件。"""
    public = tmp_dir / "public"
    public.mkdir()
    (public / "ok.txt").write_text("OK", encoding="utf-8")
    (tmp_dir / "secret.txt").write_text("SECRET", encoding="utf-8")
    return tmp_dir, public


def test_send_from_directory_blocks_traversal(app, client, dirs):
    root, public = dirs

    @app.route("/download")
    async def download():
        return send_from_directory(str(public), "../secret.txt")

    resp = client.get("/download")
    assert resp.status_code == 404
    assert "SECRET" not in resp.text


def test_send_from_directory_serves_inside_the_directory(app, client, dirs):
    root, public = dirs

    @app.route("/download")
    async def download():
        return send_from_directory(str(public), "ok.txt")

    resp = client.get("/download")
    assert resp.status_code == 200
    assert resp.text == "OK"


def test_send_from_directory_rejects_absolute_path(app, client, dirs):
    root, public = dirs

    @app.route("/download")
    async def download():
        return send_from_directory(str(public), str(root / "secret.txt"))

    assert client.get("/download").status_code == 404


def test_send_file_missing_file_is_404(app, client, dirs):
    root, _ = dirs

    @app.route("/missing")
    async def missing():
        return send_file(str(root / "nope.txt"))

    assert client.get("/missing").status_code == 404


def test_blueprint_static_blocks_traversal(app, client, dirs):
    root, _ = dirs
    static = root / "static"
    static.mkdir()
    (static / "app.css").write_text("body{}", encoding="utf-8")

    bp = Blueprint("cdn", __name__, static_folder=str(static), root_path=str(root))
    app.register_blueprint(bp, url_prefix="/assets")

    # %2E%2E 是 URL 编码后的 ".."，绕过客户端的路径规范化
    resp = client.get("/assets/static/%2E%2E/secret.txt")
    assert resp.status_code == 404
    assert "SECRET" not in resp.text

    resp = client.get("/assets/static/app.css")
    assert resp.status_code == 200
    assert resp.text == "body{}"


def test_max_content_length_is_enforced(app, client):
    app.config["MAX_CONTENT_LENGTH"] = 64

    @app.post("/echo")
    async def echo():
        from pboot import request

        body = await request.body()
        return {"size": len(body)}

    assert client.post("/echo", content=b"x" * 10).status_code == 200
    assert client.post("/echo", content=b"x" * 1024).status_code == 413


def test_max_body_size_argument_wins_over_config():
    application = Pboot("pboot_security", flask_context=True, max_body_size=4096)
    application.config["MAX_CONTENT_LENGTH"] = 64

    @application.post("/echo")
    async def echo():
        from pboot import request

        body = await request.body()
        return {"size": len(body)}

    with application.test_client() as client:
        assert client.post("/echo", content=b"x" * 1024).status_code == 200


def test_debug_setting_is_honoured(app):
    assert app.debug is False

    app.config["DEBUG"] = True
    assert app.debug is True

    app.debug = False
    assert app.debug is False


def test_session_without_secret_key_fails_on_write():
    application = Pboot("pboot_security", flask_context=True)

    @application.route("/set")
    async def set_value():
        from pboot import session

        session["user"] = "x"
        return "ok"

    with application.test_client() as client:
        with pytest.raises(RuntimeError):
            client.get("/set")


def test_session_cookie_is_httponly(app, client):
    app.config["SECRET_KEY"] = "test key"

    @app.route("/set")
    async def set_value():
        from pboot import session

        session["user"] = "x"
        return "ok"

    resp = client.get("/set")
    cookie = resp.headers["set-cookie"]
    assert "httponly" in cookie.lower()
    assert "samesite" not in cookie.lower() or "samesite=none" in cookie.lower()


def test_templates_escape_user_input(app, client, templates_dir):
    app.template_folder = templates_dir
    app._jinja_env = None

    @app.route("/echo/<value>")
    async def echo(value: str):
        from pboot import render_template

        return render_template("escape.html", value=value)

    resp = client.get("/echo/<script>")
    assert resp.status_code == 200
    assert "<script>" not in resp.text
    assert "&lt;script&gt;" in resp.text
