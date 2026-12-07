"""The compatibility surface that Pboot 3.x exposed."""


def test_typing_module():
    from pboot.web import typing as ft

    for name in (
        "ResponseValue",
        "HeaderValue",
        "HeadersValue",
        "ResponseReturnValue",
        "ResponseClass",
        "AppOrBlueprintKey",
        "AfterRequestCallable",
        "BeforeRequestCallable",
        "ShellContextProcessorCallable",
        "TeardownCallable",
        "TemplateContextProcessorCallable",
        "TemplateFilterCallable",
        "TemplateGlobalCallable",
        "TemplateTestCallable",
        "URLDefaultCallable",
        "URLValuePreprocessorCallable",
        "ErrorHandlerCallable",
        "RouteCallable",
    ):
        assert hasattr(ft, name), name


def test_debughelpers_module():
    from pboot.web import debughelpers as dh

    assert issubclass(dh.UnexpectedUnicodeError, AssertionError)
    assert issubclass(dh.DebugFilesKeyError, KeyError)
    assert issubclass(dh.FormDataRoutingRedirect, AssertionError)
    assert callable(dh.explain_template_loading_attempts)


def test_sansio_aliases():
    from pboot.web._internal.applications import Pboot
    from pboot.web._internal.sansio.app import App
    from pboot.web._internal.sansio.blueprints import SansioBlueprint
    from pboot.web._internal.sansio.scaffold import Scaffold
    from pboot.web.blueprints import Blueprint

    assert App is Pboot
    assert SansioBlueprint is Blueprint
    assert Scaffold is Blueprint


def test_logging_alias():
    from pboot.web.logging import errors_stream, wsgi_errors_stream

    assert wsgi_errors_stream() is not None
    assert errors_stream() is not None


def test_wrappers_base_aliases():
    from pboot.web.wrappers import Request, RequestBase, Response, ResponseBase

    assert issubclass(Request, RequestBase)
    assert issubclass(Response, ResponseBase)


def test_cli_compat_names():
    from pboot import cli

    for name in (
        "AppGroup",
        "ScriptInfo",
        "with_appcontext",
        "locate_app",
        "find_app_by_string",
        "load_dotenv",
        "show_server_banner",
        "prepare_import",
        "load_app",
        "find_best_app",
    ):
        assert hasattr(cli, name), name


def test_app_has_cli_group(app):
    from pboot.web.cli import AppGroup

    assert isinstance(app.cli, AppGroup)
    assert app.cli.name == app.name


def test_app_cli_command_is_registered(app):
    @app.cli.command()
    def ping():
        """A custom command."""
        from pboot import current_app

        print(current_app.name)

    assert "ping" in app.cli.commands
    assert app.cli.commands["ping"].help == "A custom command."


def test_app_cli_command_runs_from_the_cli(tmp_dir, monkeypatch):
    from pboot.cli.testing import CliRunner

    from pboot.web.cli import cli

    module_dir = tmp_dir / "clicmd"
    if not module_dir.exists():
        module_dir.mkdir()
    (module_dir / "__init__.py").write_text("", encoding="utf-8")
    (module_dir / "main.py").write_text(
        "from pboot import Pboot\n\n"
        "app = Pboot(__name__, flask_context=True)\n\n"
        "@app.cli.command()\n"
        "def ping():\n"
        '    """A custom command."""\n'
        "    from pboot import current_app\n"
        "    print('pong', current_app.name)\n",
        encoding="utf-8",
    )
    monkeypatch.syspath_prepend(str(tmp_dir))

    runner = CliRunner()
    result = runner.invoke(cli, ["--app", "clicmd.main:app", "ping"])

    assert result.exit_code == 0, result.output
    assert "pong" in result.output

    help_result = runner.invoke(cli, ["--app", "clicmd.main:app", "--help"])
    assert "ping" in help_result.output


def test_script_info_loads_app(app):
    from pboot.web.cli import ScriptInfo

    info = ScriptInfo(app=app)
    assert info.load_app() is app


def test_locate_app(app):
    import types

    from pboot.web.cli import locate_app

    module = types.ModuleType("fake")
    module.app = app

    assert locate_app(module) is app
    assert locate_app(types.ModuleType("empty")) is None


def test_find_app_by_string(app):
    import types

    from pboot.web.cli import find_app_by_string

    module = types.ModuleType("fake")
    module.myapp = app

    assert find_app_by_string(module, "myapp") is app
    assert find_app_by_string(module, "other") is None


def test_with_appcontext_marks_the_command(app):
    from pboot.web.cli import with_appcontext

    @with_appcontext
    def command():
        pass

    assert command.with_appcontext is True

    # The flag is what makes the CLI push the application context before
    # calling the command.
    assert app.cli.commands == {} or all(
        cmd.with_appcontext for cmd in app.cli.commands.values()
    )
