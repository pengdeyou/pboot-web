"""精简处理器直接写 ASGI 消息的回归测试。

它会跳过 ``Response.__call__`` 直接发 ``http.response.start`` /
``http.response.body``，所以这里把两条消息与 ``JSONResponse`` 逐字段对比，
并覆盖「响应不允许带 body」的状态码。
"""

import asyncio
import json

from pboot import Pboot
from pboot.kernel.responses import JSONResponse


def make_scope(path: str, method: str = "GET") -> dict:
    return {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": "1.1",
        "method": method,
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "query_string": b"",
        "root_path": "",
        "headers": [(b"host", b"testserver")],
        "client": ("127.0.0.1", 1234),
        "server": ("testserver", 80),
    }


async def call(app, path: str, method: str = "GET"):
    messages = []

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message):
        messages.append(message)

    scope = make_scope(path, method)
    scope["app"] = app
    await app.router(scope, receive, send)
    return messages


def test_inline_send_matches_json_response():
    data = {"message": "ok", "items": [1, 2, 3]}
    app = Pboot(flask_context=False)

    @app.get("/json")
    async def json_route():
        return data

    messages = asyncio.run(call(app, "/json"))
    assert [m["type"] for m in messages] == [
        "http.response.start",
        "http.response.body",
    ]

    expected = []
    expected_body = json.dumps(data, separators=(",", ":")).encode()

    async def send(message):
        expected.append(message)

    asyncio.run(
        JSONResponse(data)(make_scope("/json"), None, send)
    )
    assert messages[0]["status"] == expected[0]["status"] == 200
    assert messages[0]["headers"] == expected[0]["headers"]
    assert messages[1]["body"] == expected[1]["body"] == expected_body


def test_inline_send_respects_status_without_body():
    app = Pboot(flask_context=False)

    @app.delete("/gone", status_code=204)
    async def gone():
        return {"deleted": True}

    messages = asyncio.run(call(app, "/gone", "DELETE"))
    assert messages[0]["status"] == 204
    # 与 FastAPI 一致：body 被清空，content-length 仍按序列化后的长度写入。
    assert messages[1]["body"] == b""
    headers = dict(messages[0]["headers"])
    assert headers[b"content-length"] == b"16"
    assert headers[b"content-type"] == b"application/json"


def test_typed_route_body_matches_response():
    app = Pboot(flask_context=False)

    @app.get("/typed")
    async def typed() -> dict:
        return {"a": 1}

    messages = asyncio.run(call(app, "/typed"))
    assert messages[0]["status"] == 200
    assert messages[1]["body"] == b'{"a":1}'