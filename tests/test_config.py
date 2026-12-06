import json

import pytest

from pboot import Config


def test_config_is_dict(app):
    assert isinstance(app.config, dict)
    assert app.config["TESTING"] is True


def test_config_defaults(app):
    assert app.config["SESSION_COOKIE_NAME"] == "session"
    assert app.config["SESSION_COOKIE_HTTPONLY"] is True
    assert app.config["SESSION_COOKIE_SECURE"] is False
    assert app.config["SESSION_COOKIE_SAMESITE"] is None


def test_config_update(app):
    app.config.update({"A": 1, "b": 2})
    assert app.config["A"] == 1
    assert "b" not in app.config or app.config["b"] == 2


def test_from_object(app):
    class ConfigObject:
        DEBUG = True
        TESTING = False
        lower_case = "ignored"

    app.config.from_object(ConfigObject)
    assert app.config["DEBUG"] is True
    assert app.config["TESTING"] is False
    assert "lower_case" not in app.config


def test_from_object_with_import_string(app):
    app.config.from_object("pboot.web.config.Config")
    assert "Config" not in app.config


def test_from_mapping(app):
    app.config.from_mapping({"UPPER": 1, "lower": 2})
    assert app.config["UPPER"] == 1
    assert "lower" not in app.config


def test_from_prefixed_env(app, monkeypatch):
    monkeypatch.setenv("PBOOT_STRING", "value")
    monkeypatch.setenv("PBOOT_INT", "42")
    monkeypatch.setenv("PBOOT_BOOL", "true")
    monkeypatch.setenv("PBOOT_NESTED__KEY", "nested")

    app.config.from_prefixed_env()

    assert app.config["STRING"] == "value"
    assert app.config["INT"] == 42
    assert app.config["BOOL"] is True
    assert app.config["NESTED"] == {"KEY": "nested"}


def test_from_prefixed_env_custom_prefix(app, monkeypatch):
    monkeypatch.setenv("MYAPP_KEY", "v")
    app.config.from_prefixed_env("MYAPP")
    assert app.config["KEY"] == "v"


def test_from_pyfile(app, tmp_dir):
    path = tmp_dir / "config.py"
    path.write_text("VALUE = 42\n", encoding="utf-8")

    app.config.from_pyfile(str(path))
    assert app.config["VALUE"] == 42


def test_from_pyfile_missing(app, tmp_dir):
    assert app.config.from_pyfile(str(tmp_dir / "missing.py"), silent=True) is False


def test_from_file_json(app, tmp_dir):
    path = tmp_dir / "config.json"
    path.write_text(json.dumps({"VALUE": "json"}), encoding="utf-8")

    app.config.from_file(str(path), load=json.load)
    assert app.config["VALUE"] == "json"


def test_from_envvar(app, tmp_dir, monkeypatch):
    path = tmp_dir / "config.py"
    path.write_text("VALUE = 'env'\n", encoding="utf-8")

    monkeypatch.setenv("PBOOT_TEST_CONFIG", str(path))
    app.config.from_envvar("PBOOT_TEST_CONFIG")
    assert app.config["VALUE"] == "env"


def test_from_envvar_missing(app, monkeypatch):
    monkeypatch.delenv("PBOOT_TEST_CONFIG", raising=False)
    with pytest.raises(RuntimeError):
        app.config.from_envvar("PBOOT_TEST_CONFIG")


def test_get_namespace(app):
    app.config["IMAGE_STORE_TYPE"] = "fs"
    app.config["IMAGE_STORE_PATH"] = "/var/images"

    namespace = app.config.get_namespace("IMAGE_STORE_")
    assert namespace == {"type": "fs", "path": "/var/images"}


def test_get_namespace_keep_case(app):
    app.config["IMAGE_STORE_TYPE"] = "fs"
    namespace = app.config.get_namespace("IMAGE_STORE_", lowercase=False)
    assert namespace == {"TYPE": "fs"}


def test_config_repr(app):
    assert "Config" in repr(app.config)


def test_secret_key_property(app):
    app.secret_key = "abc"
    assert app.config["SECRET_KEY"] == "abc"
    assert app.secret_key == "abc"


def test_config_class_is_customizable(app):
    class MyConfig(Config):
        pass

    app.config_class = MyConfig
    app._init_compat()
    assert isinstance(app.config, MyConfig)
