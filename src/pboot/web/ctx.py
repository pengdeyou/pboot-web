"""Application and request contexts.

Pboot keeps a single combined context object (an "app context" that may or
may not carry request information), stored in a :class:`~contextvars.ContextVar`.
The context is pushed for the duration of every request and every CLI
command.
"""

from __future__ import annotations

import contextvars
import typing as t
from functools import update_wrapper
from types import TracebackType

from .signals import appcontext_popped, appcontext_pushed

if t.TYPE_CHECKING:  # pragma: no cover
    import pboot.typing as te

    from .app import Pboot
    from .sessions import SessionMixin
    from .wrappers import Request


#: A singleton sentinel value for parameter defaults.
_sentinel = object()

#: The context variable holding the current :class:`AppContext`.
_cv_app: contextvars.ContextVar[AppContext] = contextvars.ContextVar(
    "pboot.web.app_ctx"
)


class _AppCtxGlobals:
    """A plain object used as a namespace for data stored during an
    application context.

    Creating an app context automatically creates this object, which is
    made available as the :data:`.g` proxy.
    """

    def __getattr__(self, name: str) -> t.Any:
        try:
            return self.__dict__[name]
        except KeyError:
            raise AttributeError(name) from None

    def __setattr__(self, name: str, value: t.Any) -> None:
        self.__dict__[name] = value

    def __delattr__(self, name: str) -> None:
        try:
            del self.__dict__[name]
        except KeyError:
            raise AttributeError(name) from None

    def get(self, name: str, default: t.Any | None = None) -> t.Any:
        """Get an attribute by name, or a default value."""
        return self.__dict__.get(name, default)

    def pop(self, name: str, default: t.Any = _sentinel) -> t.Any:
        """Get and remove an attribute by name."""
        if default is _sentinel:
            return self.__dict__.pop(name)
        return self.__dict__.pop(name, default)

    def setdefault(self, name: str, default: t.Any = None) -> t.Any:
        """Get the value of an attribute if present, otherwise set it."""
        return self.__dict__.setdefault(name, default)

    def __contains__(self, item: str) -> bool:
        return item in self.__dict__

    def __iter__(self) -> t.Iterator[str]:
        return iter(self.__dict__)

    def __repr__(self) -> str:
        ctx = _cv_app.get(None)
        if ctx is not None:
            return f"<core.g of '{ctx.app.name}'>"
        return object.__repr__(self)


_VAR_POSITIONAL = 0x04  # CO_VARARGS


def _accepts_exc(func: t.Callable[..., t.Any]) -> bool:
    """Whether the callable accepts an exception argument.

    走 ``__code__`` 快路径：``inspect.signature`` 一次要 15–30 µs，而这里是**每个请求**
    都要问一遍的场景（每个 teardown / 错误处理器都会问），实测把挂了一个 teardown 的
    应用每请求开销从 ~48 µs 压到 ~4 µs。
    """
    code = getattr(func, "__code__", None)

    if code is not None:
        count = code.co_argcount + code.co_kwonlyargcount

        if getattr(func, "__self__", None) is not None:
            # 绑定方法：co_argcount 里含 self / cls，不算用户参数。
            count -= 1

        if count > 0 or code.co_flags & _VAR_POSITIONAL:
            return True

        return False

    import inspect

    try:
        sig = inspect.signature(func)
    except (TypeError, ValueError):  # pragma: no cover
        return False

    for param in sig.parameters.values():
        if param.kind is inspect.Parameter.VAR_POSITIONAL:
            return True
        if param.kind in (
            inspect.Parameter.POSITIONAL_ONLY,
            inspect.Parameter.POSITIONAL_OR_KEYWORD,
        ):
            return True

    return False


def after_this_request(f: t.Callable[..., t.Any]) -> t.Callable[..., t.Any]:
    """Decorate a function to run after the current request.

    The behavior is the same as :meth:`.Pboot.after_request`, except it only
    applies to the current request, therefore it must be used within a
    request context, rather than during setup.
    """
    ctx = _cv_app.get(None)

    if ctx is None or not ctx.has_request:
        raise RuntimeError(
            "'after_this_request' can only be used when a request"
            " context is active, such as in a view function."
        )

    ctx._after_request_functions.append(f)
    return f


F = t.TypeVar("F", bound=t.Callable[..., t.Any])


def copy_current_request_context(f: F) -> F:
    """Decorate a function to run inside the current request context.

    This can be used when starting a background task, otherwise it will not
    see the app and request objects that were active in the parent.
    """
    original = _cv_app.get(None)

    if original is None:
        raise RuntimeError(
            "'copy_current_request_context' can only be used when a"
            " request context is active, such as in a view function."
        )

    async def wrapper(*args: t.Any, **kwargs: t.Any) -> t.Any:
        with original.copy():
            result = f(*args, **kwargs)
            if hasattr(result, "__await__"):
                result = await result
            return result

    return update_wrapper(wrapper, f)  # type: ignore[return-value]


def has_request_context() -> bool:
    """Test if an app context is active and if it has request information."""
    return (ctx := _cv_app.get(None)) is not None and ctx.has_request


def has_app_context() -> bool:
    """Test if an app context is active.

    Unlike :func:`has_request_context` this can be true outside a request,
    such as in a CLI command.
    """
    return _cv_app.get(None) is not None


