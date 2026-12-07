from __future__ import annotations

import pytest

from pboot import Pboot
from pboot.web.testclient import TestClient


def test_fastapi_style_routes_work_without_flask_context() -> None:
    app = Pboot(flask_context=False)

    @app.get("/plain")
    def plain() -> dict:
        return {"ok": True}

    @app.get("/items/{item_id}")
    def item(item_id: int) -> dict:
        return {"item_id": item_id}

    @app.post("/echo")
    def echo(payload: dict) -> dict:
        return payload

    with TestClient(app) as client:
        assert client.get("/plain").json() == {"ok": True}
        assert client.get("/items/3").json() == {"item_id": 3}
        assert client.post("/echo", json={"a": 1}).json() == {"a": 1}
        # 校验错误仍然是标准的 422
        assert client.get("/items/x").status_code == 422
        assert client.post("/echo", json=[1, 2]).status_code == 422


def test_flask_style_registration_is_rejected() -> None:
    app = Pboot(flask_context=False)

    with pytest.raises(RuntimeError, match="flask_context"):

        @app.route("/legacy")
        def legacy() -> str:  # pragma: no cover - never registered
            return "legacy"


def test_request_hooks_are_rejected() -> None:
    app = Pboot(flask_context=False)

    with pytest.raises(RuntimeError, match="flask_context"):

        @app.before_request
        def before() -> None:  # pragma: no cover - never registered
            return None


def test_default_is_off_and_flask_api_is_unavailable() -> None:
    """默认不再压 Flask 请求上下文：省 11 µs，代价是 Flask 入口要显式开启。"""
    app = Pboot()

    assert app.flask_context is False

    with pytest.raises(RuntimeError, match="flask_context"):

        @app.route("/legacy")
        def legacy() -> str:  # pragma: no cover - never registered
            return "legacy"


def test_opt_in_restores_the_flask_api() -> None:
    app = Pboot(flask_context=True)

    assert app.flask_context is True

    @app.route("/legacy")
    def legacy() -> str:
        return "legacy"

    with TestClient(app) as client:
        assert client.get("/legacy").text == "legacy"
