"""Arrow IPC 响应：body 已经是 Arrow stream，框架只补两个固定头。

和 `json_fast` 一个思路：头是静态的，不必每次 `init_headers` 重建
`MutableHeaders`；区别只是 content-type 换成 Arrow 的媒体类型，所以不走 RSGI
的 ``fast_json`` 终态（那条会把 content-type 写死成 application/json）。
"""

from __future__ import annotations

from pboot.kernel.responses import Response

ARROW_STREAM_MEDIA_TYPE = "application/vnd.apache.arrow.stream"


class _FastArrowResponse(Response):
    media_type = ARROW_STREAM_MEDIA_TYPE

    def __init__(
        self,
        body: bytes,
        status_code: int | None = 200,
        background: object | None = None,
    ) -> None:
        self.status_code = 200 if status_code is None else status_code
        self.background = background
        self.body = body
        self._body_len = len(body)

    @property
    def raw_headers(self) -> list[tuple[bytes, bytes]]:
        headers = self.__dict__.get("_raw_headers")
        if headers is None:
            headers = self.__dict__["_raw_headers"] = [
                (b"content-length", b"%d" % self._body_len),
                (b"content-type", ARROW_STREAM_MEDIA_TYPE.encode()),
            ]
        return headers

    @raw_headers.setter
    def raw_headers(self, value: list[tuple[bytes, bytes]]) -> None:
        self.__dict__["_raw_headers"] = value


def arrow_bytes_response(
    body: bytes, *, status_code: int = 200
) -> Response:
    """Arrow IPC stream bytes 直接做成响应。

    给列式结果用：pbatis 的原生通道能直接吐 Arrow，前端用 Arrow JS 的
    ``tableFromIPC(await res.arrayBuffer())`` 解读，省掉 JSON 那一层的编解码。
    ``body`` 必须是完整的 Arrow IPC stream（含 schema），这里不校验。
    """
    if not isinstance(body, (bytes, bytearray, memoryview)):
        raise TypeError(
            "arrow_bytes_response 需要 Arrow IPC 的 bytes，"
            f"拿到的是 {type(body).__name__}。"
        )
    if not isinstance(body, bytes):
        body = bytes(body)
    return _FastArrowResponse(body, status_code)
