"""flask2pboot 迁移工具的测试。

除了检查改写结果，还会把改写后的模块真正跑起来，
确认迁移后的代码在 Pboot 上行为正确。
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

TOOL = Path(__file__).resolve().parent.parent / "tools" / "flask2pboot.py"


@pytest.fixture(scope="module")
def f2p():
    spec = importlib.util.spec_from_file_location("flask2pboot", TOOL)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


FLASK_SAMPLE = '''"""一个典型的 Flask 应用。"""
import os

import flask
from flask import Flask, Blueprint, render_template, request, jsonify, session, redirect, url_for

app = Flask(__name__, template_folder="templates", static_folder="static")
app.secret_key = os.environ.get("SECRET_KEY", "dev")

bp = Blueprint("shop", __name__, url_prefix="/shop")


@app.route("/")
def index():
    return render_template("index.html", name="world")


@app.route("/items/<int:item_id>")
def item(item_id):
    return jsonify(id=item_id)


@app.route("/search")
def search():
    return {"q": request.args.get("q", "")}


@app.route("/login", methods=["POST"])
def login():
    data = request.get_json()
    session["user"] = data["name"]
    return redirect(url_for("index"))


@app.route("/upload", methods=["POST"])
def upload():
    f = request.files["file"]
    form = request.form
    return {"name": f.filename, "title": form["title"]}


@bp.route("/list")
def listing():
    return flask.jsonify(items=[])


if __name__ == "__main__":
    app.run(debug=True)
'''


def migrate(f2p, source: str):
    return f2p.migrate_source(source, Path("sample.py"))


def test_imports_are_rewritten(f2p):
    new_source, report = migrate(f2p, FLASK_SAMPLE)

    assert "import pboot" in new_source
    assert "from pboot import Pboot, Blueprint" in new_source
    # 允许出现迁移工具补上的 flask_context=True，其余 flask 字样都不该留下。
    assert "flask" not in new_source.replace("Pboot", "").replace("flask_context", "")
    assert report.changed


def test_app_class_is_renamed(f2p):
    new_source, _ = migrate(f2p, FLASK_SAMPLE)

    assert "app = Pboot(__name__" in new_source
    # 迁移后的应用依赖 Flask 请求上下文，工具必须显式打开它。
    pboot_call = new_source.split("app = Pboot(", 1)[1].split("\n", 1)[0]
    assert "flask_context=True" in pboot_call
    assert "Flask(" not in new_source


def test_request_body_access_becomes_async(f2p):
    new_source, _ = migrate(f2p, FLASK_SAMPLE)

    assert "data = await request.json()" in new_source
    assert 'f = (await request.files())["file"]' in new_source
    assert "form = (await request.form())" in new_source
    assert "async def login():" in new_source
    assert "async def upload():" in new_source


def test_comments_and_layout_are_preserved(f2p):
    new_source, _ = migrate(f2p, FLASK_SAMPLE)

    assert '"""一个典型的 Flask 应用。"""' in new_source
    assert new_source.count("\n") == FLASK_SAMPLE.count("\n")


def test_module_alias_is_rewritten(f2p):
    new_source, _ = migrate(f2p, FLASK_SAMPLE)

    assert "return pboot.jsonify(items=[])" in new_source


def test_unsupported_api_is_reported(f2p):
    source = (
        "from flask import Flask, escape\n"
        "app = Flask(__name__)\n"
        "@app.route('/')\n"
        "def index():\n"
        "    return app.url_map\n"
    )
    _, report = migrate(f2p, source)

    joined = " ".join(report.manual)
    assert "escape" in joined
    assert "url_map" in joined


def test_migrated_app_runs_on_pboot(f2p, tmp_dir):
    """改写后的应用要能在 Pboot 上真正跑起来。"""
    module_path = tmp_dir / "migrated_app.py"
    module_path.write_text(FLASK_SAMPLE, encoding="utf-8")

    new_source, _ = f2p.migrate_source(FLASK_SAMPLE, module_path)
    module_path.write_text(new_source, encoding="utf-8")

    (tmp_dir / "templates").mkdir()
    (tmp_dir / "templates" / "index.html").write_text(
        "Hello {{ name }}", encoding="utf-8"
    )

    sys.path.insert(0, str(tmp_dir))
    try:
        spec = importlib.util.spec_from_file_location("migrated_app", module_path)
        module = importlib.util.module_from_spec(spec)
        assert spec.loader is not None
        spec.loader.exec_module(module)
    finally:
        sys.path.remove(str(tmp_dir))

    app = module.app

    with app.test_client() as client:
        resp = client.get("/")
        assert resp.status_code == 200
        assert "Hello world" in resp.text

        resp = client.get("/items/3")
        assert resp.status_code == 200
        assert resp.json() == {"id": 3}

        resp = client.get("/search?q=hi")
        assert resp.json() == {"q": "hi"}

        resp = client.post("/login", json={"name": "bob"})
        # 与 Flask 一致：登录后是 302 重定向，测试客户端不自动跟随
        assert resp.status_code == 302
        assert resp.headers["location"] == "/"

        resp = client.post(
            "/upload",
            data={"title": "t"},
            files={"file": ("a.txt", b"x", "text/plain")},
        )
        assert resp.status_code == 200
        assert resp.json() == {"name": "a.txt", "title": "t"}


def test_cli_reports_without_writing(f2p, tmp_dir, capsys):
    module_path = tmp_dir / "app.py"
    module_path.write_text(FLASK_SAMPLE, encoding="utf-8")

    exit_code = f2p.main([str(tmp_dir)])

    assert exit_code == 0
    out = capsys.readouterr().out
    assert "改写 1 个文件" in out
    assert "--apply" in out
    # 没有 --apply，文件不应该被改动
    assert module_path.read_text(encoding="utf-8") == FLASK_SAMPLE


def test_cli_apply_writes_the_file(f2p, tmp_dir):
    module_path = tmp_dir / "app.py"
    module_path.write_text(FLASK_SAMPLE, encoding="utf-8")

    exit_code = f2p.main(["--apply", str(tmp_dir)])

    assert exit_code == 0
    written = module_path.read_text(encoding="utf-8")
    assert "from pboot import Pboot" in written
    assert "async def login():" in written


def test_get_json_silent_is_reported(f2p, tmp_dir):
    """silent=True 的语义没有对应项，必须出现在手工处理清单里。"""
    source = """from flask import Flask, request

app = Flask(__name__)


@app.post("/x")
def x():
    return request.get_json(silent=True)
"""
    path = tmp_dir / "app.py"
    path.write_text(source, encoding="utf-8")

    new_source, report = f2p.migrate_source(source, path)

    assert "await request.json()" in new_source
    assert any("silent" in note for note in report.manual)