class AppContext:
    """An app context contains information about an app, and about the request
    when handling a request.

    A context is pushed at the beginning of each request and CLI command, and
    popped at the end. It is a "request context" if it has request
    information, and an "app context" if not.
    """

    def __init__(
        self,
        app: Pboot,
        request: Request | None = None,
        session: SessionMixin | None = None,
    ) -> None:
        self.app = app
        self.request = request
        self._session = session
        self._session_loaded = session is not None
        self.g = _AppCtxGlobals()
        self._after_request_functions: list[t.Callable[..., t.Any]] = []
        self._cv_tokens: list[tuple[contextvars.ContextVar[t.Any], t.Any]] = []
        self._teardown_done = False

    @property
    def has_request(self) -> bool:
        """Whether this context carries request information."""
        return self.request is not None

    def copy(self) -> te.Self:
        """Return a shallow copy of this context."""
        ctx = self.__class__(self.app, self.request, self._session)
        ctx.g = self.g
        ctx._after_request_functions = list(self._after_request_functions)
        return ctx

    @property
    def session(self) -> SessionMixin:
        """The session object for this context.

        The session is loaded the first time it is accessed, rather than
        when the context is pushed.
        """
        if self._session is None:
            if self.request is None:
                raise RuntimeError(
                    "Working outside of request context. A session is only"
                    " available when a request is being handled."
                )
            self._session = self.app.session_interface.open_session(
                self.app, self.request
            )
            if self._session is None:
                self._session = self.app.session_interface.make_null_session(self.app)
        self._session_loaded = True

        if self._session is not None:
            self._session.accessed = True

        return self._session

    @session.setter
    def session(self, value: SessionMixin) -> None:
        self._session = value
        self._session_loaded = True

    def match_request(self) -> None:
        """Mark the context as matching the current request.

        Kept for API compatibility with the Flask-style context objects.
        """

    def push(self) -> None:
        """Push this context onto the context stack."""
        self._cv_tokens.append((_cv_app, _cv_app.set(self)))
        # 没有接收者时 blinker 也照样走一遍 send 的分发逻辑，实测两次信号
        # 就要 2 µs 以上；先看 receivers 能直接省掉。
        if appcontext_pushed.receivers:
            appcontext_pushed.send(self.app)

    def pop(self, exc: BaseException | None = None) -> None:
        """Pop this context off the context stack."""
        try:
            var, token = self._cv_tokens.pop()
        except IndexError:
            raise RuntimeError(f"Popped wrong app context {self!r}.") from None

        # 先跑 teardown 再 reset：teardown 函数里会用到 current_app / g（Flask 扩展
        # 基本都这么写，比如 pbatis 的 session.remove()）。先 reset 的话它们看到的是
        # 「没有应用上下文」，teardown 静默失败、会话泄漏。
        if not self._teardown_done:
            self._teardown_done = True
            self._run_teardown(exc)

        var.reset(token)
        if appcontext_popped.receivers:
            appcontext_popped.send(self.app)

    def _teardown_funcs(self) -> list[t.Callable[..., t.Any]]:
        # 绝大多数应用一个 teardown 都没注册，别为每请求拼两个空 list。
        request_funcs = self.app.teardown_request_funcs.get(None)
        app_funcs = self.app.teardown_appcontext_funcs
        if not request_funcs and not app_funcs:
            return []
        return [*(request_funcs or ()), *app_funcs]

    async def run_teardown(self, exc: BaseException | None = None) -> None:
        """Run the teardown functions, awaiting async ones."""
        if self._teardown_done:
            return

        self._teardown_done = True

        # 每个请求都会走到这里，而大多数应用一个 teardown 都没注册：先取
        # 函数列表，为空就直接返回，省掉 ``import inspect`` 与一次循环。
        funcs = self._teardown_funcs()
        if not funcs:
            return

        import inspect

        for func in funcs:
            try:
                result = func(exc) if _accepts_exc(func) else func()

                if inspect.isawaitable(result):
                    await result
            except Exception:  # pragma: no cover
                self.app.logger.exception("Error in teardown function")

    def _run_teardown(self, exc: BaseException | None) -> None:
        """Run the teardown functions.

        Async functions are scheduled on the running loop, or executed with
        :func:`asyncio.run` when there is no loop.
        """
        self._teardown_done = True

        funcs = self._teardown_funcs()
        if not funcs:
            return

        import asyncio
        import inspect

        for func in funcs:
            try:
                result = func(exc) if _accepts_exc(func) else func()

                if inspect.isawaitable(result):
                    # 用默认参数绑定, 避免闭包捕获到循环里的下一个 result。
                    async def _await(value: t.Any = result) -> None:
                        await value

                    try:
                        loop = asyncio.get_running_loop()
                    except RuntimeError:
                        asyncio.run(_await())
                    else:
                        loop.create_task(_await())
            except Exception:  # pragma: no cover
                self.app.logger.exception("Error in teardown function")

    def __enter__(self) -> te.Self:
        self.push()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.pop(exc_value)

    def __repr__(self) -> str:
        return f"<{type(self).__name__} {self.app.name!r} bound={self.has_request}>"
