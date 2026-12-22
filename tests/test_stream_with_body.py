"""带请求体的请求进流式响应时不能把事件循环卡死。

回归的是 ``PbootContextMiddleware`` 的请求体 replay 通道：它必须**只交付一次**，
之后把 ``receive`` 交回真通道。否则 ASGI spec < 2.4（uvicorn 就是）时
``StreamingResponse`` / ``FileResponse`` 起的 ``listen_for_disconnect`` 协程会
一直拿到立刻返回的 ``http.request``——``await`` 一个立即返回的协程不让出事件
循环，于是它在原地空转到 100% CPU，同进程所有请求（包括 ``/docs``）一起超时。
"""

from __future__ import annotations

import threading

from pboot import request
from pboot.web.responses import StreamingResponse
from pboot.web.sse import EventSourceResponse


def call_with_guard(fn, timeout: float = 15.0):
    """在守护线程里跑一次请求，超时就算失败。

    卡死发生在事件循环内部，``asyncio.wait_for`` 连取消的机会都没有（那条
    协程根本不让出），所以只能从线程外面看住它。
    """
    box: dict[str, object] = {}

    def run() -> None:
        try:
            box["value"] = fn()
        except BaseException as exc:  # noqa: BLE001 - 原样抛回调用方
            box["error"] = exc

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    thread.join(timeout)
    assert not thread.is_alive(), f"请求在 {timeout:.0f} 秒内没有返回：事件循环被卡死了"
    if "error" in box:
        raise box["error"]  # type: ignore[misc]
    return box["value"]


def test_streaming_response_with_request_body_completes(app, client):
    @app.route("/stream", methods=["POST"])
    async def stream():
        async def gen():
            for i in range(3):
                yield f"chunk{i},".encode()

        return StreamingResponse(gen(), media_type="text/plain")

    rv = call_with_guard(
        lambda: client.post(
            "/stream",
            content=b'{"a":1}',
            headers={"content-type": "application/json"},
        )
    )
    assert rv.status_code == 200
    assert rv.data == b"chunk0,chunk1,chunk2,"


def test_event_source_response_with_request_body_completes(app, client):
    @app.route("/sse", methods=["POST"])
    async def sse():
        async def gen():
            # ``EventSourceResponse`` 只是标记（media_type），编码在路由层做；
            # 直接构造时自己写线上格式。
            yield b"data: first\n\n"
            yield b"data: second\n\n"

        return EventSourceResponse(gen())

    rv = call_with_guard(
        lambda: client.post(
            "/sse", content=b"payload", headers={"content-type": "text/plain"}
        )
    )
    assert rv.status_code == 200
    assert b"data: first" in rv.data
    assert b"data: second" in rv.data


def test_body_still_readable_inside_streaming_view(app, client):
    @app.route("/echo", methods=["POST"])
    async def echo():
        data = await request.body()

        async def gen():
            yield data

        return StreamingResponse(gen(), media_type="application/octet-stream")

    rv = call_with_guard(
        lambda: client.post(
            "/echo", content=b"body-bytes", headers={"content-type": "text/plain"}
        )
    )
    assert rv.data == b"body-bytes"


def test_streaming_does_not_starve_the_next_request(app, client):
    @app.route("/stream", methods=["POST"])
    async def stream():
        async def gen():
            yield b"x"

        return StreamingResponse(gen(), media_type="text/plain")

    @app.route("/ping")
    async def ping():
        return "pong"

    call_with_guard(
        lambda: client.post(
            "/stream", content=b"{}", headers={"content-type": "application/json"}
        )
    )
    assert client.get("/ping").data == b"pong"
