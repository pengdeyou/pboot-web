"""同步处理函数的执行方式开关。

pboot-web 的处理器可以写成 ``def``（Flask 风格）或 ``async def``。``def`` 默认放到
线程池里跑，这样处理器里调用阻塞 API（数据库驱动、``requests``、文件 IO）不会卡住
事件循环；代价是每个请求多一次跨线程交接，实测约 30µs，纯计算型的轻处理器会因此
慢一倍以上。

``sync_inline=True``（或环境变量 ``PBOOT_SYNC_INLINE=1``）让 ``def`` 处理器直接在
事件循环里执行，省掉这次交接。**只适合内部不阻塞的处理器**：一旦在循环里做阻塞调用，
整个 worker 的并发都会停在那里。

必须在注册路由之前设置（``Pboot(sync_inline=True)`` 在构造时就会设置），因为
``request_response`` 在注册时就把调度方式闭包进去了。
"""

from __future__ import annotations

_INLINE = False


def set_sync_inline(enabled: bool) -> None:
    global _INLINE
    _INLINE = bool(enabled)


def sync_inline() -> bool:
    return _INLINE
