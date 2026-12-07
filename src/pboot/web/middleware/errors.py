"""``ServerErrorMiddleware`` 与 ``ExceptionTelemetryMiddleware`` 合并成一层。

这两层在中间件栈里是紧挨着的（都在用户中间件之外），各自只做「包一次
``send`` + ``try/except``」，合并后每请求少一次协程调用、少一层 ``send``
转发，语义逐行保持：

* 非 ``http`` 作用域（websocket / lifespan）不包 ``send``，异常照样先交给
  遥测记录再往上抛；
* 遥测只在**未处理**的异常上记录一次，和原来「FastException 在里层先吞掉
  受控异常、遥测看不到」的顺序一致；
* ``debug`` 分支、自定义 500 处理器、默认 500 响应、响应已开始就不再发，
  以及「处理完继续把异常抛给服务器」都保持原样。
"""

from __future__ import annotations

from pboot.kernel._utils import is_async_callable
from pboot.kernel.concurrency import run_in_threadpool
from pboot.kernel.middleware.errors import ServerErrorMiddleware
from pboot.kernel.requests import Request
from pboot.kernel.types import Receive, Scope, Send


def _record_exception(scope: Scope, exc: Exception) -> None:
    """把异常记到当前 span 上。

    遥测是可选依赖（``pboot[otel]``），没装就什么都不做：正常路径不该付导入的
    钱，更没有理由因为它缺装而把一个 500 变成导入错误。
    """
    try:
        from pboot.web.telemetry import _asgi
    except ModuleNotFoundError:
        return
    _asgi._exception(scope=scope, exc=exc)


from pboot.web.middleware.exceptions import _RESPONSE_STARTED_KEY  # noqa: E402


class ServerErrorTelemetryMiddleware(ServerErrorMiddleware):
    """一个实例承担原来两层中间件的职责。"""

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            try:
                await self.app(scope, receive, send)
            except Exception as exc:
                _record_exception(scope, exc)
                raise
            return

        # 不再自己包一层 send：里层 ``ExceptionExitStackMiddleware`` 已经把
        # "响应是否已开始"写进 scope，这里读一次就够了。
        started_key = _RESPONSE_STARTED_KEY

        try:
            await self.app(scope, receive, send)
        except Exception as exc:
            # 走到这里说明里层没有处理器接手：先记遥测，再走 500 分支。
            _record_exception(scope, exc)
            request = Request(scope)
            if self.debug:
                response = await run_in_threadpool(self.debug_response, request, exc)
            elif self.handler is None:
                response = self.error_response(request, exc)
            elif is_async_callable(self.handler):
                response = await self.handler(request, exc)  # ty: ignore[invalid-assignment]
            else:
                response = await run_in_threadpool(self.handler, request, exc)

            if not scope.get(started_key):
                try:
                    await response(scope, receive, send)
                except Exception:  # noqa: BLE001 - 响应其实已经发完，服务器会拒收
                    # 极端情况：用户中间件自己写了响应又抛异常，而这个标记只有
                    # 里层异常中间件会写。这时 500 发不出去，按原样继续抛。
                    pass

            # 始终继续抛，交给服务器记录日志 / 测试客户端决定是否抛出。
            raise exc
