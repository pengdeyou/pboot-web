import datetime
import uuid

import pytest

from pboot import jsonify
from pboot.web.json import dumps, loads


def test_dumps_without_context():
    assert dumps({"a": 1}) == '{"a": 1}'


def test_loads_without_context():
    assert loads('{"a": 1}') == {"a": 1}


def test_dumps_with_context(app):
    with app.app_context():
        # 与 Flask 一致：默认分隔符
        assert dumps({"a": 1}) == '{"a": 1}'


def test_jsonify_requires_context(app):
    with pytest.raises(RuntimeError):
        jsonify({"a": 1})


def test_jsonify(app, client):
    @app.route("/")
    async def index():
        return jsonify({"a": 1})

    rv = client.get("/")
    assert rv.json() == {"a": 1}
    assert rv.headers["Content-Type"].startswith("application/json")


def test_jsonify_with_list(app, client):
    @app.route("/")
    async def index():
        return jsonify([1, 2, 3])

    assert client.get("/").json() == [1, 2, 3]


def test_json_provider_default(app):
    with app.app_context():
        assert app.json.loads('{"a": 1}') == {"a": 1}


def test_json_provider_serializes_uuid(app):
    value = uuid.uuid4()
    with app.app_context():
        assert app.json.dumps(value) == f'"{value}"'


def test_json_provider_serializes_datetime(app):
    value = datetime.datetime(2024, 1, 1, tzinfo=datetime.UTC)
    with app.app_context():
        assert "2024" in app.json.dumps(value)


def test_json_provider_unserializable(app):
    with app.app_context():
        with pytest.raises(TypeError):
            app.json.dumps(object())


def test_json_response_directive(app, client):
    @app.route("/")
    async def index():
        return jsonify({"a": 1}, status_code=201)

    rv = client.get("/")
    assert rv.status_code == 201


def test_tagged_json_serializer_roundtrip():
    from pboot.web.json.tag import TaggedJSONSerializer

    serializer = TaggedJSONSerializer()
    value = {
        "uuid": uuid.uuid4(),
        "date": datetime.datetime(2024, 1, 1, tzinfo=datetime.UTC),
        "bytes": b"data",
        "tuple": (1, 2),
    }

    restored = serializer.loads(serializer.dumps(value))
    assert restored["uuid"] == value["uuid"]
    assert restored["bytes"] == b"data"
    assert restored["tuple"] == (1, 2)
