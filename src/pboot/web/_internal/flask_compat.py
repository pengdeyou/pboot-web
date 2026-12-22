"""Flask-style compatibility layer.

This module implements the Flask-style application API on top of the
Pboot (FastAPI) core: application and request contexts, sessions,
templates, blueprints, error handlers, the test client and the CLI.

The request lifecycle is handled by :class:`PbootContextMiddleware`, which
pushes the context, loads the session and runs the teardown functions, and
by :class:`PbootRoute`, which runs the ``before_request`` and
``after_request`` functions around the view.
"""

from __future__ import annotations

import inspect
import os
import re
import typing as t
from collections.abc import Mapping
from datetime import timedelta
from urllib.parse import quote, urlencode

from pboot.kernel.datastructures import MutableHeaders
from pboot.kernel.exceptions import HTTPException
from pboot.kernel.requests import Request as KernelRequest
from pboot.kernel.responses import Response
from pboot.kernel.staticfiles import StaticFiles
from pboot.kernel.types import ASGIApp, Message, Receive, Scope, Send

if t.TYPE_CHECKING:
    from ..templating import DispatchingJinjaLoader, Environment

from ..config import Config
from ..ctx import AppContext, _cv_app
from ..helpers import make_response, redirect
from ..json.provider import DefaultJSONProvider, JSONProvider
from ..routing import APIRoute, APIRouter
from ..sessions import SecureCookieSessionInterface, SessionInterface
from ..signals import (
    appcontext_tearing_down,
    got_request_exception,
    request_finished,
    request_started,
    request_tearing_down,
)
from ..wrappers import Request as PbootRequest
from ..wrappers import Response as PbootResponse

if t.TYPE_CHECKING:  # pragma: no cover
    from ..app import Pboot
    from ..blueprints import Blueprint
    from ..wrappers import Request


_RULE_RE = re.compile(
    r"<(?:(?P<converter>[a-zA-Z_][a-zA-Z0-9_]*)(?:\([^)]*\))?:)?(?P<name>[a-zA-Z_][a-zA-Z0-9_]*)>"
)

#: Converters that PbootApp provides out of the box.
_CONVERTERS = {"str", "int", "float", "path", "uuid"}


def _append_query(url: str, params: dict[str, str]) -> str:
    """Add query parameters to a URL."""
    separator = "&" if "?" in url else "?"
    query = "&".join(f"{quote(k)}={quote(v)}" for k, v in params.items())
    return f"{url}{separator}{query}"


def translate_rule(rule: str) -> str:
    """Translate a Flask-style URL rule into a PbootApp path.

    ``/users/<int:user_id>`` becomes ``/users/{user_id:int}``.
    """
    if "<" not in rule:
        return rule

    def replace(match: re.Match[str]) -> str:
        converter = match.group("converter") or "str"
        name = match.group("name")

        if converter not in _CONVERTERS:
            converter = "str"

        return "{" + name + ":" + converter + "}"

    return _RULE_RE.sub(replace, rule)


async def _maybe_await(value: t.Any) -> t.Any:
    if inspect.isawaitable(value):
        return await value
    return value


def _accepts_argument(func: t.Callable[..., t.Any], name: str) -> bool:
    """Whether the callable accepts an argument with the given name."""
    try:
        sig = inspect.signature(func)
    except (TypeError, ValueError):  # pragma: no cover
        return False

    for param in sig.parameters.values():
        if param.name == name and param.kind in (
            inspect.Parameter.POSITIONAL_ONLY,
            inspect.Parameter.POSITIONAL_OR_KEYWORD,
            inspect.Parameter.KEYWORD_ONLY,
        ):
            return True

    return False


def _positional_count(func: t.Callable[..., t.Any]) -> int:
    try:
        sig = inspect.signature(func)
    except (TypeError, ValueError):  # pragma: no cover
        return 0

    count = 0
    for param in sig.parameters.values():
        if param.kind in (
            inspect.Parameter.POSITIONAL_ONLY,
            inspect.Parameter.POSITIONAL_OR_KEYWORD,
        ):
            count += 1
        elif param.kind is inspect.Parameter.VAR_POSITIONAL:
            return count + 1
    return count


async def call_view(
    view: t.Callable[..., t.Any], request: Request, **kwargs: t.Any
) -> t.Any:
    """Call a Flask-style view function with the given arguments."""
    call_kwargs = dict(kwargs)

    if _accepts_argument(view, "request"):
        call_kwargs["request"] = request

    try:
        sig = inspect.signature(view)
    except (TypeError, ValueError):  # pragma: no cover
        sig = None

    if sig is not None and not any(
        p.kind is inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()
    ):
        allowed = {
            name
            for name, p in sig.parameters.items()
            if p.kind
            in (
                inspect.Parameter.POSITIONAL_OR_KEYWORD,
                inspect.Parameter.KEYWORD_ONLY,
            )
        }
        call_kwargs = {k: v for k, v in call_kwargs.items() if k in allowed}

    return await _maybe_await(view(**call_kwargs))


async def call_hook(func: t.Callable[..., t.Any], *args: t.Any) -> t.Any:
    """Call a hook function, passing only the arguments it accepts."""
    count = _positional_count(func)

    if count == 0:
        return await _maybe_await(func())

    if count == 1:
        return await _maybe_await(func(args[0]))

    return await _maybe_await(func(*args))


class PbootRouter(APIRouter):
    """The router used by Pboot.

    Routes whose path uses the Flask syntax, such as
    ``/users/<int:user_id>``, are registered as Flask-style routes, while
    paths that use the FastAPI syntax, such as ``/users/{user_id}``, are
    registered as regular API routes.
    """

    def add_api_route(self, path: str, endpoint: t.Any, **kwargs: t.Any) -> None:
        if "<" in path:
            app = self.dependency_overrides_provider

            if app is None:  # pragma: no cover
                return super().add_api_route(path, endpoint, **kwargs)

            methods = kwargs.get("methods") or ["GET"]
            app.add_url_rule(path, view_func=endpoint, methods=methods)
            return

        super().add_api_route(path, endpoint, **kwargs)


