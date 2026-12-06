import sys

import pytest
from pboot.cli.testing import CliRunner

from pboot.web.cli import NoAppException, cli, find_best_app, load_app, prepare_import


@pytest.fixture
def cli_runner():
    return CliRunner()


@pytest.fixture
def app_module(tmp_dir, monkeypatch):
    """A module with an application, importable by name."""
    module_dir = tmp_dir / "apppkg"
    if not module_dir.exists():
        module_dir.mkdir()
    (module_dir / "__init__.py").write_text("", encoding="utf-8")
    (module_dir / "main.py").write_text(
        "from pboot import Pboot\n\n"
        "app = Pboot(__name__, flask_context=True)\n\n"
        "@app.route('/')\n"
        "async def index():\n"
        "    return 'index'\n",
        encoding="utf-8",
    )
    monkeypatch.syspath_prepend(str(tmp_dir))
    return "apppkg.main"


def test_help(cli_runner):
    result = cli_runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "run" in result.output
    assert "routes" in result.output
    assert "shell" in result.output


def test_version_option(cli_runner):
    from pboot.web.cli import get_version

    result = cli_runner.invoke(cli, ["--version"])
    assert result.exit_code == 0
    assert get_version() in result.output


def test_prepare_import():
    assert prepare_import("apppkg.main") == "apppkg.main"
    assert prepare_import("apppkg.main:app") == "apppkg.main:app"

    with pytest.raises(NoAppException):
        prepare_import(".relative")


def test_load_app(app_module):
    app = load_app(f"{app_module}:app")
    assert app.name == app_module


def test_load_app_without_attribute(app_module):
    app = load_app(app_module)
    assert app.name == app_module


def test_load_app_unknown_module():
    with pytest.raises(NoAppException):
        load_app("does.not.exist:app")


def test_find_best_app(app_module):
    import importlib

    module = importlib.import_module(app_module)
    app = find_best_app(module)
    assert app.name == app_module


def test_routes_command(cli_runner, app_module):
    result = cli_runner.invoke(cli, ["--app", app_module, "routes"])
    assert result.exit_code == 0
    assert "/" in result.output
    assert "index" in result.output


def test_routes_command_without_app(cli_runner):
    result = cli_runner.invoke(cli, ["routes"])
    assert result.exit_code != 0
    assert "PBOOT_APP" in result.output or "app" in result.output.lower()


def test_app_env_var(cli_runner, app_module, monkeypatch):
    monkeypatch.setenv("PBOOT_APP", app_module)
    result = cli_runner.invoke(cli, ["routes"])
    assert result.exit_code == 0
    assert "index" in result.output


def test_test_cli_runner(app):
    runner = app.test_cli_runner()
    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0


def test_routes_command_lists_included_router(app_module, cli_runner):
    result = cli_runner.invoke(cli, ["--app", app_module, "routes"])
    assert result.exit_code == 0
    assert "index" in result.output


def test_resolve_import_string(app_module):
    from pboot.web.cli import resolve_import_string

    import_string, is_factory = resolve_import_string(app_module)
    assert import_string == f"{app_module}:app"
    assert is_factory is False

    import_string, is_factory = resolve_import_string(f"{app_module}:app")
    assert import_string == f"{app_module}:app"
    assert is_factory is False


def test_resolve_import_string_with_factory(app_module):
    import importlib

    from pboot.web.cli import resolve_import_string

    module = importlib.import_module(app_module)
    module.create_app = lambda: module.app

    import_string, is_factory = resolve_import_string(f"{app_module}:create_app")
    assert import_string == f"{app_module}:create_app"
    assert is_factory is True


def test_find_app_attribute(app_module):
    import importlib

    from pboot.web.cli import find_app_attribute

    module = importlib.import_module(app_module)
    assert find_app_attribute(module) == "app"


def test_cli_loads_app_from_current_directory(tmp_dir, monkeypatch):
    """``pboot --app app run`` 要能加载当前目录下的 app.py。"""
    (tmp_dir / "app.py").write_text(
        "from pboot import Pboot\n\n"
        "app = Pboot(__name__, flask_context=True)\n\n"
        "@app.route('/')\n"
        "async def index():\n"
        "    return 'index'\n",
        encoding="utf-8",
    )

    monkeypatch.chdir(tmp_dir)
    monkeypatch.delitem(sys.modules, "app", raising=False)

    runner = CliRunner()
    result = runner.invoke(cli, ["--app", "app:app", "routes"])

    assert result.exit_code == 0, result.output
    assert "/ " in result.output or "index" in result.output
