"""Low-level JSON response helpers shared by the router and the error handlers.

The router's hot path and the default error handlers (404/405/422) both need to
turn a Python value into an ``application/json`` response. Both used to pay for
two avoidable things:

* ``json.dumps`` rebuilds its encoder on every call, even on the C path;
* ``Response.__init__`` recomputes content-length/content-type and builds a
  ``MutableHeaders`` for an entirely static header set.

This module builds the C encoder once and ships a ``Response`` subclass that
writes the two fixed headers directly, so callers only pay for the encoding
itself. Everything here is byte-for-byte identical to ``JSONResponse`` with
``ensure_ascii=False, allow_nan=False, separators=(",", ":")``.
"""

from __future__ import annotations

import json
from typing import Any

from pboot.kernel.responses import JSONResponse, Response

try:  # pragma: no branch - CPython 的 C 加速模块，纯 Python 构建时走回退
    from json.encoder import c_make_encoder, encode_basestring

    # ``json.dumps`` 每次调用都会重建一次编码器（即便走 C 加速也要现建迭代器），
    # 对短小的响应体来说，这部分固定开销比真正编码还大。这里按
    # ``ensure_ascii=False, allow_nan=False, separators=(",", ":")`` 一次性建好
    # C 迭代器复用，输出与 ``JSONResponse`` 逐字节一致。
    _JSON_MARKERS: dict[int, Any] = {}
    _JSON_ITER: Any = c_make_encoder(
        _JSON_MARKERS, None, encode_basestring, None, ":", ",", False, False, False
    )
except (ImportError, AttributeError):  # pragma: no cover - 无 C 加速的构建
    _JSON_MARKERS = {}
    _JSON_ITER = None


def _encode_json_fast(data: Any) -> bytes | None:
    """Serialize with the same arguments JSONResponse uses; ``None`` if it fails."""
    try:
        if _JSON_ITER is not None:
            return "".join(_JSON_ITER(data, 0)).encode("utf-8")
        return json.dumps(
            data,
            ensure_ascii=False,
            allow_nan=False,
            indent=None,
            separators=(",", ":"),
        ).encode("utf-8")
    except (TypeError, ValueError):
        # 共享的循环检测表在异常中途可能残留条目，留着会让后续同 id 的对象
        # 被误判成循环引用；这里清掉，未污染时是空 dict，成本可忽略。
        if _JSON_MARKERS:
            _JSON_MARKERS.clear()
        return None


class _FastJSONResponse(Response):
    """``Response`` that skips ``init_headers`` for the fixed JSON header set.

    ``Response.__init__`` 每次都要重算 content-length/content-type 再建
    ``MutableHeaders``，实测占掉两微秒，而热路径上的头是固定的：直接写死
    ``raw_headers``，语义与 ``JSONResponse`` 完全一致。
    """

    media_type = "application/json"

    def __init__(
        self,
        body: bytes,
        status_code: int | None = 200,
        background: Any | None = None,
    ) -> None:
        self.status_code = 200 if status_code is None else status_code
        self.background = background
        self.body = body
        # content-length 记的是「序列化出来的长度」，不是「最终写出的 body」：
        # 204/304 会把 body 清空，但 content-length 仍按原长度写（与 FastAPI 一致）。
        self._body_len = len(body)

    @property
    def raw_headers(self) -> list[tuple[bytes, bytes]]:
        """按需建两个固定头。

        RSGI 的 ``fast_json`` 终态把 body 直接交给服务端、content-length 由
        Rust 补，这条路上这两个元组一次都不用建；只有走通用 ASGI 路径（或非
        pboot 服务器）时才真的需要它们。
        """
        headers = self.__dict__.get("_raw_headers")
        if headers is None:
            headers = self.__dict__["_raw_headers"] = [
                (b"content-length", b"%d" % self._body_len),
                (b"content-type", b"application/json"),
            ]
        return headers

    @raw_headers.setter
    def raw_headers(self, value: list[tuple[bytes, bytes]]) -> None:
        self.__dict__["_raw_headers"] = value


def fast_json_response(
    content: Any,
    *,
    status_code: int = 200,
    headers: Any | None = None,
) -> Response:
    """``JSONResponse(content, status_code, headers)`` without the fixed overhead.

    Only takes the shortcut when the payload encodes cleanly and there are no
    extra headers; anything else falls back to the stock ``JSONResponse`` so
    behaviour (and bytes) stay identical.
    """
    body = _encode_json_fast(content)
    if body is None or headers:
        return JSONResponse(content, status_code=status_code, headers=headers)
    return _FastJSONResponse(body, status_code)


def json_bytes_response(body: bytes, *, status_code: int = 200) -> Response:
    """已经序列化好的 JSON bytes 直接做成响应，不再走一遍 ``dumps``。

    给原生快通道用：SQL 的结果在 Rust 侧就写成了 JSON bytes，Python 这边再把它
    解析成 dict 再序列化一次纯属白跑。返回的仍是最快的那条路径
    （``_FastJSONResponse`` + RSGI ``fast_json``），所以和普通 JSON 接口一样
    只做一次 FFI 调用。

    要求 ``body`` 已经是完整、合法的 JSON 文档（UTF-8）；这里不做校验，也不改
    一个字节。
    """
    if not isinstance(body, (bytes, bytearray, memoryview)):
        raise TypeError(
            "json_bytes_response 需要已经是 JSON 的 bytes，"
            f"拿到的是 {type(body).__name__}；要传 Python 对象请用 JSONResponse。"
        )
    if not isinstance(body, bytes):
        body = bytes(body)
    return _FastJSONResponse(body, status_code)
