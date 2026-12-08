"""把 pboot（ASGI）应用挂到只认 WSGI 的服务器下。

gunicorn 的 sync worker、waitress、mod_wsgi、uWSGI 这些服务器只会调用
``application(environ, start_response)``，而 pboot 应用是 ``async def __call__(scope,
receive, send)``。本模块做的是反向桥接：把 WSGI 的一次调用翻译成一次 ASGI 请求。

    from pboot.web.wsgi import wsgi_app

    application = wsgi_app(app)  # 交给 gunicorn / waitress / mod_wsgi

线程与事件循环
--------------
每个线程自己在 ``threading.local`` 里持有事件循环，第一次请求时创建，之后一直复用。
没有用 ``asyncio.run()``：它每请求新建再关闭一个循环，除了系统调用开销，还会让循环绑定
的东西（连接池、``asyncio.Lock``、任务的 ``TaskGroup``）在请求之间失效，池子每请求重建
一次就没意义了。WSGI 服务器是「一个进程 N 个线程」，于是 N 个循环、各自只服务自己线程
的请求，不需要跨线程调度。

响应整体缓冲
------------
ASGI 应用可以边算边发（SSE、大文件流），而 WSGI 的 ``start_response`` 必须先给状态行和
头、再返回 body 可迭代对象。这里先收齐 body 再 ``start_response``：多一次内存拷贝，换来
「应用没写 Content-Length 时由适配器补上」，不会出现分块响应被老服务器判错的情况。
真要流式，用 RSGI/ASGI 接口。

lifespan 不跑
-------------
WSGI 没有启动/关闭钩子，``lifespan`` / ``on_event`` 不会触发。依赖启动钩子建连接池的
应用要改成首次使用时就绪，或者直接部署到 RSGI/ASGI。
"""

from __future__ import annotations

import asyncio
import atexit
import http
import threading
import traceback
import typing as t

if t.TYPE_CHECKING:  # pragma: no cover
    from pboot.kernel.types import ASGIApp, Message, Scope

__all__ = ["WSGIAdapter", "wsgi_app"]

_READ_CHUNK = 64 * 1024

# PEP 3333 明确禁止 WSGI 应用产生逐跳头；ASGI 应用可能带上，这里统一丢掉。
_HOP_BY_HOP = frozenset(
    {
        b"connection",
        b"keep-alive",
        b"proxy-authenticate",
        b"transfer-encoding",
        b"upgrade",
    }
)

_local = threading.local()
# 强引用：循环要在进程退出时才关，被 GC 掉反而会报 unclosed event loop。
_created: set[asyncio.AbstractEventLoop] = set()


@atexit.register
def _close_loops() -> None:
    """进程退出时把各线程留下的循环关掉，不然解释器会报 unclosed event loop。"""
    for loop in list(_created):
        if not loop.is_closed():
            loop.close()


def _loop() -> asyncio.AbstractEventLoop:
    """当前线程的事件循环，没有就建一个并留给后面的请求用。"""
    loop = getattr(_local, "loop", None)
    if loop is None or loop.is_closed():
        loop = asyncio.new_event_loop()
        _local.loop = loop
        _created.add(loop)
    return loop


def _drain_ready(loop: asyncio.AbstractEventLoop, task: asyncio.Task[None]) -> None:
    """只把已经就绪的回调跑掉，遇到要等的东西就停下。

    手工跑回调时循环并没有真正 ``run_forever``，``asyncio.get_running_loop()`` 会
    说「没有运行中的事件循环」，所以这里补上 ``_set_running_loop`` / ``_thread_id``，
    跑完再恢复。这些是 asyncio 的私有入口，拿不到就整段跳过。
    """
    ready = getattr(loop, "_ready", None)
    setter = getattr(asyncio.events, "_set_running_loop", None)

    if ready is None or setter is None:  # pragma: no cover - 换实现时保持正确性
        return

    previous_thread = getattr(loop, "_thread_id", None)
    setter(loop)

    try:
        setattr(loop, "_thread_id", threading.get_ident())  # noqa: B010 - 私有字段

        while not task.done():
            if not ready:
                return

            handle = ready.popleft()
            run = getattr(handle, "_run", None)

            if run is None:  # pragma: no cover - 换实现时保持正确性
                ready.appendleft(handle)
                return

            run()
    except BaseException:
        task.cancel()
        raise
    finally:
        setter(None)
        setattr(loop, "_thread_id", previous_thread)  # noqa: B010 - 私有字段