class PbootAPIRoute(APIRoute):
    """A route that runs the ``before_request`` and ``after_request``
    functions around the view.
    """

    def __init__(self, *args: t.Any, **kwargs: t.Any) -> None:
        super().__init__(*args, **kwargs)
        self.pboot_blueprints: list[str] = []
        self.pboot_automatic_options: bool = False
        #: 该路由是不是 Flask 风格（决定错误响应是 HTML 还是 JSON）
        self.pboot_flask_style: bool = False

    def _pboot_hook_lists(
        self,
        app: Pboot,
    ) -> tuple[list[t.Any], list[t.Any], list[t.Any]]:
        """注册期把 before/after/url_value 钩子拍平成三个列表，请求期只做遍历。"""
        names = tuple(getattr(self, "pboot_blueprints", []) or ())
        fp = (
            id(app),
            names,
            len(app.url_value_preprocessors),
            len(app.before_request_funcs),
            len(app.after_request_funcs),
        )
        cache = getattr(self, "_pboot_hook_cache", None)
        if cache is not None and cache[0] == fp:
            return t.cast("tuple[list[t.Any], list[t.Any], list[t.Any]]", cache[1])
        url_pre: list[t.Any] = []
        before: list[t.Any] = []
        for name in (None, *names):
            url_pre.extend(app.url_value_preprocessors.get(name, ()))
        for name in (None, *names):
            before.extend(app.before_request_funcs.get(name, ()))
        after: list[t.Any] = []
        for name in (None, *names):
            after.extend(reversed(app.after_request_funcs.get(name, ())))
        lists = (url_pre, before, after)
        self._pboot_hook_cache = (fp, lists)
        return lists

    def get_route_handler(
        self,
    ) -> t.Callable[[KernelRequest], t.Coroutine[t.Any, t.Any, Response]]:
        original_route_handler = super().get_route_handler()
        # 把"这条路由不需要 request/function 两个 AsyncExitStack"的判断透传出去，
        # 否则外层 request_response 会照样每请求建两个栈。
        needs_stacks = getattr(original_route_handler, "_pboot_needs_stacks", True)
        # 留着没有包装的原始处理器，flask_context 关掉时可以把下面这层包装整个拆掉。
        self._pboot_raw_handler = original_route_handler

        async def pboot_route_handler(request: KernelRequest) -> Response:
            response: Response | None = None

            app = request.scope.get("app")
            if app is None or not getattr(app, "flask_context", True):
                # 非 Flask 模式：钩子、蓝图和 after_this_request 都不存在
                # （注册它们的入口都在该模式下被挡住），连 "已跑过 after_request"
                # 这个标记也没有中间件会读，直接进原处理器。
                return await original_route_handler(request)

            if self.pboot_automatic_options and request.method == "OPTIONS":
                allow = ", ".join(sorted(self.methods or set()))
                return Response("", status_code=200, headers={"Allow": allow})

            # 绝大多数应用一个 Flask 钩子都不注册。那种情况下解析钩子列表纯粹是
            # 白花钱，所以先用三个空判断兜住，再决定要不要真的拍平。
            hooks = (
                self._pboot_hook_lists(app)
                if app is not None
                and (
                    app.before_request_funcs
                    or app.after_request_funcs
                    or app.url_value_preprocessors
                )
                else None
            )

            if hooks is not None:
                for func in hooks[0]:
                    await call_hook(func, request)
                for func in hooks[1]:
                    rv = await call_hook(func, request)
                    if rv is not None:
                        response = make_response(rv)
                        break

            if response is None:
                response = await original_route_handler(request)

            if hooks is not None:
                for func in hooks[2]:
                    rv = await call_hook(func, response)
                    if rv is not None:
                        response = rv

            ctx = _cv_app.get(None)
            if ctx is not None:
                for func in reversed(ctx._after_request_functions):
                    rv = await call_hook(func, response)
                    if rv is not None:
                        response = rv

            # 标记一下, 避免中间件对同一响应再执行一次 after_request。
            request.scope["pboot_after_request"] = True

            return response

        t.cast("t.Any", pboot_route_handler)._pboot_needs_stacks = needs_stacks
        return pboot_route_handler

    def _pboot_use_direct_handler(self) -> bool:
        """把上面那层兼容包装器整个摘掉，直接走处理器本身。

        只有 ``flask_context=False`` 时才成立：那个模式下钩子、蓝图、
        ``after_this_request`` 的注册入口都被挡住，包装器里除了
        ``return await original_route_handler(request)`` 什么都不做，
        但它仍要付一次协程创建 + 一层 await 的钱。

        返回是否真的换过（幂等，重复调用直接跳过）。
        """
        if getattr(self, "_pboot_direct", False):
            return False
        raw = getattr(self, "_pboot_raw_handler", None)
        if raw is None:  # pragma: no cover - 自定义 route 覆写了 get_route_handler
            return False
        from .._internal.body_limit import wrap_app_with_body_limit
        from ..routing import request_response

        self.app = wrap_app_with_body_limit(
            request_response(raw, stacks=getattr(raw, "_pboot_needs_stacks", True)),
            getattr(self, "max_body_size", None),
        )
        self._pboot_direct = True
        return True


# 请求体已经完整读进内存时放在 scope 里的键，供路由处理器直接取用。
# 值必须与 `pboot.kernel.requests.BUFFERED_BODY_KEY`（kernel 4.2.1 起导出）一致；
# 这里保留字面量，是为了让本包在更早的 kernel 上也能安装、导入。
_BUFFERED_BODY_KEY = "pboot_buffered_body"


