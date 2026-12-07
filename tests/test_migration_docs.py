"""迁移文档里写下的差异，必须真的是这样。

文档说「FastAPI 风格 JSON 逐字节一致、Flask 风格多一个结尾换行」「redirect 是 302」
「未匹配的 404 是 JSON、Flask 风格 abort 是 HTML」「static/ 自动挂载优先于同前缀 mount」,
这几条一旦被改掉，迁移的人会按错的预期改代码，所以钉成用例。
"""

from __future__ import annotations

from pboot import Pboot, abort, redirect
from pboot.web.staticfiles import StaticFiles


def test_fastapi_style_json_has_no_trailing_newline(app, client):
    @app.get("/j")
    async def j():
        return {"a": 1}

    assert client.get("/j").data == b'{"a":1}'


def test_flask_style_json_has_trailing_newline(app, client):
    @app.route("/j")
    async def j():
        return {"a": 1}

    assert client.get("/j").data == b'{"a":1}\n'


def test_redirect_defaults_to_302(app, client):
    @app.route("/r")
    async def r():
        return redirect("/dest")

    @app.get("/rf")
    async def rf():
        return redirect("/dest")

    assert client.get("/r").status_code == 302
    assert client.get("/rf").status_code == 302


def test_unmatched_404_is_json_but_flask_abort_is_html(app, client):
    @app.route("/abort")
    async def do_abort():
        abort(404, "gone")

    missing = client.get("/no-such-path")
    assert missing.status_code == 404
    assert missing.json() == {"detail": "Not Found"}

    aborted = client.get("/abort")
    assert aborted.status_code == 404
    assert aborted.headers["content-type"].startswith("text/html")


def test_auto_static_wins_over_mount_at_same_prefix(tmp_path):
    static_dir = tmp_path / "static"
    static_dir.mkdir()
    (static_dir / "a.css").write_text("body{}")
    custom = tmp_path / "custom"
    custom.mkdir()
    (custom / "x.txt").write_text("custom")

    app = Pboot(__name__, static_folder=str(static_dir), flask_context=True)
    app.mount("/static", StaticFiles(directory=str(custom)), name="custom")

    client = app.test_client()
    assert client.get("/static/a.css").data == b"body{}"  # 自动挂载赢
    assert client.get("/static/x.txt").status_code == 404

    # 关掉自动挂载，自定义 mount 才生效
    other = Pboot(
        __name__, static_folder=None, static_url_path="/static", flask_context=True
    )
    other.mount("/static", StaticFiles(directory=str(custom)), name="custom")
    assert other.test_client().get("/static/x.txt").data == b"custom"


def test_sync_generator_response_is_chunked(app, client):
    @app.route("/gen")
    async def gen():
        def rows():
            yield b"a"
            yield b"b"

        return rows()

    rv = client.get("/gen")
    assert rv.data == b"ab"