def _drive(
    loop: asyncio.AbstractEventLoop, coro: t.Coroutine[t.Any, t.Any, None]
) -> None:
    """在 ``loop`` 上把 ``coro`` 跑完，尽量不碰选择器。

    ``loop.run_until_complete()`` 每请求都要进出 ``run_forever``：一次 select 系统调用
    加上任务收尾，macOS 上光是空转就要 80~150 µs，比应用本身还贵。绝大多数处理器只做
    「算完直接返回」，压根没有要等的 I/O，于是这里先把已经就绪的回调跑掉；真的撞上
    等待（``asyncio.sleep``、网络、数据库）才退回 ``run_until_complete()`` 正常等。
    """
    task = loop.create_task(coro)
    _drain_ready(loop, task)

    if not task.done():
        loop.run_until_complete(task)

    # 把应用的异常抛回 WSGI 调用方；同时避免「Task exception was never retrieved」。
    task.result()


def _int(value: t.Any, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _iter_body(environ: dict[str, t.Any]) -> t.Iterator[bytes]:
    """按 ``CONTENT_LENGTH`` 从 ``wsgi.input`` 读请求体。

    支持 ``wsgi.input_terminated``（分块传输的服务器会把长度交给应用自己读）。
    """
    stream = environ.get("wsgi.input")
    if stream is None:
        return

    if environ.get("wsgi.input_terminated"):
        remaining = -1
    else:
        remaining = _int(environ.get("CONTENT_LENGTH") or 0, 0)

    if remaining == 0:
        return

    while True:
        chunk = stream.read(
            _READ_CHUNK if remaining < 0 else min(remaining, _READ_CHUNK)
        )
        if not chunk:
            return
        yield chunk
        if remaining > 0:
            remaining -= len(chunk)
            if remaining <= 0:
                return


def _build_scope(environ: dict[str, t.Any]) -> Scope:
    headers: list[tuple[bytes, bytes]] = []
    for key, value in environ.items():
        if key.startswith("HTTP_"):
            name = key[5:].replace("_", "-").lower()
            headers.append((name.encode("latin-1"), value.encode("latin-1")))

    content_type = environ.get("CONTENT_TYPE")
    if content_type:
        headers.append((b"content-type", content_type.encode("latin-1")))

    content_length = environ.get("CONTENT_LENGTH")
    if content_length:
        headers.append((b"content-length", str(content_length).encode("latin-1")))

    path = environ.get("PATH_INFO") or "/"
    # PEP 3333 里 PATH_INFO 是「字节按 latin-1 解码」的字符串，编码回去就是原字节。
    raw_path = path
    client: tuple[str, int] | None = None
    remote_addr = environ.get("REMOTE_ADDR")
    if remote_addr:
        try:
            remote_port = int(environ.get("REMOTE_PORT") or 0)
        except (TypeError, ValueError):
            remote_port = 0
        client = (remote_addr, remote_port)

    try:
        server_port = int(environ.get("SERVER_PORT") or 80)
    except (TypeError, ValueError):
        server_port = 80
    server = (environ.get("SERVER_NAME") or "localhost", server_port)

    return {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": (environ.get("SERVER_PROTOCOL") or "HTTP/1.1").split("/")[-1],
        "method": environ.get("REQUEST_METHOD") or "GET",
        "scheme": environ.get("wsgi.url_scheme") or "http",
        "path": path,
        "raw_path": raw_path.encode("latin-1", "replace"),
        "query_string": (environ.get("QUERY_STRING") or "").encode("latin-1"),
        "root_path": environ.get("SCRIPT_NAME") or "",
        "headers": headers,
        "client": client,
        "server": server,
    }


def _status_line(status: int) -> str:
    try:
        phrase = http.HTTPStatus(status).phrase
    except ValueError:  # 非标准状态码：状态行只要不以空白结尾就行
        return str(status)
    return f"{status} {phrase}"


class WSGIAdapter:
    """一个 pboot 应用对应的 WSGI 可调用对象。

    ``debug`` 为 ``None`` 时跟随 ``app.debug``：打开时把异常渲染成 500 文本页并
    打印栈，关闭时原样抛出，交给 WSGI 服务器记日志。
    """

    __slots__ = ("app", "_debug")

    def __init__(self, app: ASGIApp, *, debug: bool | None = None) -> None:
        self.app = app
        self._debug = debug

    @property
    def debug(self) -> bool:
        if self._debug is not None:
            return self._debug
        return bool(getattr(self.app, "debug", False))

    def __call__(
        self,
        environ: dict[str, t.Any],
        start_response: t.Callable[..., t.Any],
    ) -> list[bytes]:
        scope = _build_scope(environ)
        body = _iter_body(environ)
        chunks: list[bytes] = []
        state: dict[str, t.Any] = {"status": 500, "headers": []}
        # 请求体读完之后，receive 应该一直挂着等「客户端断开」——WSGI 里没有这个信号，
        # 于是永远等下去；响应结束时 ASGI 应用会取消这个等待中的协程。
        no_disconnect: asyncio.Event | None = None
        exhausted = False

        async def receive() -> Message:
            nonlocal exhausted, no_disconnect
            if exhausted:
                if no_disconnect is None:
                    no_disconnect = asyncio.Event()
                await no_disconnect.wait()
                return {"type": "http.disconnect"}  # pragma: no cover - 事件不会被 set

            try:
                chunk = next(body)
            except StopIteration:
                exhausted = True
                return {"type": "http.request", "body": b"", "more_body": False}

            return {"type": "http.request", "body": chunk, "more_body": True}

        async def send(message: Message) -> None:
            if message["type"] == "http.response.start":
                state["status"] = int(message["status"])
                state["headers"] = list(message.get("headers", ()))
            elif message["type"] == "http.response.body":
                data = message.get("body", b"")
                if data:
                    chunks.append(data)

        loop = _loop()
        if loop.is_running():  # pragma: no cover - 只有在线程里已经跑着循环时才可能
            raise RuntimeError(
                "pboot 的 WSGI 适配器必须在没有事件循环的线程上调用："
                "它自己驱动应用的事件循环。"
            )

        try:
            coro = t.cast(
                "t.Coroutine[t.Any, t.Any, None]", self.app(scope, receive, send)
            )
            _drive(loop, coro)
        except Exception:
            if not self.debug:
                raise
            traceback.print_exc()
            return self._error_response(start_response)

        status: int = state["status"]
        headers = [
            (name.decode("latin-1"), value.decode("latin-1"))
            for name, value in state["headers"]
            if name.lower() not in _HOP_BY_HOP
        ]
        payload = b"".join(chunks)
        has_length = any(name.lower() == "content-length" for name, _ in headers)

        method = (environ.get("REQUEST_METHOD") or "GET").upper()
        if method == "HEAD":
            if not has_length:
                headers.append(("Content-Length", str(len(payload))))
            payload = b""
        elif status in (204, 304) or 100 <= status < 200:
            payload = b""
            headers = [(k, v) for k, v in headers if k.lower() != "content-length"]
        elif not has_length:
            # 已经缓冲完了，比让服务器自己猜长度更省事，也避免分块响应。
            headers.append(("Content-Length", str(len(payload))))

        start_response(_status_line(status), headers)
        return [payload]

    @staticmethod
    def _error_response(start_response: t.Callable[..., t.Any]) -> list[bytes]:
        payload = traceback.format_exc().encode("utf-8", "replace")
        start_response(
            _status_line(500),
            [
                ("Content-Type", "text/plain; charset=utf-8"),
                ("Content-Length", str(len(payload))),
            ],
        )
        return [payload]


def wsgi_app(app: ASGIApp, *, debug: bool | None = None) -> WSGIAdapter:
    """返回 ``app`` 的 WSGI 可调用对象，等价于 ``WSGIAdapter(app)``。"""
    return WSGIAdapter(app, debug=debug)
