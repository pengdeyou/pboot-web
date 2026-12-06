"""把一个真实的 Flask 项目迁移到 Pboot，并逐项比对两边的行为。

样本项目在 ``tests/fixtures/flaskapp/``，包含应用工厂、蓝图、模板、
会话、闪存、错误处理、CLI 命令、表单与 JSON 接口。

这个测试同时验证三件事：

1. ``tools/flask2pboot.py`` 能正确改写真实的 Flask 代码
2. 改写后的代码能在 Pboot 上跑起来
3. 迁移前后的响应**逐字节一致**

没有安装 Flask 时自动跳过。
"""

from __future__ import annotations

import importlib.util
import re
import shutil
import sys
from pathlib import Path

import pytest

pytest.importorskip("flask")

TOOL = Path(__file__).resolve().parent.parent / "tools" / "flask2pboot.py"
FIXTURE = Path(__file__).resolve().parent / "fixtures" / "flaskapp"

PATHS = (
    "/",
    "/items/7",
    "/api/items",
    "/login",
    "/admin/stats",
    "/admin/reset",
    "/missing",
    "/static/app.css",
)


def _normalize(path: str) -> str:
    """把两种路径写法统一成 ``<param>``。"""
    path = re.sub(r"<[^>]+>", "<param>", path)
    path = re.sub(r"\{[^}]+\}", "<param>", path)
    return path


def _normalize(path: str) -> str:
    """把两种路径写法统一成 ``<param>``。"""
    path = re.sub(r"<[^>]+>", "<param>", path)
    path = re.sub(r"\{[^}]+\}", "<param>", path)
    return path


@pytest.fixture(scope="module")
def f2p():
    spec = importlib.util.spec_from_file_location("flask2pboot", TOOL)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def _load_package(directory: Path, name: str):
    """把一个包从磁盘上加载进来。"""
    init = directory / "__init__.py"
    spec = importlib.util.spec_from_file_location(
        name, init, submodule_search_locations=[str(directory)]
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _collect(app) -> list[tuple[str, int, str, str]]:
    """跑一遍关键路径，返回 (路径, 状态码, 正文, 内容类型)。"""
    results = []

    with app.test_client() as client:
        for path in PATHS:
            method = client.post if path in {"/api/items", "/login"} else client.get

            kwargs: dict[str, object] = {}
            if path == "/api/items":
                kwargs["json"] = {"name": "杯子"}
            elif path == "/login":
                kwargs["data"] = {"name": "alice"}
                kwargs["follow_redirects"] = True
            elif path == "/admin/reset":
                kwargs["headers"] = {"X-Token": "secret"}

            resp = method(path, **kwargs)
            results.append(
                (
                    path,
                    resp.status_code,
                    resp.text,
                    resp.headers.get("content-type", ""),
                )
            )

    return results


@pytest.fixture()
def apps(tmp_dir, f2p):
    """一份原样的 Flask 应用，一份迁移后的 Pboot 应用。"""
    flask_dir = tmp_dir / "flask_version"
    pboot_dir = tmp_dir / "pboot_version"

    shutil.copytree(FIXTURE, flask_dir)
    shutil.copytree(FIXTURE, pboot_dir)

    for path in pboot_dir.rglob("*.py"):
        source = path.read_text(encoding="utf-8")
        migrated, _ = f2p.migrate_source(source, path)
        path.write_text(migrated, encoding="utf-8")

    flask_module = _load_package(flask_dir, "flask_version")
    pboot_module = _load_package(pboot_dir, "pboot_version")

    return flask_module.create_app(), pboot_module.create_app()


@pytest.mark.filterwarnings("ignore::ResourceWarning")
@pytest.mark.filterwarnings("ignore::ResourceWarning")
def test_migrated_app_behaves_the_same(apps):
    flask_app, pboot_app = apps

    flask_results = _collect(flask_app)
    pboot_results = _collect(pboot_app)

    assert flask_results == pboot_results


def test_migration_rewrites_the_source(f2p, tmp_dir):
    source = (FIXTURE / "main.py").read_text(encoding="utf-8")
    migrated, report = f2p.migrate_source(source, FIXTURE / "main.py")

    assert "from flask import" not in migrated
    assert "from pboot import" in migrated
    assert "request.get_json()" not in migrated
    assert "await request.json()" in migrated
    assert "request.form[" not in migrated
    assert "await request.form()" in migrated
    assert "\ndef create_item():" not in migrated
    assert "async def create_item():" in migrated
    assert report.changed


@pytest.mark.filterwarnings("ignore::ResourceWarning")
@pytest.mark.filterwarnings("ignore::ResourceWarning")
def test_migrated_app_routes_match(apps):
    flask_app, pboot_app = apps

    framework_routes = {
        "openapi",
        "swagger_ui_html",
        "swagger_ui_redirect",
        "redoc_html",
        "static",
    }

    def flask_paths(app) -> set[str]:
        return {
            _normalize(rule.rule)
            for rule in app.url_map.iter_rules()
            if rule.endpoint not in framework_routes
        }

    def pboot_paths(app) -> set[str]:
        return {
            _normalize(route.path)
            for route in app.routes
            if getattr(route, "path", None)
            and getattr(route, "name", "") not in framework_routes
        }

    assert flask_paths(flask_app) == pboot_paths(pboot_app)


def test_migrated_app_cli_command(apps):
    flask_app, pboot_app = apps

    assert "seed" in flask_app.cli.commands
    assert "seed" in pboot_app.cli.commands


def test_migrated_app_error_handler(apps):
    flask_app, pboot_app = apps

    for app in (flask_app, pboot_app):
        with app.test_client() as client:
            resp = client.get("/missing")
            assert resp.status_code == 404
            assert "404" in resp.text
