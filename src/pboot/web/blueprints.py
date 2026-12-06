"""Blueprints.

A blueprint is a reusable group of routes and handlers that can be
registered on an application.
"""

from __future__ import annotations

import os
import typing as t

from pboot.kernel.exceptions import HTTPException
from pboot.kernel.responses import Response

from .routing import APIRoute, APIRouter

if t.TYPE_CHECKING:  # pragma: no cover
    from .app import Pboot


def _route_class() -> type[t.Any]:
    """The route class used for the FastAPI style routes of a blueprint.

    It is imported lazily, because :mod:`core._internal.flask_compat` imports this module.
    """
    try:
        from pboot.web._internal.flask_compat import PbootAPIRoute
    except ImportError:  # pragma: no cover - during a circular import
        return APIRoute

    return PbootAPIRoute


class BlueprintSetupState:
    """The state of a blueprint while it is being registered."""

    def __init__(
        self, blueprint: Blueprint, app: Pboot, options: dict[str, t.Any]
    ) -> None:
        self.blueprint = blueprint
        self.app = app
        self.options = options
        self.url_prefix = options.get("url_prefix", self.blueprint.url_prefix)
        self.name_prefix = options.get("name_prefix", "")
        self.blueprint_name = f"{self.name_prefix}{blueprint.name}"
        self.chain: list[str] = list(options.get("pboot_chain", []))

    def add_url_rule(
        self,
        rule: str,
        endpoint: str | None = None,
        view_func: t.Callable[..., t.Any] | None = None,
        **options: t.Any,
    ) -> None:
        """Register a URL rule on the application."""
        if self.url_prefix:
            rule = "/".join((self.url_prefix.rstrip("/"), rule.lstrip("/")))

        if endpoint is None:
            endpoint = getattr(view_func, "__name__", "view")

        full_endpoint = f"{self.blueprint_name}.{endpoint}"

        options.setdefault("pboot_blueprints", [*self.chain])

        self.app.add_url_rule(rule, full_endpoint, view_func, **options)


