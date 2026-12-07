"""``json_bytes_response``：把已经序列化好的 JSON bytes 直接做成响应。

原生快通道（``pbatis.core``）返回的就是 JSON bytes，这条路径要保证：

* 不重新 ``dumps``，body 逐字节等于传进来的 bytes；
* 仍是 ``_FastJSONResponse``，路由能把 RSGI 的 ``fast_json`` 终态用上；
* 错误类型早失败（传 str/dict 直接报错，而不是发出畸形响应）。
"""

from __future__ import annotations

import json

import pytest

from pboot import Pboot, json_bytes_response
from pboot.web._internal.json_fast import _FastJSONResponse


def test_returns_fast_response_without_reencoding() -> None:
    body = b'[{"id":1,"name":"\xe5\xbc\x80\xe5\xbf\x83\xe9\xb8\xad"}]'
    response = json_bytes_response(body)

    assert type(response) is _FastJSONResponse
    assert response.status_code == 200
    assert response.body is body
    assert response.raw_headers == [
        (b"content-length", b"%d" % len(body)),
        (b"content-type", b"application/json"),
    ]


def test_status_code_is_kept() -> None:
    assert json_bytes_response(b"{}", status_code=201).status_code == 201


def test_bytearray_and_memoryview_accepted() -> None:
    assert json_bytes_response(bytearray(b"[1]")).body == b"[1]"
    assert json_bytes_response(memoryview(b"[2]")).body == b"[2]"


@pytest.mark.parametrize("bad", [{"a": 1}, "[1]", 3])
def test_rejects_non_bytes(bad) -> None:
    with pytest.raises(TypeError, match="bytes"):
        json_bytes_response(bad)


def test_response_goes_through_the_app(app: Pboot, client) -> None:
    @app.get("/raw")
    async def raw():
        return json_bytes_response(
            json.dumps([{"n": 1}], separators=(",", ":")).encode()
        )

    res = client.get("/raw")
    assert res.status_code == 200
    assert res.content == b'[{"n":1}]'
    assert res.headers["content-type"] == "application/json"
