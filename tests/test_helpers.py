import os
import pathlib
import tempfile

import pytest

from pboot import (
    abort,
    flash,
    get_flashed_messages,
    make_response,
    redirect,
    send_file,
    send_from_directory,
    url_for,
)


def test_abort_raises_http_exception(app):
    from pboot.kernel.exceptions import HTTPException

    with pytest.raises(HTTPException) as info:
        abort(404)

    assert info.value.status_code == 404


def test_abort_with_message(app):
    from pboot.kernel.exceptions import HTTPException

    with pytest.raises(HTTPException) as info:
        abort(400, "bad input")

    assert info.value.status_code == 400
    assert info.value.detail == "bad input"


def test_redirect(app, client):
    rv = redirect("/target")
    assert rv.status_code == 302
    assert rv.headers["Location"] == "/target"


def test_make_response_from_string(app):
    rv = make_response("hello")
    assert rv.body == b"hello"
    assert rv.status_code == 200


def test_make_response_from_dict(app):
    rv = make_response({"a": 1})
    # 与 Flask 的 jsonify 一致：紧凑分隔符，结尾带换行
    assert rv.body == b'{"a":1}\n'


def test_make_response_from_tuple(app):
    rv = make_response("body", 201, {"X-Test": "1"})
    assert rv.status_code == 201
    assert rv.headers["X-Test"] == "1"


def test_make_response_invalid(app):
    with pytest.raises(TypeError):
        make_response(object())


def test_url_for(app):
    @app.route("/target")
    async def target():
        return "target"

    with app.test_request_context():
        assert url_for("target") == "/target"


def test_flash_and_get_flashed_messages(app, client):
    @app.route("/flash")
    async def do_flash():
        flash("hello")
        flash("world", "warning")
        return "ok"

    @app.route("/read")
    async def read():
        messages = get_flashed_messages()
        return {"messages": messages}

    assert client.get("/flash").status_code == 200
    rv = client.get("/read")
    assert rv.json() == {"messages": ["hello", "world"]}

    # Messages are removed after being read.
    assert client.get("/read").json() == {"messages": []}


def test_get_flashed_messages_with_categories(app, client):
    @app.route("/flash")
    async def do_flash():
        flash("hello", "info")
        return "ok"

    @app.route("/read")
    async def read():
        return {"messages": get_flashed_messages(with_categories=True)}

    client.get("/flash")
    assert client.get("/read").json() == {"messages": [["info", "hello"]]}


def test_send_file(app):
    tmp_path = pathlib.Path(tempfile.mkdtemp())
    path = tmp_path / "file.txt"
    path.write_text("content", encoding="utf-8")

    rv = send_file(path)
    assert rv.status_code == 200
    assert rv.headers["content-type"].startswith("text/plain")
    # Flask serves files inline unless "as_attachment" is used.
    assert rv.headers["content-disposition"].startswith("inline")
    assert "file.txt" in rv.headers["content-disposition"]


def test_send_file_as_attachment(app):
    tmp_path = pathlib.Path(tempfile.mkdtemp())
    path = tmp_path / "file.txt"
    path.write_text("content", encoding="utf-8")

    rv = send_file(path, as_attachment=True)
    assert rv.headers["content-disposition"].startswith("attachment")


def test_send_file_with_file_object(app, client):
    import io

    buffer = io.StringIO("a,b\n1,2\n")

    @app.route("/export")
    async def export():
        return send_file(
            buffer,
            mimetype="text/csv",
            as_attachment=True,
            download_name="data.csv",
        )

    resp = client.get("/export")
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/csv")
    assert "attachment" in resp.headers["content-disposition"]
    assert "data.csv" in resp.headers["content-disposition"]
    assert resp.text == "a,b\n1,2\n"


def test_send_from_directory(app):
    tmp_path = pathlib.Path(tempfile.mkdtemp())
    (tmp_path / "file.txt").write_text("content", encoding="utf-8")

    rv = send_from_directory(tmp_path, "file.txt")
    assert rv.status_code == 200


def test_get_root_path(app):
    from pboot import get_root_path

    assert os.path.isdir(get_root_path("pboot"))


def test_stream_with_context(app):
    from pboot import stream_with_context

    def generate():
        yield "a"
        yield "b"

    gen = stream_with_context(generate())
    assert hasattr(gen, "__aiter__")


def test_get_template_attribute(app):
    from pboot.view import TemplateNotFound

    from pboot import get_template_attribute

    with app.app_context():
        with pytest.raises(TemplateNotFound):
            get_template_attribute("missing.html", "render")


def test_debug_flag(monkeypatch):
    from pboot import get_debug_flag

    monkeypatch.delenv("PBOOT_DEBUG", raising=False)
    assert get_debug_flag() is False

    monkeypatch.setenv("PBOOT_DEBUG", "1")
    assert get_debug_flag() is True

    monkeypatch.setenv("PBOOT_DEBUG", "0")
    assert get_debug_flag() is False


def test_load_dotenv_flag(monkeypatch):
    from pboot import get_load_dotenv

    monkeypatch.delenv("PBOOT_SKIP_DOTENV", raising=False)
    assert get_load_dotenv() is True

    monkeypatch.setenv("PBOOT_SKIP_DOTENV", "1")
    assert get_load_dotenv() is False