class Blueprint:
    """A collection of routes and handlers that can be registered on an
    application.

    .. code-block:: python

        from pboot import Blueprint

        bp = Blueprint("api", __name__)

        @bp.get("/ping")
        async def ping():
            return {"msg": "pong"}
    """

    #: The folder with the static files of the blueprint.
    static_folder: str | os.PathLike[str] | None = None

    #: The URL prefix the static files are served from. It is derived from
    #: the static folder when it is not configured.
    _static_url_path: str | None = None

    def __init__(
        self,
        name: str,
        import_name: str,
        static_folder: str | os.PathLike[str] | None = None,
        static_url_path: str | None = None,
        template_folder: str | os.PathLike[str] | None = None,
        url_prefix: str | None = None,
        root_path: str | None = None,
    ) -> None:
        self.name = name
        self.import_name = import_name
        self.static_folder = static_folder
        self._static_url_path = (
            static_url_path.rstrip("/") if static_url_path is not None else None
        )
        self.template_folder = template_folder
        self.url_prefix = url_prefix
        self.root_path = root_path

        self.deferred_functions: list[
            tuple[t.Callable[[BlueprintSetupState], None], dict[str, t.Any]]
        ] = []

        #: The router used for the FastAPI style routes of this blueprint.
        #:
        #: It uses the same route class as the application, so that the
        #: ``before_request`` / ``after_request`` hooks also run for
        #: FastAPI style routes.
        self.router = APIRouter(route_class=_route_class())

        self.before_request_funcs: list[t.Callable[..., t.Any]] = []
        self.after_request_funcs: list[t.Callable[..., t.Any]] = []
        self.teardown_request_funcs: list[t.Callable[..., t.Any]] = []
        self.teardown_appcontext_funcs: list[t.Callable[..., t.Any]] = []
        self.template_context_processors: list[t.Callable[[], dict[str, t.Any]]] = []
        self.url_value_preprocessors: list[t.Callable[..., t.Any]] = []
        self.url_defaults_funcs: list[t.Callable[..., t.Any]] = []
        self.error_handlers: dict[int | type[Exception], t.Callable[..., t.Any]] = {}

        self.app_template_context_processors: list[
            t.Callable[[], dict[str, t.Any]]
        ] = []
        self.app_url_value_preprocessors: list[t.Callable[..., t.Any]] = []
        self.app_url_defaults_funcs: list[t.Callable[..., t.Any]] = []
        self.app_error_handlers: dict[
            int | type[Exception], t.Callable[..., t.Any]
        ] = {}

        self._registered_apps: set[int] = set()
        self._nested_blueprints: list[tuple[Blueprint, dict[str, t.Any]]] = []

    # -- registration ----------------------------------------------------

    def route(self, rule: str, **options: t.Any) -> t.Callable[[t.Any], t.Any]:
        """Register a route on the blueprint."""

        def decorator(f: t.Any) -> t.Any:
            endpoint = options.pop("endpoint", None)
            self.add_url_rule(rule, endpoint, f, **options)
            return f

        return decorator

    def add_url_rule(
        self,
        rule: str,
        endpoint: str | None = None,
        view_func: t.Callable[..., t.Any] | None = None,
        **options: t.Any,
    ) -> None:
        """Record a URL rule to register on the application."""
        if view_func is None:
            raise TypeError("add_url_rule() requires a view_func.")

        def setup(state: BlueprintSetupState) -> None:
            state.add_url_rule(rule, endpoint, view_func, **options)

        self.record(setup)

    def _method_route(self, method: str, path: str, **kwargs: t.Any) -> t.Any:
        """Register a route for the given method.

        Paths that use the Flask syntax are registered as Flask style
        routes, paths that use the FastAPI syntax are registered as API
        routes on the blueprint's router.
        """

        def decorator(f: t.Any) -> t.Any:
            if "<" in path:
                self.add_url_rule(path, view_func=f, methods=[method], **kwargs)
            else:
                getattr(self.router, method.lower())(path, **kwargs)(f)
            return f

        return decorator

    def get(self, path: str, **kwargs: t.Any) -> t.Any:
        """Register a ``GET`` route."""
        return self._method_route("GET", path, **kwargs)

    def post(self, path: str, **kwargs: t.Any) -> t.Any:
        """Register a ``POST`` route."""
        return self._method_route("POST", path, **kwargs)

    def put(self, path: str, **kwargs: t.Any) -> t.Any:
        """Register a ``PUT`` route."""
        return self._method_route("PUT", path, **kwargs)

    def delete(self, path: str, **kwargs: t.Any) -> t.Any:
        """Register a ``DELETE`` route."""
        return self._method_route("DELETE", path, **kwargs)

    def patch(self, path: str, **kwargs: t.Any) -> t.Any:
        """Register a ``PATCH`` route."""
        return self._method_route("PATCH", path, **kwargs)

    def head(self, path: str, **kwargs: t.Any) -> t.Any:
        """Register a ``HEAD`` route."""
        return self._method_route("HEAD", path, **kwargs)

    def options(self, path: str, **kwargs: t.Any) -> t.Any:
        """Register an ``OPTIONS`` route."""
        return self._method_route("OPTIONS", path, **kwargs)

    def trace(self, path: str, **kwargs: t.Any) -> t.Any:
        """Register a ``TRACE`` route."""
        return self._method_route("TRACE", path, **kwargs)

    def query(self, path: str, **kwargs: t.Any) -> t.Any:
        """Register a ``QUERY`` route."""
        return self._method_route("QUERY", path, **kwargs)

    def record(
        self, func: t.Callable[[BlueprintSetupState], None]
    ) -> t.Callable[[BlueprintSetupState], None]:
        """Record a function to run when the blueprint is registered."""
        self.deferred_functions.append((func, {}))
        return func

    def record_once(
        self, func: t.Callable[[BlueprintSetupState], None]
    ) -> t.Callable[[BlueprintSetupState], None]:
        """Record a function to run once when the blueprint is registered."""
        return self.record(func)

    # -- hooks -----------------------------------------------------------

    def before_request(self, f: t.Callable[..., t.Any]) -> t.Callable[..., t.Any]:
        """Register a function to run before requests to this blueprint."""
        self.before_request_funcs.append(f)
        return f

    def after_request(self, f: t.Callable[..., t.Any]) -> t.Callable[..., t.Any]:
        """Register a function to run after requests to this blueprint."""
        self.after_request_funcs.append(f)
        return f

    def teardown_request(self, f: t.Callable[..., t.Any]) -> t.Callable[..., t.Any]:
        """Register a function to run when a request to this blueprint ends."""
        self.teardown_request_funcs.append(f)
        return f

    def teardown_appcontext(self, f: t.Callable[..., t.Any]) -> t.Callable[..., t.Any]:
        """Register a function to run when the app context ends."""
        self.teardown_appcontext_funcs.append(f)
        return f

    def context_processor(self, f: t.Callable[..., t.Any]) -> t.Callable[..., t.Any]:
        """Register a template context processor."""
        self.template_context_processors.append(f)
        return f

    def url_value_preprocessor(
        self, f: t.Callable[..., t.Any]
    ) -> t.Callable[..., t.Any]:
        """Register a URL value preprocessor."""
        self.url_value_preprocessors.append(f)
        return f

    def url_defaults(self, f: t.Callable[..., t.Any]) -> t.Callable[..., t.Any]:
        """Register a URL defaults provider."""
        self.url_defaults_funcs.append(f)
        return f

    def errorhandler(
        self, code_or_exception: int | type[Exception]
    ) -> t.Callable[[t.Any], t.Any]:
        """Register an error handler for this blueprint."""

        def decorator(f: t.Any) -> t.Any:
            self.error_handlers[code_or_exception] = f
            return f

        return decorator

    def register_error_handler(
        self, code_or_exception: int | type[Exception], f: t.Callable[..., t.Any]
    ) -> None:
        """Register an error handler for this blueprint."""
        self.error_handlers[code_or_exception] = f

    def endpoint(self, endpoint: str) -> t.Callable[[t.Any], t.Any]:
        """Decorate a function to set its endpoint name."""

        def decorator(f: t.Any) -> t.Any:
            f.__pboot_endpoint__ = endpoint
            return f

        return decorator

    def add_app_template_filter(
        self, name: str | None = None
    ) -> t.Callable[[t.Any], t.Any]:
        """Register an app-wide template filter."""
        return self.app_template_filter(name)

    def add_app_template_test(
        self, name: str | None = None
    ) -> t.Callable[[t.Any], t.Any]:
        """Register an app-wide template test."""
        return self.app_template_test(name)

    def add_app_template_global(
        self, name: str | None = None
    ) -> t.Callable[[t.Any], t.Any]:
        """Register an app-wide template global."""
        return self.app_template_global(name)

    def make_setup_state(
        self, app: Pboot, options: dict[str, t.Any]
    ) -> BlueprintSetupState:
        """Create the setup state used while registering the blueprint."""
        return BlueprintSetupState(self, app, options)

    @property
    def has_static_folder(self) -> bool:
        """Whether the blueprint has a static folder."""
        return bool(self.static_folder)

    @property
    def static_url_path(self) -> str | None:
        """The URL prefix the static files are served from.

        When it is not configured, it is derived from the name of the
        static folder, the same way Flask does it.
        """
        if self._static_url_path is not None:
            return self._static_url_path

        if self.static_folder is not None:
            basename = os.path.basename(os.fspath(self.static_folder))
            return f"/{basename}".rstrip("/")

        return None

    @static_url_path.setter
    def static_url_path(self, value: str | None) -> None:
        if value is not None:
            value = value.rstrip("/")

        self._static_url_path = value

    def get_send_file_max_age(self, filename: str | None) -> int | None:
        """The cache lifetime of a static file, in seconds."""
        if filename is None or not self.static_folder:
            return None

        path = os.path.join(self.root_path or "", self.static_folder, filename)

        if not os.path.isfile(path):
            return None

        return 43200

    def open_resource(
        self, resource: str, mode: str = "rb", encoding: str | None = None
    ) -> t.IO[t.Any]:
        """Open a file from the blueprint's folder."""
        path = os.path.join(self.root_path or "", resource)

        if "b" in mode:
            return open(path, mode)

        return open(path, mode, encoding=encoding)

    def send_static_file(self, filename: str) -> Response:
        """Send a file from the blueprint's static folder.

        The filename comes from the URL, so it is not allowed to point
        outside the static folder.
        """
        from pboot.kernel.responses import FileResponse

        if not self.static_folder:
            raise RuntimeError("No static folder is configured.")

        from .helpers import safe_join

        folder = os.path.join(self.root_path or "", self.static_folder)
        path = safe_join(folder, filename)

        if not os.path.isfile(path):
            raise HTTPException(status_code=404, detail="Not Found")

        return FileResponse(path)

    # -- app wide hooks --------------------------------------------------

    def before_app_request(self, f: t.Callable[..., t.Any]) -> t.Callable[..., t.Any]:
        """Register a function to run before every request."""
        self.record(
            lambda state: state.app.before_request_funcs.setdefault(None, []).append(f)
        )
        return f

    def after_app_request(self, f: t.Callable[..., t.Any]) -> t.Callable[..., t.Any]:
        """Register a function to run after every request."""
        self.record(
            lambda state: state.app.after_request_funcs.setdefault(None, []).append(f)
        )
        return f

    def teardown_app_request(self, f: t.Callable[..., t.Any]) -> t.Callable[..., t.Any]:
        """Register a function to run when every request ends."""
        self.record(
            lambda state: state.app.teardown_request_funcs.setdefault(None, []).append(
                f
            )
        )
        return f

    def app_context_processor(
        self, f: t.Callable[..., t.Any]
    ) -> t.Callable[..., t.Any]:
        """Register an app-wide template context processor."""
        self.record(lambda state: state.app.template_context_processors.append(f))
        return f

    def app_url_value_preprocessor(
        self, f: t.Callable[..., t.Any]
    ) -> t.Callable[..., t.Any]:
        """Register an app-wide URL value preprocessor."""
        self.record(
            lambda state: state.app.url_value_preprocessors.setdefault(None, []).append(
                f
            )
        )
        return f

    def app_url_defaults(self, f: t.Callable[..., t.Any]) -> t.Callable[..., t.Any]:
        """Register an app-wide URL defaults provider."""
        self.record(
            lambda state: state.app.url_default_functions.setdefault(None, []).append(f)
        )
        return f

    def app_errorhandler(
        self, code_or_exception: int | type[Exception]
    ) -> t.Callable[[t.Any], t.Any]:
        """Register an app-wide error handler."""

        def decorator(f: t.Any) -> t.Any:
            self.record(
                lambda state: state.app.register_error_handler(code_or_exception, f)
            )
            return f

        return decorator

    # -- templates -------------------------------------------------------

    def app_template_filter(
        self, name: str | None = None
    ) -> t.Callable[[t.Any], t.Any]:
        """Register an app-wide template filter."""

        def decorator(f: t.Any) -> t.Any:
            self.record(lambda state: state.app.template_filter(name)(f))
            return f

        return decorator

    def app_template_test(self, name: str | None = None) -> t.Callable[[t.Any], t.Any]:
        """Register an app-wide template test."""

        def decorator(f: t.Any) -> t.Any:
            self.record(lambda state: state.app.template_test(name)(f))
            return f

        return decorator

    def app_template_global(
        self, name: str | None = None
    ) -> t.Callable[[t.Any], t.Any]:
        """Register an app-wide template global."""

        def decorator(f: t.Any) -> t.Any:
            self.record(lambda state: state.app.template_global(name)(f))
            return f

        return decorator

    @property
    def jinja_loader(self) -> t.Any:
        """The Jinja loader for the blueprint's template folder."""
        if not self.template_folder:
            return None

        from pboot.view import FileSystemLoader

        folder = os.path.join(self.root_path or "", self.template_folder)

        if not os.path.isdir(folder):
            return None

        return FileSystemLoader(folder)

    # -- registration on the app -----------------------------------------

    def register(self, app: Pboot, options: dict[str, t.Any]) -> None:
        """Register the blueprint on the application."""
        name_prefix = options.get("name_prefix", "")
        full_name = f"{name_prefix}{self.name}"

        # 蓝图的 FastAPI 风格路由要用应用自己的路由类，
        # 否则 before_request / after_request 钩子不会执行。
        route_class = getattr(app.router, "route_class", None)
        if route_class is not None:
            self.router.route_class = route_class

        if "url_prefix" in options:
            self.url_prefix = options["url_prefix"]

        chain = [*options.get("pboot_chain", []), full_name]

        state = BlueprintSetupState(self, app, {**options, "pboot_chain": chain})

        for func, _options in self.deferred_functions:
            func(state)

        if self.has_static_folder:
            # Flask 会把蓝图的静态目录挂到 {url_prefix}/{static_url_path}/<filename>，
            # 端点名是 "蓝图名.static"。
            static_url_path = self.static_url_path or "/static"
            state.add_url_rule(
                f"{static_url_path}/<path:filename>",
                endpoint="static",
                view_func=self.send_static_file,
            )

        app.before_request_funcs.setdefault(full_name, []).extend(
            self.before_request_funcs
        )
        app.after_request_funcs.setdefault(full_name, []).extend(
            self.after_request_funcs
        )
        app.teardown_request_funcs.setdefault(full_name, []).extend(
            self.teardown_request_funcs
        )
        app.teardown_appcontext_funcs.extend(self.teardown_appcontext_funcs)
        app.template_context_processors.extend(self.template_context_processors)
        app.url_value_preprocessors.setdefault(full_name, []).extend(
            self.url_value_preprocessors
        )
        app.url_default_functions.setdefault(full_name, []).extend(
            self.url_defaults_funcs
        )

        for code_or_exception, f in self.error_handlers.items():
            app.register_error_handler(code_or_exception, f)

        if self.router.routes:
            # 端点名与 Flask 保持一致, 形如 "蓝图名.视图名"。
            if not hasattr(self, "_original_route_names"):
                self._original_route_names = {
                    id(route): t.cast("t.Any", route).name
                    for route in self.router.routes
                }

            for route in self.router.routes:
                named = t.cast("t.Any", route)
                original = self._original_route_names.get(id(route), named.name)
                named.name = f"{full_name}.{original}"
                # 标记所属蓝图，蓝图自己的钩子才会生效
                named.pboot_blueprints = [full_name]

            app.include_router(self.router, prefix=self.url_prefix or "")

        app.blueprints[full_name] = self
        self._registered_apps.add(id(app))

        # Register nested blueprints.
        for blueprint, blueprint_options in self._nested_blueprints:
            child_options = dict(blueprint_options)
            child_options.setdefault("name_prefix", f"{full_name}.")
            child_options["pboot_chain"] = chain

            url_prefix = child_options.get("url_prefix") or blueprint.url_prefix

            if self.url_prefix and url_prefix:
                url_prefix = "/".join(
                    (self.url_prefix.rstrip("/"), url_prefix.lstrip("/"))
                )

            if url_prefix:
                child_options["url_prefix"] = url_prefix

            blueprint.register(app, child_options)

    def register_blueprint(self, blueprint: Blueprint, **options: t.Any) -> None:
        """Register a nested blueprint."""
        self._nested_blueprints.append((blueprint, dict(options)))


__all__ = ["Blueprint", "BlueprintSetupState"]
