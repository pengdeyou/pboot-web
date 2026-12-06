from pboot.kernel.types import ASGIApp, Receive, Scope, Send


# Used mainly to close files after the request is done, dependencies are closed
# in their own AsyncExitStack
class AsyncExitStackMiddleware:
    def __init__(
        self, app: ASGIApp, context_name: str = "pboot_middleware_astack"
    ) -> None:
        self.app = app
        self.context_name = context_name

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        # 不再预建空栈：绝大多数请求从来不会往里 push 任何回调（编译期生成的
        # 精简处理器根本不看这个 key），真正需要收尾文件时由路由处理器自己建。
        # 正常路径因此只剩两次 scope 字典操作，省掉一次 AsyncExitStack() 分配
        # 和一次必然为空的 __aexit__ 调用。
        scope[self.context_name] = None
        try:
            await self.app(scope, receive, send)
        except BaseException as exc:  # noqa: BLE001 - 原样交回退出回调判断
            stack = scope[self.context_name]
            if stack is None:
                raise
            if not await stack.__aexit__(type(exc), exc, exc.__traceback__):
                raise
        else:
            stack = scope[self.context_name]
            if stack is not None:
                await stack.__aexit__(None, None, None)
