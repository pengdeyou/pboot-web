"""Template rendering.

Pboot provides ``Jinja2Templates`` as well as the ``render_template``
helpers, which use the application's template environment.

The engine is :mod:`pboot.view`, pboot's own template engine. The
``Jinja2Templates`` name is kept for API stability; it is a thin layer over
:mod:`pboot.view`, so the framework carries no external template
dependency.
"""

from __future__ import annotations

import typing as t
from collections.abc import Callable, Mapping, Sequence
from os import PathLike

from pboot.view import (
    BaseLoader,
    FileSystemLoader,
    Template,
    TemplateNotFound,
    pass_context,
    select_autoescape,
)
from pboot.view import Environment as BaseEnvironment
from pboot.kernel.background import BackgroundTask
from pboot.kernel.datastructures import URL
from pboot.kernel.requests import Request
from pboot.kernel.responses import HTMLResponse
from pboot.kernel.types import Receive, Scope, Send

from ..globals import current_app
from ..helpers import stream_with_context as stream_with_context
from ..signals import before_render_template, template_rendered

if t.TYPE_CHECKING:  # pragma: no cover
    from ..app import Pboot


class _TemplateResponse(HTMLResponse):
    """``HTMLResponse`` that remembers which template and context drew it."""

    def __init__(
        self,
        template: Template,
        context: dict[str, t.Any],
        status_code: int = 200,
        headers: Mapping[str, str] | None = None,
        media_type: str | None = None,
        background: BackgroundTask | None = None,
    ) -> None:
        self.template = template
        self.context = context
        content = template.render(context)
        super().__init__(content, status_code, headers, media_type, background)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        request = self.context.get("request", {})
        extensions = request.get("extensions", {})
        if "http.response.debug" in extensions:  # pragma: no branch
            await send(
                {
                    "type": "http.response.debug",
                    "info": {"template": self.template, "context": self.context},
                }
            )
        await super().__call__(scope, receive, send)


class Jinja2Templates:
    """Template renderer over :mod:`view` (vendored from PbootApp).

    Example::

        templates = Jinja2Templates(directory="templates")

        async def homepage(request: Request) -> Response:
            return templates.TemplateResponse(request, "index.html")
    """

    def __init__(
        self,
        directory: str | PathLike[str] | Sequence[str | PathLike[str]] | None = None,
        *,
        context_processors: list[Callable[[Request], dict[str, t.Any]]] | None = None,
        env: BaseEnvironment | None = None,
    ) -> None:
        assert bool(directory) ^ bool(env), (
            "either 'directory' or 'env' arguments must be passed"
        )
        self.context_processors = context_processors or []
        if directory is not None:
            loader = FileSystemLoader(directory)
            self.env = BaseEnvironment(loader=loader, autoescape=select_autoescape())
        elif env is not None:  # pragma: no branch
            self.env = env

        self._setup_env_defaults(self.env)

    def _setup_env_defaults(self, env: BaseEnvironment) -> None:
        @pass_context
        def url_for(
            context: dict[str, t.Any],
            name: str,
            /,
            **path_params: t.Any,
        ) -> URL:
            request: Request = context["request"]
            return request.url_for(name, **path_params)

        env.globals.setdefault("url_for", url_for)

    def get_template(self, name: str) -> Template:
        return self.env.get_template(name)

    def TemplateResponse(
        self,
        request: Request,
        name: str,
        context: dict[str, t.Any] | None = None,
        status_code: int = 200,
        headers: Mapping[str, str] | None = None,
        media_type: str | None = None,
        background: BackgroundTask | None = None,
    ) -> _TemplateResponse:
        """Render a template and return an HTML response."""
        context = context or {}

        context.setdefault("request", request)
        for context_processor in self.context_processors:
            context.update(context_processor(request))

        template = self.get_template(name)
        return _TemplateResponse(
            template,
            context,
            status_code=status_code,
            headers=headers,
            media_type=media_type,
            background=background,
        )


