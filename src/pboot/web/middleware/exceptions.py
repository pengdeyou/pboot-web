"""异常中间件：``starlette.middleware.exceptions.ExceptionMiddleware`` 的等价快版。

PbootApp 的实现每请求都要做三件与“正常返回”无关的事：

1. 先构造 ``Request(scope, receive, send)``（约 0.6 µs）；
2. 调 ``wrap_app_handling_exceptions`` 造出 ``wrapped_app`` + ``sender`` 两个
   闭包（约 1.2 µs）；
3. 再进一层协程帧把 ``wrapped_app`` 跑起来。

异常处理分支只在出错时才会用到，所以这里把它整体挪进 ``except`` 里，
正常路径只剩一次 ``await self.app(...)``。语义逐行对齐 PbootApp：

* ``scope["starlette.exception_handlers"]`` 照样写入，路由层依旧能取到；
* 状态码处理器优先于异常类处理器；``HTTPException`` 走 ``_status_handlers``；
* 同步处理器丢线程池、异步处理器直接 await；
* ``response_started`` 后仍抛受控异常则报 ``RuntimeError``；
* 处理完清空 ``__traceback__``，避免复用的异常实例累积引用。

``ServerErrorMiddleware`` 挂在它外面，所以 500 分支的行为不受影响。
"""

from __future__ import annotations

from pboot.kernel._exception_handler import _lookup_exception_handler
from pboot.kernel._utils import is_async_callable
from pboot.kernel.concurrency import run_in_threadpool
from pboot.kernel.exceptions import HTTPException
from pboot.kernel.middleware.exceptions import ExceptionMiddleware
from pboot.kernel.requests import Request
from pboot.kernel.types import Message, Receive, Scope, Send
from pboot.kernel.websockets import WebSocket


class FastExceptionMiddleware(ExceptionMiddleware):
    """复用 PbootApp 的处理器注册逻辑，只替换 ``__call__``。"""

    def __init__(self, app, handlers=None, debug: bool = False) -> None:
        super().__init__(app, handlers=handlers, debug=debug)
        # 处理器表在 __init__ 里就固定了，是不是协程函数不必每请求用
        # inspect 重新判断（一次约 0.6 µs；只在出错时才走，但 404 走得多）。
        self._async_handler_ids = {
            id(handler): is_async_callable(handler)
            for handler in (
                *self._exception_handlers.values(),
                *self._status_handlers.values(),
            )
        }

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return

        exception_handlers = self._exception_handlers
        status_handlers = self._status_handlers
        scope["starlette.exception_handlers"] = (exception_handlers, status_handlers)

        response_started = False

        async def sender(message: Message) -> None:
            nonlocal response_started
            if message["type"] == "http.response.start":
                response_started = True
            await send(message)

        try:
            await self.app(scope, receive, sender)
            return
        except Exception as exc:
            handler = None
            if isinstance(exc, HTTPException):
                handler = status_handlers.get(exc.status_code)
            if handler is None:
                handler = _lookup_exception_handler(exception_handlers, exc)
            if handler is None:
                raise
            if response_started:
                raise RuntimeError(
                    "Caught handled exception, but response already started."
                ) from exc

            # 只有真的要调用处理器时才需要连接对象。
            if scope["type"] == "http":
                conn: Request | WebSocket = Request(scope, receive, send)
            else:
                conn = WebSocket(scope, receive, send)

            is_async = self._async_handler_ids.get(id(handler))
            if is_async is None:
                # 处理器是中间件栈建好之后才注册的，退回一次现场判断。
                is_async = is_async_callable(handler)
            if is_async:
                response = await handler(conn, exc)
            else:
                response = await run_in_threadpool(handler, conn, exc)
            if response is not None:
                await response(scope, receive, sender)
            # 复用的异常实例会跨请求累积 traceback，处理完就摘掉。
            exc.__traceback__ = None


#: 写进 scope 的"响应是否已开始"标记，跨中间件读取。
_RESPONSE_STARTED_KEY = "pboot.web.response_started"


class ExceptionExitStackMiddleware(FastExceptionMiddleware):
    """``FastExceptionMiddleware`` 与 ``AsyncExitStackMiddleware`` 合并成一层。

    两层在栈里相邻（都在用户中间件之内），各只做「try/except + 收尾」，
    合并后每请求少一次协程调用。收尾时机不变：栈仍然在异常向上传播时、
    以及正常响应（含流式响应）全部发完之后关闭。

    ``scope["pboot_middleware_astack"]`` 依旧只放一个 ``None`` 占位，真正要
    关文件（表单上传）时由路由处理器自己建。
    """

    def __init__(
        self,
        app,
        handlers=None,
        debug: bool = False,
        context_name: str = "pboot_middleware_astack",
    ) -> None:
        super().__init__(app, handlers=handlers, debug=debug)
        self.context_name = context_name
        # 处理器表每请求都要写进 scope，元组本身注册期就能定好，别每次现拼。
        self._scope_handlers = (
            self._exception_handlers,
            self._status_handlers,
        )

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return

        exception_handlers = self._exception_handlers
        status_handlers = self._status_handlers
        scope["starlette.exception_handlers"] = self._scope_handlers

        stack_key = self.context_name
        scope[stack_key] = None
        response_started = False
        # 顺手把"响应已开始"写进 scope：外层 ServerErrorTelemetryMiddleware
        # 直接读这个键，就不必再包一层 send 了。
        started_key = _RESPONSE_STARTED_KEY

        async def sender(message: Message) -> None:
            nonlocal response_started
            if message["type"] == "http.response.start":
                response_started = True
                scope[started_key] = True
            await send(message)

        try:
            await self.app(scope, receive, sender)
        except BaseException as exc:  # noqa: BLE001 - 退出回调可以抑制异常
            stack = scope[stack_key]
            if stack is not None and await stack.__aexit__(
                type(exc), exc, exc.__traceback__
            ):
                return
            if not isinstance(exc, Exception):
                raise
            handler = None
            if isinstance(exc, HTTPException):
                handler = status_handlers.get(exc.status_code)
            if handler is None:
                handler = _lookup_exception_handler(exception_handlers, exc)
            if handler is None:
                raise
            if response_started:
                raise RuntimeError(
                    "Caught handled exception, but response already started."
                ) from exc

            if scope["type"] == "http":
                conn: Request | WebSocket = Request(scope, receive, send)
            else:
                conn = WebSocket(scope, receive, send)

            is_async = self._async_handler_ids.get(id(handler))
            if is_async is None:
                # 处理器是中间件栈建好之后才注册的，退回一次现场判断。
                is_async = is_async_callable(handler)
            if is_async:
                response = await handler(conn, exc)
            else:
                response = await run_in_threadpool(handler, conn, exc)
            if response is not None:
                await response(scope, receive, sender)
            exc.__traceback__ = None
        else:
            stack = scope[stack_key]
            if stack is not None:
                await stack.__aexit__(None, None, None)


# 兼容：老名字继续指向原来的独立实现。
__all__ = ["FastExceptionMiddleware", "ExceptionExitStackMiddleware"]