async def _buffer_body(receive: Receive, scope: Scope) -> Receive:
    """Buffer the request body so that it can be read more than once.

    The context wrapper and the dependency solver both need access to the
    body, but an ASGI receive channel can only be consumed once.
    """
    # 直接扫原始 header 列表：``Headers(scope)`` 会把所有头解码进一个 dict，
    # 而这里只需要知道"有没有 body"这一个布尔量，实测前者贵约 0.7 µs。
    content_length: bytes | None = None
    has_transfer_encoding = False
    for key, value in scope.get("headers") or ():
        if key == b"content-length":
            content_length = value
        elif key == b"transfer-encoding":
            has_transfer_encoding = True

    has_body = (content_length is not None and content_length != b"0") or (
        has_transfer_encoding
    )

    if not has_body:
        return receive

    body = b""
    more = True

    while more:
        message = await receive()

        if message["type"] == "http.disconnect":
            break

        body += message.get("body", b"")
        more = message.get("more_body", False)

    delivered = False

    async def replay() -> Message:
        """第一次读：给出整份请求体；之后：交回真的 ``receive``。

        只交付一次是因为这个通道还有第二个使用者——``StreamingResponse`` /
        ``FileResponse`` 在 ASGI spec < 2.4 时会起一个 ``listen_for_disconnect``
        协程，循环等着 ``http.disconnect``。如果这里每次都立刻返回一条
        ``http.request``，那个循环就永远拿不到可以阻塞的消息：``await`` 一个
        立刻返回的协程不会让出事件循环，于是它把 worker 占死在 100% CPU 上，
        同进程其它请求（包括 ``/docs``）全部超时。

        代价是"再读一次 body"只能靠 ``scope[_BUFFERED_BODY_KEY]``（
        :meth:`Request.body` / ``stream`` 已经优先用它），不再从 receive 拿。
        """
        nonlocal delivered
        if not delivered:
            delivered = True
            return {"type": "http.request", "body": body, "more_body": False}
        return await receive()

    # 顺手把读到的字节挂到 scope 上：route handler 里就不用再走一遍
    # `Request.body()`（那里要建 async generator，实测约 10 µs）。
    scope[_BUFFERED_BODY_KEY] = body

    return replay


