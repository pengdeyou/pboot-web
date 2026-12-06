"""Request and response wrappers.

Pboot uses PbootApp's :class:`~starlette.requests.Request` and
:class:`~starlette.responses.Response` under the hood, and adds the
Flask-style attributes that application code expects.
"""

from __future__ import annotations

import typing as t
from http import HTTPStatus

from pboot.kernel.datastructures import UploadFile
from pboot.kernel.exceptions import HTTPException as HTTPException
from pboot.kernel.requests import Request as PbootRequest
from pboot.kernel.responses import Response as PbootResponse

from .datastructures import Args

if t.TYPE_CHECKING:  # pragma: no cover
    from pboot.kernel.datastructures import QueryParams


class Request(PbootRequest):
    """The request object.

    Compared to PbootApp's request, the following Flask-style aliases are
    available:

    - :attr:`args` is an alias of :attr:`query_params`.
    - :meth:`values` combines the query parameters and the form data.
    - :meth:`files` returns the uploaded files.
    - :attr:`endpoint`, :attr:`blueprint` and :attr:`blueprints` describe the
      matched route.

    As the body is read asynchronously, :meth:`form`, :meth:`json`, :meth:`body`,
    :meth:`values` and :meth:`files` must be awaited.
    """

    @property
    def args(self) -> Args:
        """The query string parameters, with Werkzeug's ``type=`` conversion."""
        cached = self.__dict__.get("_pboot_args")
        if cached is None:
            cached = self.__dict__["_pboot_args"] = Args(
                self.query_params.multi_items()
            )
        return cached

    @property
    def path(self) -> str:
        """The path of the request URL."""
        return self.scope["path"]  # type: ignore[no-any-return]

    @property
    def method(self) -> str:
        """The HTTP method of the request."""
        return self.scope["method"]  # type: ignore[no-any-return]

    @property
    def scheme(self) -> str:
        """The URL scheme."""
        return self.scope["scheme"]  # type: ignore[no-any-return]

    @property
    def query_string(self) -> bytes:
        """The raw query string."""
        return self.scope["query_string"]  # type: ignore[no-any-return]

    @property
    def root_path(self) -> str:
        """The root path the application is mounted at."""
        return self.scope.get("root_path", "")  # type: ignore[no-any-return]

    @property
    def server(self) -> t.Any:
        """The server address of the request."""
        return self.scope.get("server")

    async def values(self) -> dict[str, t.Any]:  # type: ignore[override]
        """The combined query parameters and form data.

        This intentionally overrides the ``Mapping.values`` method of the
        base class, to provide the Flask style behaviour.
        """
        values: dict[str, t.Any] = {}
        values.update(self.query_params)

        try:
            form = await self.form()
        except Exception:
            form = None

        if form is not None:
            values.update(form)

        return values

    async def files(self) -> dict[str, UploadFile]:
        """The uploaded files."""
        form = await self.form()
        return {k: v for k, v in form.multi_items() if isinstance(v, UploadFile)}

    @property
    def endpoint(self) -> str | None:
        """The name of the matched endpoint, if any."""
        return self.scope.get("pboot_endpoint")

    @property
    def blueprint(self) -> str | None:
        """The name of the matched blueprint, if any."""
        return self.scope.get("pboot_blueprint")

    @property
    def blueprints(self) -> list[str]:
        """The names of the matched blueprints, from outermost to innermost."""
        return list(self.scope.get("pboot_blueprints", []))

    @property
    def url_rule(self) -> str | None:
        """The rule of the matched route, if any."""
        return self.scope.get("pboot_url_rule")

    @property
    def view_args(self) -> dict[str, t.Any]:
        """The path parameters of the matched route."""
        return self.path_params

    @property
    def remote_addr(self) -> str | None:
        """The IP address of the client."""
        if self.client is None:
            return None
        return self.client.host

    @property
    def host(self) -> str:
        """The host name of the URL."""
        return self.url.netloc


class Response(PbootResponse):
    """The response object."""

    @property
    def status(self) -> str:
        """The status as a string, such as ``"200 OK"``."""
        try:
            phrase = HTTPStatus(self.status_code).phrase
        except ValueError:
            phrase = ""

        return f"{self.status_code} {phrase}".strip()

    @property
    def is_streaming(self) -> bool:
        """Whether the response is a streaming response."""
        return not hasattr(self, "body")


#: The base classes, kept for compatibility with Pboot 3.x.
RequestBase = PbootRequest
ResponseBase = PbootResponse

__all__ = ["HTTPException", "Request", "RequestBase", "Response", "ResponseBase"]
