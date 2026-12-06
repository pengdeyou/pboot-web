"""Fast-path regressions: segment route index, JSON body shortcut, param cache."""

import json

import pytest

from pboot import APIRouter, Pboot, Response


def _text(value):
    return Response(str(value), media_type="text/plain")


def test_dynamic_route_keeps_registration_order(app, client):
    @app.get("/stats/{day}")
    async def dynamic(day):
        return _text(f"dyn:{day}")

    @app.get("/stats/today")
    async def static():
        return _text("static")

    # 先注册的含参路由优先，索引不能把静态路由提到前面。
    assert client.get("/stats/today").text == "dyn:today"


def test_static_route_wins_when_registered_first(app, client):
    @app.get("/stats/today")
    async def static():
        return _text("static")

    @app.get("/stats/{day}")
    async def dynamic(day):
        return _text(f"dyn:{day}")

    assert client.get("/stats/today").text == "static"
    assert client.get("/stats/2024").text == "dyn:2024"


def test_mount_precedes_same_prefix_route(app, client):
    inner = Pboot("inner", flask_context=True)

    @inner.get("/ping")
    async def ping():
        return _text("inner")

    app.mount("/sub", inner)

    @app.get("/sub/ping")
    async def outer():
        return _text("outer")

    assert client.get("/sub/ping").text == "inner"


def test_leading_parameter_route_matches_any_segment(app, client):
    @app.get("/{lang}/about")
    async def localized(lang):
        return _text(f"lang:{lang}")

    @app.get("/en/about")
    async def english():
        return _text("en-static")

    assert client.get("/en/about").text == "lang:en"
    assert client.get("/fr/about").text == "lang:fr"


def test_method_not_allowed_and_slash_redirect(app, client):
    @app.get("/items/{item_id}")
    async def get_item(item_id):
        return _text(f"g:{item_id}")

    assert client.delete("/items/1").status_code == 405
    rv = client.get("/items/1/", follow_redirects=False)
    assert rv.status_code in (307, 308)


def test_blueprint_prefix_routes(app, client):
    bp = APIRouter(prefix="/api")

    @bp.get("/users/{uid}")
    async def user(uid):
        return _text(f"u:{uid}")

    @bp.get("/users/me")
    async def me():
        return _text("me")

    app.include_router(bp)

    assert client.get("/api/users/me").text == "u:me"
    assert client.get("/api/users/7").text == "u:7"


def test_many_dynamic_routes_still_route(app, client):
    def make(index):
        async def handler(value):
            return _text(f"{index}:{value}")

        return handler

    for index in range(50):
        app.get(f"/r{index}/{{value}}")(make(index))

    @app.get("/target/{item_id}")
    async def target(item_id):
        return _text(f"t:{item_id}")

    assert client.get("/target/9").text == "t:9"
    assert client.get("/r49/x").text == "49:x"
    assert client.get("/missing/9").status_code == 404


def test_dict_return_is_compact_json(app, client):
    @app.get("/data")
    async def data():
        return {"id": 42, "name": "x", "tags": ["a", "b"]}

    rv = client.get("/data")
    assert rv.headers["content-type"] == "application/json"
    assert rv.data == b'{"id":42,"name":"x","tags":["a","b"]}'


def test_non_native_values_fall_back_to_encoder(app, client):
    from datetime import date, datetime

    @app.get("/when")
    async def when():
        return {"day": date(2024, 5, 1), "at": datetime(2024, 5, 1, 12, 30)}

    assert json.loads(client.get("/when").data) == {
        "day": "2024-05-01",
        "at": "2024-05-01T12:30:00",
    }


def test_non_finite_float_still_raises(app, client):
    """allow_nan=False 的既有语义：NaN / Inf 仍然报错，不能被短路成非法 JSON。"""

    @app.get("/nan")
    async def nan():
        return {"v": float("nan")}

    with pytest.raises(ValueError):
        client.get("/nan")


def test_declared_status_code_survives_body_shortcut(app, client):
    @app.post("/created", status_code=201)
    async def created():
        return {"ok": True}

    rv = client.post("/created")
    assert rv.status_code == 201
    assert rv.data == b'{"ok":true}'


def test_typed_path_param_still_validates(app, client):
    @app.get("/things/{thing_id}")
    async def thing(thing_id: int):
        return {"id": thing_id, "type": type(thing_id).__name__}

    assert client.get("/things/7").json() == {"id": 7, "type": "int"}
    bad = client.get("/things/abc")
    assert bad.status_code == 422
    assert bad.json()["detail"][0]["type"] == "int_parsing"


def test_repeated_requests_stay_consistent(app, client):
    """The cached param spec and shared placeholder must not leak state."""

    @app.get("/echo/{name}")
    async def echo(name: str):
        return {"name": name}

    @app.get("/plain")
    async def plain():
        return {"ok": True}

    for word in ("a", "b", "c"):
        assert client.get(f"/echo/{word}").json() == {"name": word}
        assert client.get("/plain").json() == {"ok": True}
