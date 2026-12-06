import os
import pathlib
import shutil
import tempfile

import pytest

from pboot import Pboot
from pboot.web.globals import app_ctx as _app_ctx


@pytest.fixture(autouse=True)
def _standard_os_environ(monkeypatch):
    """Set up ``os.environ`` at the start of every test."""
    for key in (
        "PBOOT_ENV_FILE",
        "PBOOT_APP",
        "PBOOT_DEBUG",
        "PBOOT_RUN_FROM_CLI",
        "PBOOT_SKIP_DOTENV",
    ):
        monkeypatch.delenv(key, False)

    yield


@pytest.fixture
def app():
    # 这个 fixture 给 Flask 风格测试用，显式打开请求上下文。
    app = Pboot("pboot_test", flask_context=True)
    app.config.update(TESTING=True, SECRET_KEY="test key")
    return app


@pytest.fixture
def app_ctx(app):
    with app.app_context() as ctx:
        yield ctx


@pytest.fixture
def req_ctx(app):
    with app.test_request_context() as ctx:
        yield ctx


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def tmp_dir():
    """A temporary directory.

    pytest's ``tmp_path`` fixture is not used, because the sandbox this
    runs in does not allow creating the numbered temporary directories.
    The directory is created inside the project, so that modules can be
    imported from it.
    """
    base = pathlib.Path(__file__).parent.parent / ".tmp-tests"
    if not base.exists():
        base.mkdir()
    path = pathlib.Path(tempfile.mkdtemp(dir=base))
    try:
        yield path
    finally:
        shutil.rmtree(path, ignore_errors=True)


@pytest.fixture
def templates_dir():
    return os.path.join(os.path.dirname(__file__), "templates")


@pytest.fixture
def templated_app(app, templates_dir):
    """An app with the test templates folder configured."""
    app.template_folder = os.path.relpath(templates_dir, app.app_root_path)
    app._jinja_env = None
    return app


@pytest.fixture
def leak_detector():
    """Fail if any app contexts are still pushed when a test ends."""
    yield
    leaks = []

    while _app_ctx:
        leaks.append(_app_ctx._get_current_object())
        app_ctx.pop()

    assert not leaks