class PbootContextMiddleware:
    """Push the application context, load the session and run the teardown
    functions around every request.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        app = scope["app"]
        receive = await _buffer_body(receive, scope)

        request = PbootRequest(scope, receive=receive)
        # 不再往 scope 里塞住一个 PbootRequest：scope → request → scope 的循环
        # 引用让每个请求的 scope 都要等 GC 才回收，实测多花 6~7 µs。Flask
        # 视图改从 AppContext 上取（见下），FastAPI 风格的路由本来也用不到它。

        ctx = AppContext(app, request)
        ctx.push()
        if request_started.receivers:
            request_started.send(app)

        async def send_wrapper(message: Message) -> None:
            if message["type"] == "http.response.start":
                self._save_session(app, ctx, message)
                await self._run_after_request(app, ctx, message)
            await send(message)

        exc: BaseException | None = None

        try:
            await self.app(scope, receive, send_wrapper)
        except BaseException as e:
            exc = e
            got_request_exception.send(app, exception=e)
            raise
        finally:
            if request_tearing_down.receivers:
                request_tearing_down.send(app, exc=exc)
            await ctx.run_teardown(exc)
            if appcontext_tearing_down.receivers:
                appcontext_tearing_down.send(app, exc=exc)
            if request_finished.receivers:
                request_finished.send(app)
            ctx.pop()
            # Close the uploaded files of forms that were parsed by a
            # Flask-style view, so that temporary files are not leaked.
            # ``Request.close()`` 是个协程，只有真的解析过表单才需要调用：
            # 绝大多数请求走这里时 ``_form`` 都没建，省掉一次协程往返。
            if "_form" in request.__dict__:
                await request.close()

    async def _run_after_request(
        self, app: Pboot, ctx: AppContext, message: Message
    ) -> None:
        """Run the ``after_request`` functions for responses that did not go
        through a route handler, such as 404 responses.

        Flask runs ``after_request`` for every response, including the
        ones produced by error handlers.
        """
        if ctx.request is not None and ctx.request.scope.get("pboot_after_request"):
            return

        funcs = app.after_request_funcs.get(None, [])

        if not funcs:
            return

        headers = MutableHeaders(scope=message)
        response = Response(
            content=b"",
            status_code=int(message.get("status", 200)),
            headers=dict(headers),
        )

        for func in reversed(funcs):
            rv = await call_hook(func, response)
            if rv is not None:
                response = rv

        message["status"] = response.status_code
        headers = MutableHeaders(scope=message)
        for key, value in response.headers.items():
            if key.lower() in {"content-length", "content-type"}:
                continue
            headers[key] = value

    def _save_session(self, app: Pboot, ctx: AppContext, message: Message) -> None:
        if not ctx._session_loaded:
            return

        session = ctx._session
        headers = MutableHeaders(scope=message)

        if session is not None and session.accessed:
            _add_vary(headers, "Cookie")

        if session is None:
            return

        try:
            cookie = app.session_interface.save_session(app, session)
        except Exception:  # pragma: no cover
            cookie = None

        if cookie:
            headers.append("set-cookie", cookie)

    async def _run_teardown(self, app: Pboot, ctx: AppContext) -> None:
        exc = sys_exc_info()

        for func in app.teardown_request_funcs.get(None, []):
            try:
                await call_hook(func, exc)
            except Exception:  # pragma: no cover
                app.logger.exception("Error in teardown_request function")

        request_tearing_down.send(app, exc=exc)

        for func in app.teardown_appcontext_funcs:
            try:
                await call_hook(func, exc)
            except Exception:  # pragma: no cover
                app.logger.exception("Error in teardown_appcontext function")

        appcontext_tearing_down.send(app, exc=exc)


def sys_exc_info() -> BaseException | None:
    """Return the exception that is currently being handled, if any."""
    import sys

    return sys.exc_info()[1]


def _add_vary(headers: MutableHeaders, value: str) -> None:
    """Add a value to the ``Vary`` header, without duplicating it."""
    existing = headers.get("vary")

    if existing:
        values = {v.strip().lower() for v in existing.split(",")}
        if value.lower() not in values:
            headers["vary"] = f"{existing}, {value}"
        return

    headers["vary"] = value


class _LazyJinjaEnvironment:
    """``jinja_environment`` 的惰性描述符。

    直接写 ``jinja_environment = Environment`` 会在建类时拉起 view（约 40 ms），
    而模板只有真的渲染时才需要。子类照旧可以直接覆盖这个属性。
    """

    __slots__ = ()

    def __get__(self, obj: object, objtype: type | None = None) -> type[t.Any]:
        from ..templating import Environment

        return t.cast("type[t.Any]", Environment)


class PbootCompatMixin:
    """The Flask-style application API.

    This mixin is used by :class:`core.app.Pboot`, which combines it with
    the Pboot (FastAPI) core.

    The attributes and methods of the core class are declared below, so
    that type checkers know they are available.
    """

    if t.TYPE_CHECKING:  # pragma: no cover
        from pboot.kernel.types import ASGIApp

        router: APIRouter
        import_name: str
        state: t.Any
        title: str
        version: str

        def add_middleware(self, middleware: type[t.Any], **kwargs: t.Any) -> None: ...

        def mount(self, path: str, app: ASGIApp, name: str | None = None) -> None: ...

        def url_path_for(self, name: str, /, **path_params: t.Any) -> t.Any: ...

        def add_exception_handler(
            self,
            exc_class_or_status_code: int | type[Exception],
            handler: t.Callable[..., t.Any],
        ) -> None: ...

        def add_route(
            self,
            path: str,
            route: t.Callable[..., t.Any],
            methods: t.Iterable[str] | None = None,
            name: str | None = None,
            include_in_schema: bool = True,
        ) -> None: ...

    #: The class used to create the configuration.
    config_class: t.ClassVar[type[Config]] = Config

    #: The class used to create the JSON provider.
    json_provider_class: t.ClassVar[type[JSONProvider]] = DefaultJSONProvider

    #: The class used to create the session interface.
    session_interface_class: t.ClassVar[type[SessionInterface]] = (
        SecureCookieSessionInterface
    )

    #: The class used to create the test client.
    test_client_class: t.ClassVar[t.Any] = None

    #: The class used to create the CLI runner.
    test_cli_runner_class: t.ClassVar[t.Any] = None

    #: The request class used by the application.
    request_class: t.ClassVar[t.Any] = PbootRequest

    #: The response class used by the application.
    response_class: t.ClassVar[t.Any] = PbootResponse

    #: The Jinja environment class used to render templates.
    jinja_environment: t.ClassVar[t.Any] = _LazyJinjaEnvironment()

    #: The default options passed to the Jinja environment.
    jinja_options: t.ClassVar[dict[str, t.Any]] = {}

    #: Whether the application runs in debug mode.
    debug: bool = False

    #: The session interface of the application.
    session_interface: t.Any = None

    #: The folder with the static files of the application.
    static_folder: str | os.PathLike[str] | None = None

    #: The URL prefix the static files are served from.
    static_url_path: str | None = None

    #: The default configuration of the application.
    default_config: t.ClassVar[dict[str, t.Any]] = {
        "DEBUG": False,
        "TESTING": False,
        "PROPAGATE_EXCEPTIONS": None,
        "SECRET_KEY": None,
        "SECRET_KEY_FALLBACKS": None,
        "PERMANENT_SESSION_LIFETIME": timedelta(days=31),
        "SESSION_COOKIE_NAME": "session",
        "SESSION_COOKIE_DOMAIN": None,
        "SESSION_COOKIE_PATH": "/",
        "SESSION_COOKIE_HTTPONLY": True,
        "SESSION_COOKIE_SECURE": False,
        "SESSION_COOKIE_SAMESITE": None,
        "SESSION_COOKIE_PARTITIONED": False,
        "SESSION_REFRESH_EACH_REQUEST": True,
        "MAX_CONTENT_LENGTH": None,
        "TRAP_BAD_REQUEST_ERRORS": None,
        "TRAP_HTTP_EXCEPTIONS": False,
        "EXPLAIN_TEMPLATE_LOADING": False,
        "PREFERRED_URL_SCHEME": "http",
        "TEMPLATES_AUTO_RELOAD": None,
        "JSON_SORT_KEYS": True,
        "JSON_AS_ASCII": True,
    }

    # -- setup -----------------------------------------------------------

    def _init_compat(
        self,
        template_folder: str | os.PathLike[str] | None = "templates",
        static_folder: str | os.PathLike[str] | None = "static",
        static_url_path: str | None = "/static",
        flask_context: bool = True,
    ) -> None:
        self.app_root_path = self._find_app_root_path()
        self.config = self.make_config()

        if getattr(self, "_debug", False):
            self.config["DEBUG"] = True
        self.json: JSONProvider = self.json_provider_class(t.cast("Pboot", self))
        self.session_interface: SessionInterface = self.session_interface_class()

        self.before_request_funcs: dict[str | None, list[t.Callable[..., t.Any]]] = {}
        self.after_request_funcs: dict[str | None, list[t.Callable[..., t.Any]]] = {}
        self.teardown_request_funcs: dict[str | None, list[t.Callable[..., t.Any]]] = {}
        self.teardown_appcontext_funcs: list[t.Callable[..., t.Any]] = []
        self.template_context_processors: list[t.Callable[[], dict[str, t.Any]]] = []
        self.url_value_preprocessors: dict[
            str | None, list[t.Callable[..., t.Any]]
        ] = {}
        self.url_default_functions: dict[str | None, list[t.Callable[..., t.Any]]] = {}
        self.shell_context_processors: list[t.Callable[[], dict[str, t.Any]]] = []
        self.blueprints: dict[str, Blueprint] = {}
        self.extensions: dict[str, t.Any] = {}
        self.url_build_error_handlers: list[
            t.Callable[[Exception, str, dict[str, t.Any]], str]
        ] = []
        self._error_handlers_by_code: dict[int, t.Callable[..., t.Any]] = {}
        self._jinja_env: Environment | None = None

        # None 表示"不要这个目录"，和 Flask 的语义一致；
        # 默认值由构造参数给出。
        self.template_folder = template_folder
        self.static_folder = static_folder
        self.static_url_path = static_url_path

        self.router.route_class = PbootAPIRoute
        #: 每次请求是否压入 Flask 风格的应用上下文（``core.ctx`` / ``g`` /
        #: 请求代理、before/after 钩子、session）。关掉等于放弃这些能力，
        #: 但省掉每请求约 11 µs 的上下文开销。
        self.flask_context = flask_context
        if flask_context:
            self.add_middleware(PbootContextMiddleware)

        from pboot.cli import AppGroup

        #: The command group of the application, extensions can register
        #: their own commands with ``@app.cli.command()``.
        self.cli = AppGroup()
        self.cli.name = self.name

        self._register_static_route()

    def _find_app_root_path(self) -> str:
        from ..helpers import get_root_path

        try:
            return get_root_path(self.import_name)
        except Exception:  # pragma: no cover
            return os.getcwd()

    def _register_static_route(self) -> None:
        if not self.static_folder or not self.static_url_path:
            return

        folder = os.path.join(self.app_root_path, self.static_folder)

        if not os.path.isdir(folder):
            return

        self.mount(
            self.static_url_path,
            StaticFiles(directory=folder),
            name="static",
        )

    def make_config(self) -> Config:
        """Create the configuration object."""
        return self.config_class(self.app_root_path, dict(self.default_config))

    # -- properties ------------------------------------------------------

    @property
    def name(self) -> str:
        """The name of the application."""
        return self.import_name

    @property
    def secret_key(self) -> str | bytes | None:
        """The secret key used to sign sessions."""
        return self.config["SECRET_KEY"]  # type: ignore[no-any-return]

    @secret_key.setter
    def secret_key(self, value: str | bytes | None) -> None:
        self.config["SECRET_KEY"] = value

    @property
    def permanent_session_lifetime(self) -> timedelta:
        """The lifetime of a permanent session."""
        return self.config["PERMANENT_SESSION_LIFETIME"]  # type: ignore[no-any-return]

    @property
    def logger(self) -> t.Any:
        """The application's logger."""
        from ..logging import create_logger

        if not hasattr(self, "_logger"):
            self._logger = create_logger(t.cast("Pboot", self))
        return self._logger

    @property
    def jinja_env(self) -> Environment:
        """The Jinja environment used to render templates."""
        if self._jinja_env is None:
            self._jinja_env = self.create_jinja_environment()
        return self._jinja_env

    @property
    def jinja_loader(self) -> t.Any:
        """The Jinja loader for the application's template folder."""
        if not self.template_folder:
            return None

        from pboot.view import FileSystemLoader

        folder = os.path.join(self.app_root_path, self.template_folder)

        if not os.path.isdir(folder):
            return None

        return FileSystemLoader(folder)

    def create_jinja_environment(self) -> Environment:
        """Create the Jinja environment used to render templates."""
        from ..globals import g, request, session
        from ..helpers import get_flashed_messages, url_for

        options: dict[str, t.Any] = {
            "loader": self.create_global_jinja_loader(),
            "autoescape": self.select_jinja_autoescape(),
        }
        from ..templating import Environment

        env = Environment(t.cast("Pboot", self), **options)
        env.globals.update(
            url_for=url_for,
            get_flashed_messages=get_flashed_messages,
            config=self.config,
            request=request,
            session=session,
            g=g,
        )
        return env

    def create_global_jinja_loader(self) -> DispatchingJinjaLoader:
        """Create the loader that looks in the app and blueprint folders."""
        from ..templating import DispatchingJinjaLoader

        return DispatchingJinjaLoader(t.cast("Pboot", self))

    def select_jinja_autoescape(self) -> t.Callable[[str | None], bool]:
        """Return the autoescape policy for templates."""

        def default_autoescape(template_name: str | None) -> bool:
            if template_name is None:
                return False
            return template_name.endswith((".html", ".htm", ".xml", ".xhtml"))

        return default_autoescape

    # -- routing ---------------------------------------------------------

    def _require_flask_context(self, feature: str) -> None:
        """`flask_context=False` 的应用不能注册 Flask 风格的入口。"""
        if not getattr(self, "flask_context", True):
            raise RuntimeError(
                f"{feature} needs the Flask request context. Create the "
                "application with Pboot(flask_context=True) to use Flask-style "
                "routes, request hooks and sessions."
            )

    def route(self, rule: str, **options: t.Any) -> t.Callable[[t.Any], t.Any]:
        """Register a Flask-style route.

        The URL rule uses the Flask syntax, for example
        ``/users/<int:user_id>``. The view function receives the path
        parameters as keyword arguments, and may return a string, a dict,
        a tuple or a response object.
        """

        def decorator(f: t.Any) -> t.Any:
            self.add_url_rule(rule, view_func=f, **options)
            return f

        return decorator

    def add_url_rule(
        self,
        rule: str,
        endpoint: str | None = None,
        view_func: t.Callable[..., t.Any] | None = None,
        provide_automatic_options: bool | None = None,
        methods: t.Iterable[str] | None = None,
        **options: t.Any,
    ) -> None:
        """Register a Flask-style URL rule."""
        self._require_flask_context("add_url_rule()")
        if view_func is None:
            raise TypeError("add_url_rule() requires a view_func.")

        if endpoint is None:
            endpoint = getattr(view_func, "__pboot_endpoint__", None) or getattr(
                view_func, "__name__", None
            )

        if endpoint is None:  # pragma: no cover
            raise TypeError("add_url_rule() requires an endpoint name.")

        if methods is None:
            methods = getattr(view_func, "methods", None)

        if methods is None:
            methods = ["GET"]

        method_list = [m.upper() for m in methods]

        if "GET" in method_list and "HEAD" not in method_list:
            method_list.append("HEAD")

        path = translate_rule(rule)
        automatic_options = (
            provide_automatic_options
            if provide_automatic_options is not None
            else getattr(view_func, "provide_automatic_options", None)
        )

        if automatic_options is None:
            automatic_options = self.config.get("PROVIDE_AUTOMATIC_OPTIONS", True)

        if automatic_options and "OPTIONS" not in method_list:
            method_list.append("OPTIONS")

        async def pboot_endpoint(request: PbootRequest) -> Response:
            # 上下文中间件把 PbootRequest 挂在 AppContext 上（不再写进 scope）。
            ctx = _cv_app.get(None)
            pboot_request = (
                ctx.request
                if ctx is not None and ctx.request is not None
                else request.scope.get("pboot_request", request)
            )
            request.scope["pboot_endpoint"] = endpoint
            request.scope["pboot_url_rule"] = rule
            # 标记成 Flask 风格，错误响应会返回 HTML 页面而不是 JSON。
            request.scope["pboot_flask_style"] = True
            rv = await call_view(view_func, pboot_request, **request.path_params)
            return make_response(rv)

        pboot_endpoint.__name__ = endpoint.replace(".", "_")

        self.router.add_api_route(
            path,
            pboot_endpoint,
            methods=method_list,
            response_model=None,
            include_in_schema=options.get("include_in_schema", False),
            name=endpoint,
        )

        route = t.cast("PbootAPIRoute", self.router.routes[-1])
        route.pboot_blueprints = list(options.get("pboot_blueprints", []))
        route.pboot_automatic_options = bool(automatic_options)
        route.pboot_flask_style = True

    def endpoint(self, endpoint: str) -> t.Callable[[t.Any], t.Any]:
        """Decorate a function to set its endpoint name."""

        def decorator(f: t.Any) -> t.Any:
            f.__pboot_endpoint__ = endpoint
            return f

        return decorator

    def url_for(self, endpoint: str, **values: t.Any) -> str:
        """Return the URL for the given endpoint.

        In addition to the PbootApp behaviour, the Flask-style
        ``url_for("static", filename="style.css")`` is supported: mounted
        static folders are served under their mount path.

        The Flask-style ``_external``, ``_anchor``, ``_method`` and
        ``_scheme`` arguments are supported as well.
        """
        from pboot.kernel.routing import NoMatchFound

        from ..helpers import BuildError

        anchor = values.pop("_anchor", None)
        method = values.pop("_method", None)
        scheme = values.pop("_scheme", None)
        external = bool(values.pop("_external", False))

        blueprint = self.blueprints.get(endpoint.split(".")[0])

        if blueprint is not None:
            for func in self.url_default_functions.get(blueprint.name, []):
                values = {**values, **func(endpoint, values)}

        for func in self.url_default_functions.get(None, []):
            values = {**values, **func(endpoint, values)}

        try:
            url = self.url_path_for(endpoint, **values)
        except NoMatchFound:
            static_url = self._static_url_for(endpoint, values)
            if static_url is not None:
                return static_url
            raise BuildError(
                endpoint, values, f"No endpoint named {endpoint!r}."
            ) from None

        result = str(url)

        if method is not None:
            result = _append_query(result, {"_method": str(method)})

        if anchor is not None:
            result = f"{result}#{quote(str(anchor), safe='!#$&()*+,/:;=?@')}"

        if external:
            result = self._external_url(result, scheme)

        return result

    def _external_url(self, path: str, scheme: str | None = None) -> str:
        """Turn a path into an absolute URL, the way Flask does it."""
        from ..ctx import _cv_app

        host: str | None = None
        request_scheme: str | None = None

        ctx = _cv_app.get(None)

        if ctx is not None and ctx.request is not None:
            host = ctx.request.headers.get("host")
            request_scheme = ctx.request.url.scheme

        if not host:
            host = self.config.get("SERVER_NAME") or "localhost"

        if scheme is None:
            scheme = request_scheme or self.config.get("PREFERRED_URL_SCHEME")

        return f"{scheme or 'http'}://{host}{path}"

    def _static_url_for(self, endpoint: str, values: dict[str, t.Any]) -> str | None:
        """Return the URL of a file in a mounted static folder.

        Flask serves static files through a ``/<path:filename>`` rule, so
        ``url_for("static", filename="style.css")`` returns
        ``/static/style.css``. PbootApp mounts static folders as a
        sub-application instead, so the URL is built by hand here.
        """
        from urllib.parse import quote

        from pboot.kernel.routing import Mount

        filename = values.get("filename")
        if not filename:
            return None

        for route in self.router.routes:
            if not isinstance(route, Mount) or route.name != endpoint:
                continue

            path = route.path.rstrip("/")
            name = str(filename).lstrip("/")
            return f"{path}/{quote(name)}"

        if endpoint == "static" and self.static_folder and self.static_url_path:
            # The static folder is not mounted (for example because the
            # directory does not exist yet), but the URL is still known.
            path = self.static_url_path.rstrip("/")
            name = str(filename).lstrip("/")
            return f"{path}/{quote(name)}"

        return None

    def make_response(self, rv: t.Any) -> Response:
        """Convert the return value of a view into a response object."""
        return make_response(rv)

    def redirect(self, location: str, code: int = 302) -> Response:
        """Return a redirect response to the given location."""
        return redirect(location, code)

    # -- request hooks ---------------------------------------------------

    def before_request(self, f: t.Callable[..., t.Any]) -> t.Callable[..., t.Any]:
        self._require_flask_context("before_request()")
        """Register a function to run before each request."""
        self.before_request_funcs.setdefault(None, []).append(f)
        return f

    def after_request(self, f: t.Callable[..., t.Any]) -> t.Callable[..., t.Any]:
        self._require_flask_context("after_request()")
        """Register a function to run after each request."""
        self.after_request_funcs.setdefault(None, []).append(f)
        return f

    def teardown_request(self, f: t.Callable[..., t.Any]) -> t.Callable[..., t.Any]:
        self._require_flask_context("teardown_request()")
        """Register a function to run when a request ends."""
        self.teardown_request_funcs.setdefault(None, []).append(f)
        return f

    def teardown_appcontext(self, f: t.Callable[..., t.Any]) -> t.Callable[..., t.Any]:
        self._require_flask_context("teardown_appcontext()")
        """Register a function to run when the application context ends."""
        self.teardown_appcontext_funcs.append(f)
        return f

    def context_processor(self, f: t.Callable[..., t.Any]) -> t.Callable[..., t.Any]:
        """Register a function that returns a dict of template variables."""
        self.template_context_processors.append(f)
        return f

    def url_value_preprocessor(
        self, f: t.Callable[..., t.Any]
    ) -> t.Callable[..., t.Any]:
        """Register a function to preprocess the URL parameters."""
        self.url_value_preprocessors.setdefault(None, []).append(f)
        return f

    def url_defaults(self, f: t.Callable[..., t.Any]) -> t.Callable[..., t.Any]:
        """Register a function that provides default values for URLs."""
        self.url_default_functions.setdefault(None, []).append(f)
        return f

    def shell_context_processor(
        self, f: t.Callable[..., t.Any]
    ) -> t.Callable[..., t.Any]:
        """Register a function that returns a dict for the shell context."""
        self.shell_context_processors.append(f)
        return f

    # -- error handling --------------------------------------------------

    def errorhandler(
        self, code_or_exception: int | type[Exception]
    ) -> t.Callable[[t.Any], t.Any]:
        """Register an error handler."""

        def decorator(f: t.Any) -> t.Any:
            self.register_error_handler(code_or_exception, f)
            return f

        return decorator

    def register_error_handler(
        self, code_or_exception: int | type[Exception], f: t.Callable[..., t.Any]
    ) -> None:
        """Register an error handler for a status code or exception class."""

        async def handler(request: PbootRequest, exc: Exception) -> Response:
            rv = await call_hook(f, exc)
            return make_response(rv)

        if isinstance(code_or_exception, int):
            self._error_handlers_by_code[code_or_exception] = f
            self.add_exception_handler(code_or_exception, handler)
        else:
            self.add_exception_handler(code_or_exception, handler)

    def handle_http_exception(self, e: HTTPException) -> Response:
        """Handle an HTTP exception."""
        handler = self._error_handlers_by_code.get(e.status_code)

        if handler is not None:
            return make_response(call_hook(handler, e))

        raise e

    def handle_user_exception(self, e: Exception) -> Response:
        """Handle an exception raised by user code."""
        raise e

    def handle_exception(self, e: Exception) -> Response:
        """Handle an unhandled exception.

        The error is logged and re-raised, so that the server can turn it
        into a 500 response.
        """
        self.log_exception(e)
        raise e

    def log_exception(self, e: Exception) -> None:
        """Log an unhandled exception."""
        from ..ctx import _cv_app

        ctx = _cv_app.get(None)

        if ctx is not None and ctx.request is not None:
            self.logger.exception(
                "Exception on %s [%s]", ctx.request.path, ctx.request.method
            )
        else:
            self.logger.exception("Unhandled exception")

    # -- templates -------------------------------------------------------

    def add_template_filter(
        self, name: str | None = None
    ) -> t.Callable[[t.Any], t.Any]:
        """Register a template filter.

        Alias of :meth:`template_filter`.
        """
        return self.template_filter(name)

    def add_template_test(self, name: str | None = None) -> t.Callable[[t.Any], t.Any]:
        """Register a template test.

        Alias of :meth:`template_test`.
        """
        return self.template_test(name)

    def add_template_global(
        self, name: str | None = None
    ) -> t.Callable[[t.Any], t.Any]:
        """Register a template global.

        Alias of :meth:`template_global`.
        """
        return self.template_global(name)

    def query(self, rule: str, **options: t.Any) -> t.Callable[[t.Any], t.Any]:
        """Register a route for the ``QUERY`` method."""
        options.setdefault("methods", ["QUERY"])
        return self.route(rule, **options)

    def template_filter(self, name: str | None = None) -> t.Callable[[t.Any], t.Any]:
        """Register a template filter."""

        def decorator(f: t.Any) -> t.Any:
            self.jinja_env.filters[name or f.__name__] = f
            return f

        return decorator

    def template_test(self, name: str | None = None) -> t.Callable[[t.Any], t.Any]:
        """Register a template test."""

        def decorator(f: t.Any) -> t.Any:
            self.jinja_env.tests[name or f.__name__] = f
            return f

        return decorator

    def template_global(self, name: str | None = None) -> t.Callable[[t.Any], t.Any]:
        """Register a template global."""

        def decorator(f: t.Any) -> t.Any:
            self.jinja_env.globals[name or f.__name__] = f
            return f

        return decorator

    def update_template_context(self, context: dict[str, t.Any]) -> dict[str, t.Any]:
        """Add the registered context processors to a template context."""
        names: dict[str, t.Any] = {}
        ctx = _cv_app.get(None)

        if ctx is not None:
            names["g"] = ctx.g
            if ctx.has_request:
                names["request"] = ctx.request

        for processor in self.template_context_processors:
            names.update(processor())

        names.update(context)
        return names

    @property
    def has_static_folder(self) -> bool:
        """Whether the application has a static folder."""
        return bool(self.static_folder)

    def get_send_file_max_age(self, filename: str | None) -> int | None:
        """The cache lifetime of a static file, in seconds."""
        if filename is None or not self.static_folder:
            return None

        path = os.path.join(self.app_root_path, self.static_folder, filename)

        if not os.path.isfile(path):
            return None

        return int(self.config.get("SEND_FILE_MAX_AGE_DEFAULT", 43200))

    def auto_find_instance_path(self) -> str:
        """Find the instance folder, next to the package of the application."""
        prefix = os.path.dirname(os.path.abspath(self.app_root_path))
        return os.path.join(prefix, "instance")

    @property
    def testing(self) -> bool:
        """Whether the application is in testing mode."""
        return bool(self.config.get("TESTING", False))

    @property
    def asgi_app(self) -> t.Any:
        """The ASGI application object."""
        return self

    def should_ignore_error(self, error: Exception) -> bool:
        """Whether the given error should not be handled."""
        return isinstance(error, HTTPException)

    def async_to_sync(self, func: t.Callable[..., t.Any]) -> t.Callable[..., t.Any]:
        """Return a callable that runs the function, awaiting it if needed.

        Alias of :meth:`ensure_sync`.
        """
        return self.ensure_sync(func)

    @property
    def instance_path(self) -> str:
        """The path to the instance folder."""
        if not hasattr(self, "_instance_path"):
            self._instance_path = self.auto_find_instance_path()
        return self._instance_path

    def open_resource(
        self, resource: str, mode: str = "rb", encoding: str | None = None
    ) -> t.IO[t.Any]:
        """Open a file from the application's folder.

        :param resource: The relative path of the file.
        :param mode: The mode to open the file in.
        :param encoding: The encoding, for text mode.
        """
        path = os.path.join(self.app_root_path, resource)

        if "b" in mode:
            return open(path, mode)

        return open(path, mode, encoding=encoding)

    def open_instance_resource(
        self, resource: str, mode: str = "rb", encoding: str | None = None
    ) -> t.IO[t.Any]:
        """Open a file from the instance folder."""
        path = os.path.join(self.instance_path, resource)

        if "b" in mode:
            return open(path, mode)

        return open(path, mode, encoding=encoding)

    def send_static_file(self, filename: str) -> Response:
        """Send a file from the static folder."""
        if not self.static_folder:
            raise RuntimeError("No static folder is configured.")

        from pboot.kernel.responses import FileResponse

        path = os.path.join(self.app_root_path, self.static_folder, filename)
        return FileResponse(path)

    def make_shell_context(self) -> dict[str, t.Any]:
        """Return the context for the interactive shell."""
        context: dict[str, t.Any] = {"app": self}

        for processor in self.shell_context_processors:
            context.update(processor())

        return context

    # -- blueprints ------------------------------------------------------

    def register_blueprint(
        self, blueprint: Blueprint | APIRouter, **options: t.Any
    ) -> None:
        """Register a blueprint on the application.

        A FastAPI-style :class:`~core.routing.APIRouter` is accepted as
        well, and is then included with :meth:`include_router`.
        """
        if isinstance(blueprint, APIRouter):
            # The prefix of an APIRouter is already part of its routes.
            prefix = options.pop("url_prefix", None) or ""
            t.cast("Pboot", self).include_router(blueprint, prefix=prefix, **options)
            return

        blueprint.register(t.cast("Pboot", self), options)

    def iter_blueprints(self) -> t.ValuesView[Blueprint]:
        """Return the registered blueprints."""
        return self.blueprints.values()

    # -- contexts --------------------------------------------------------

    def app_context(self) -> AppContext:
        """Create an application context.

        Use it with a ``with`` statement to make the application context
        available.
        """
        return AppContext(t.cast("Pboot", self))

    def request_context(
        self, path: str = "/", method: str = "GET", **kwargs: t.Any
    ) -> AppContext:
        """Create a request context.

        Alias of :meth:`test_request_context`.
        """
        return self.test_request_context(path, method, **kwargs)

    def test_request_context(
        self, path: str = "/", method: str = "GET", **kwargs: t.Any
    ) -> AppContext:
        """Create a request context for testing."""
        scope = self._build_scope(path, method, **kwargs)
        request = PbootRequest(scope)
        return AppContext(t.cast("Pboot", self), request)

    def _build_scope(
        self, path: str = "/", method: str = "GET", **kwargs: t.Any
    ) -> Scope:
        if "?" in path:
            path, _, query = path.partition("?")
            kwargs.setdefault("query_string", query)

        headers = [
            (key.lower().encode(), value.encode())
            for key, value in (kwargs.pop("headers", None) or {}).items()
        ]

        if "json" in kwargs:
            import json as _json

            body = _json.dumps(kwargs.pop("json")).encode()
            headers.append((b"content-type", b"application/json"))
            headers.append((b"content-length", str(len(body)).encode()))
        elif "data" in kwargs:
            data = kwargs.pop("data")
            body = data.encode() if isinstance(data, str) else data
            headers.append((b"content-length", str(len(body)).encode()))
        else:
            body = b""

        if "query_string" in kwargs:
            query_string = kwargs.pop("query_string")
            if isinstance(query_string, str):
                query_string = query_string.encode()
            elif isinstance(query_string, Mapping):
                # 传 dict 时按 HTTP 口径编码：值为 None 的键直接丢掉（不是写成 "None"），
                # 值为列表的展开成重复键，和 Werkzeug 的 EnvironBuilder 一致。
                pairs: list[tuple[str, str]] = []

                for key, value in query_string.items():
                    if value is None:
                        continue

                    if isinstance(value, (list, tuple)):
                        pairs.extend((key, str(item)) for item in value)
                    else:
                        pairs.append((key, str(value)))

                query_string = urlencode(pairs).encode()
            elif isinstance(query_string, (list, tuple)):
                pairs = [
                    (key, str(value))
                    for key, value in query_string
                    if value is not None
                ]
                query_string = urlencode(pairs).encode()
        else:
            query_string = b""

        scope: Scope = {
            "type": "http",
            "asgi": {"version": "3.0", "spec_version": "2.3"},
            "http_version": "1.1",
            "method": method.upper(),
            "scheme": kwargs.pop("scheme", "http"),
            "path": path,
            "raw_path": path.encode(),
            "query_string": query_string,
            "root_path": "",
            "headers": headers,
            "client": ("127.0.0.1", 50000),
            "server": ("localhost", 80),
            "app": self,
        }
        scope.update(kwargs)
        scope["_body"] = body
        return scope

    # -- testing ---------------------------------------------------------

    def test_client(self, **kwargs: t.Any) -> t.Any:
        """Create a test client for the application."""
        from ..testing import PbootClient

        client_class = self.test_client_class or PbootClient
        return client_class(t.cast("Pboot", self), **kwargs)

    def test_cli_runner(self, **kwargs: t.Any) -> t.Any:
        """Create a CLI runner for testing the command line interface."""
        from ..testing import PbootCliRunner

        runner_class = self.test_cli_runner_class or PbootCliRunner
        return runner_class(t.cast("Pboot", self), **kwargs)

    # -- running ---------------------------------------------------------

    def run(
        self,
        host: str = "127.0.0.1",
        port: int = 8000,
        debug: bool | None = None,
        reload: bool = False,
        workers: int | None = None,
        **kwargs: t.Any,
    ) -> None:
        """Run the application with an ASGI server.

        This requires the ``standard`` extra to be installed.
        """
        try:
            import uvicorn
        except ImportError:  # pragma: no cover
            raise RuntimeError(
                'The "uvicorn" package is required to run the application.'
                ' Install it with "pip install pboot[standard]".'
            ) from None

        if debug is None:
            debug = self.config.get("DEBUG", False)

        if debug:
            self.debug = True

        # uvicorn 接受 ASGI 应用对象, 这里补一个转换以便类型检查通过。
        uvicorn.run(
            t.cast("t.Any", self),
            host=host,
            port=port,
            reload=reload,
            workers=workers,
            **kwargs,
        )

    def ensure_sync(self, func: t.Callable[..., t.Any]) -> t.Callable[..., t.Any]:
        """Return a callable that runs the function, awaiting it if needed."""
        if inspect.iscoroutinefunction(func):
            return func

        async def wrapper(*args: t.Any, **kwargs: t.Any) -> t.Any:
            from pboot.kernel.concurrency import run_in_threadpool

            return await run_in_threadpool(func, *args, **kwargs)

        return wrapper
