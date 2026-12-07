"""从 Jinja2 迁移文档里写下的行为，钉成用例。

迁移动机是「模板不用改、只换 import」，所以断言集中在三处容易说错的地方：
模板引擎的入口名字、流式模板必须包响应对象、``Jinja2Templates`` 的参数顺序。
"""

from __future__ import annotations

import tempfile
from pathlib import Path

import pboot.view as view
import pytest

from pboot import Jinja2Templates, Pboot, Request


def test_view_engine_exports_expected_names():
    names = [
        "Environment",
        "Template",
        "FileSystemLoader",
        "PackageLoader",
        "DictLoader",
        "ChoiceLoader",
        "PrefixLoader",
        "FunctionLoader",
        "BaseLoader",
        "BytecodeCache",
        "FileSystemBytecodeCache",
        "MemcachedBytecodeCache",
        "select_autoescape",
        "pass_context",
        "pass_environment",
        "pass_eval_context",
        "clear_caches",
        "is_undefined",
        "Undefined",
        "StrictUndefined",
        "ChainableUndefined",
        "DebugUndefined",
        "make_logging_undefined",
        "TemplateNotFound",
        "TemplateSyntaxError",
        "UndefinedError",
    ]
    for name in names:
        assert hasattr(view, name), name


def test_markup_lives_in_view_not_markupsafe():
    from pboot.view.markup import Markup, escape

    assert Markup("<b>") == "<b>"
    assert escape("<b>") == "&lt;b&gt;"
    # 格式化时参数照样转义
    assert Markup("<b>%s</b>") % "<i>" == "<b>&lt;i&gt;</b>"


def test_bytecode_cache_uses_view_prefix(tmp_path):
    (tmp_path / "t.html").write_text("hi {{ x }}", encoding="utf-8")
    cache_dir = tmp_path / "cache"
    cache_dir.mkdir()

    env = view.Environment(
        loader=view.FileSystemLoader(str(tmp_path)),
        bytecode_cache=view.FileSystemBytecodeCache(str(cache_dir)),
    )
    env.get_template("t.html").render(x=1)

    files = [p.name for p in cache_dir.iterdir()]
    assert len(files) == 1
    assert files[0].startswith("__view_")
    assert files[0].endswith(".cache")


def test_render_template_needs_app_context():
    """没有应用上下文时先报上下文，其次才是模板找不到。"""
    from pboot import render_template

    with pytest.raises(RuntimeError, match="application context"):
        render_template("nope.html")

    app = Pboot("tpl-ctx", flask_context=True)
    with app.app_context():
        with pytest.raises(view.TemplateNotFound):
            render_template("nope.html")


def test_stream_template_style_depends_on_route_kind(app, client):
    """Flask 风格可裸返回；FastAPI 风格必须包 StreamingResponse。"""
    from pboot import stream_template
    from pboot.web.responses import StreamingResponse

    folder = Path(tempfile.mkdtemp())
    (folder / "rows.html").write_text(
        "{% for r in rows %}<li>{{ r }}</li>{% endfor %}", encoding="utf-8"
    )
    app.template_folder = str(folder)

    @app.route("/wrapped")
    async def wrapped():
        return StreamingResponse(
            stream_template("rows.html", rows=[1, 2]), media_type="text/html"
        )

    @app.route("/flask-raw")
    async def flask_raw():
        return stream_template("rows.html", rows=[1, 2])  # type: ignore[return-value]

    @app.get("/fast-gen")
    async def fast_gen():
        return app.jinja_env.get_template("rows.html").generate(rows=[3])

    assert client.get("/wrapped").data == b"<li>1</li><li>2</li>"
    assert client.get("/wrapped").headers["content-type"].startswith("text/html")

    # Flask 风格：裸返回也能正常出去，但没有 content-type
    rv = client.get("/flask-raw")
    assert rv.data == b"<li>1</li><li>2</li>"
    assert rv.headers.get("content-type") is None

    # FastAPI 风格：同步生成器被编码成 JSON 数组
    rv = client.get("/fast-gen")
    assert rv.headers["content-type"].startswith("application/json")
    assert rv.data == b'["<li>","3","</li>"]'


def test_jinja2_templates_requires_request_first(tmp_path):
    (tmp_path / "i.html").write_text("{{ items }}", encoding="utf-8")
    templates = Jinja2Templates(directory=str(tmp_path))

    app = Pboot("tpl", flask_context=True)

    @app.get("/ok")
    async def ok(request: Request):
        return templates.TemplateResponse(request, "i.html", {"items": [1]})

    @app.get("/old")
    async def old(request: Request):
        return templates.TemplateResponse("i.html", {"request": request})  # type: ignore[arg-type]

    client = app.test_client()
    assert client.get("/ok").data == b"[1]"
    try:
        client.get("/old")
    except TypeError as exc:
        assert "unhashable" in str(exc)
    else:  # pragma: no cover - 老签名理应报错
        raise AssertionError("旧的 TemplateResponse 签名不应通过")