class Environment(BaseEnvironment):
    """Works like a regular Jinja environment, but knows about the
    application's blueprint template folders.
    """

    def __init__(self, app: Pboot, **options: t.Any) -> None:
        if "loader" not in options:
            options["loader"] = app.create_global_jinja_loader()
        BaseEnvironment.__init__(self, **options)
        self.app = app


class DispatchingJinjaLoader(BaseLoader):
    """A loader that looks for templates in the application and all the
    blueprint folders.
    """

    def __init__(self, app: Pboot) -> None:
        self.app = app

    def get_source(
        self, environment: BaseEnvironment, template: str
    ) -> tuple[str, str | None, t.Callable[[], bool] | None]:
        if self.app.config.get("EXPLAIN_TEMPLATE_LOADING"):
            return self._get_source_explained(environment, template)

        return self._get_source_fast(environment, template)

    def _get_source_fast(
        self, environment: BaseEnvironment, template: str
    ) -> tuple[str, str | None, t.Callable[[], bool] | None]:
        for _srcobj, loader in self._iter_loaders(template):
            try:
                return loader.get_source(environment, template)
            except TemplateNotFound:
                continue
        raise TemplateNotFound(template)

    def _get_source_explained(
        self, environment: BaseEnvironment, template: str
    ) -> tuple[str, str | None, t.Callable[[], bool] | None]:
        from ..debughelpers import explain_template_loading_attempts

        attempts: list[t.Any] = []
        found: tuple[str, str | None, t.Callable[[], bool] | None] | None = None

        for srcobj, loader in self._iter_loaders(template):
            try:
                rv = loader.get_source(environment, template)
            except TemplateNotFound:
                rv = None

            attempts.append((srcobj, loader, rv))

            if found is None and rv is not None:
                found = rv

        explain_template_loading_attempts(self.app, template, attempts)

        if found is not None:
            return found

        raise TemplateNotFound(template)

    def _iter_loaders(self, template: str) -> t.Iterator[tuple[t.Any, BaseLoader]]:
        loader = self.app.jinja_loader
        if loader is not None:
            yield self.app, loader

        for blueprint in self.app.iter_blueprints():
            loader = blueprint.jinja_loader
            if loader is not None:
                yield blueprint, loader

    def list_templates(self) -> list[str]:
        result = set()
        loader = self.app.jinja_loader
        if loader is not None:
            result.update(loader.list_templates())

        for blueprint in self.app.iter_blueprints():
            loader = blueprint.jinja_loader
            if loader is not None:
                for template in loader.list_templates():
                    result.add(template)

        return list(result)


def render_template(template_name: str, **context: t.Any) -> str:
    """Render a template by name with the given context.

    :param template_name: The name of the template to render.
    :param context: The variables to make available in the template.
    """
    app = current_app
    template = app.jinja_env.get_template(template_name)
    ctx = app.update_template_context(context)
    before_render_template.send(app, template=template, context=ctx)
    rv = template.render(ctx)
    template_rendered.send(app, template=template, context=ctx)
    return rv


def render_template_string(source: str, **context: t.Any) -> str:
    """Render a template from a string with the given context."""
    app = current_app
    template = app.jinja_env.from_string(source)
    ctx = app.update_template_context(context)
    before_render_template.send(app, template=template, context=ctx)
    rv = template.render(ctx)
    template_rendered.send(app, template=template, context=ctx)
    return rv


async def stream_template(
    template_name: str, **context: t.Any
) -> t.AsyncGenerator[str, None]:
    """Render a template by name and stream the result."""
    app = current_app
    template = app.jinja_env.get_template(template_name)
    ctx = app.update_template_context(context)
    yield template.render(ctx)


async def stream_template_string(
    source: str, **context: t.Any
) -> t.AsyncGenerator[str, None]:
    """Render a template from a string and stream the result."""
    app = current_app
    template = app.jinja_env.from_string(source)
    ctx = app.update_template_context(context)
    yield template.render(ctx)


__all__ = [
    "DispatchingJinjaLoader",
    "Template",
    "Environment",
    "Jinja2Templates",
    "render_template",
    "render_template_string",
    "stream_template",
    "stream_template_string",
]
