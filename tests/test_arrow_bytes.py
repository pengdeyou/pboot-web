"""``arrow_bytes_response``：Arrow IPC bytes 直出。

* body 逐字节原样发出，不解析、不重编码；
* content-type 是 Arrow stream 的媒体类型；
* 走应用时长度与类型都对，前端能直接 ``tableFromIPC``。
"""

from __future__ import annotations

import pytest

from pboot import Pboot, arrow_bytes_response
from pboot.web._internal.arrow_fast import (
    ARROW_STREAM_MEDIA_TYPE,
    _FastArrowResponse,
)


def test_returns_fast_response_without_copy() -> None:
    body = b"\xff\xff\xff\xff\x10\x00\x00\x00ARROW1"
    response = arrow_bytes_response(body)

    assert type(response) is _FastArrowResponse
    assert response.status_code == 200
    assert response.body is body
    assert response.raw_headers == [
        (b"content-length", b"%d" % len(body)),
        (b"content-type", ARROW_STREAM_MEDIA_TYPE.encode()),
    ]


def test_bytearray_and_memoryview_accepted() -> None:
    assert arrow_bytes_response(bytearray(b"\x00\x01")).body == b"\x00\x01"
    assert arrow_bytes_response(memoryview(b"\x00\x02")).body == b"\x00\x02"


@pytest.mark.parametrize("bad", [{"a": 1}, "x", 3])
def test_rejects_non_bytes(bad) -> None:
    with pytest.raises(TypeError, match="bytes"):
        arrow_bytes_response(bad)


def test_response_goes_through_the_app(app: Pboot, client) -> None:
    body = b"\xff\xff\xff\xff" + b"ARROW1PAYLOAD"

    @app.get("/arrow")
    async def arrow():
        return arrow_bytes_response(body)

    res = client.get("/arrow")
    assert res.status_code == 200
    assert res.content == body
    assert res.headers["content-type"] == ARROW_STREAM_MEDIA_TYPE
