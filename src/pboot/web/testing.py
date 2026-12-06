"""Test client and CLI runner."""

from __future__ import annotations

import typing as t
from contextlib import contextmanager

from pboot.cli.testing import CliRunner
from pboot.kernel.testclient import TestClient

from .ctx import AppContext
from .wrappers import Request as PbootRequest

if t.TYPE_CHECKING:  # pragma: no cover
    from .app import Pboot


class PbootResponse:
    """A test response with a Flask-style API.

    It wraps the underlying test-client response and adds the ``data``
    attribute, which returns the raw response body.
    """

    def __init__(self, response: t.Any) -> None:
        self._response = response

    @property
    def data(self) -> bytes:
        """The raw response body."""
        return bytes(self._response.content)

    def get_data(self, as_text: bool = False) -> bytes | str:
        """Get the raw response body, optionally as text."""
        if as_text:
            return str(self._response.text)
        return bytes(self._response.content)

    @property
    def status_code(self) -> int:
        """The status code of the response."""
        return int(self._response.status_code)

    @property
    def status(self) -> str:
        """The status of the response, such as ``"200 OK"``."""
        return f"{self._response.status_code} {self._response.reason_phrase}"

    @property
    def headers(self) -> t.Any:
        """The response headers."""
        return self._response.headers

    @property
    def text(self) -> str:
        """The response body as text."""
        return str(self._response.text)

    def json(self, **kwargs: t.Any) -> t.Any:
        """The response body parsed as JSON."""
        return self._response.json(**kwargs)

    def get_json(self, **kwargs: t.Any) -> t.Any:
        """The response body parsed as JSON.

        This is the Flask spelling of :meth:`json`.
        """
        return self._response.json(**kwargs)

    @property
    def mimetype(self) -> str:
        """The content type of the response, without the charset."""
        content_type = str(self._response.headers.get("content-type", ""))
        return content_type.split(";")[0].strip()

    @property
    def is_json(self) -> bool:
        """Whether the response body is JSON."""
        return self.mimetype == "application/json"

    @property
    def cookies(self) -> t.Any:
        """The response cookies."""
        return self._response.cookies

    def __getattr__(self, name: str) -> t.Any:
        return getattr(self._response, name)


class PbootClient:
    """A test client for the application.

    The client has a Flask-style API, and returns
    :class:`PbootResponse` objects.

    Like Flask's test client, redirects are **not** followed by
    default. Pass ``follow_redirects=True`` to the constructor, or to
    a request method, to follow them.
    """

    def __init__(
        self,
        app: Pboot,
        base_url: str = "http://testserver",
        raise_server_exceptions: bool = True,
        follow_redirects: bool = False,
        **kwargs: t.Any,
    ) -> None:
        self.app = app
        self.raise_server_exceptions = raise_server_exceptions
        self._client = TestClient(
            app,
            base_url=base_url,
            raise_server_exceptions=raise_server_exceptions,
            follow_redirects=follow_redirects,
            **kwargs,
        )

    @property
    def cookies(self) -> t.Any:
        """The client's cookie jar."""
        return self._client.cookies

    def open(self, *args: t.Any, **kwargs: t.Any) -> PbootResponse:
        """Send a request.

        Accepts both ``open(path, method="POST")`` and
        ``open("POST", path)``.
        """
        method = kwargs.pop("method", None)

        if method is None:
            if len(args) >= 2:
                method, args = args[0], args[1:]
            else:
                method = "GET"

        return PbootResponse(self._client.request(method, *args, **kwargs))

    def get(self, *args: t.Any, **kwargs: t.Any) -> PbootResponse:
        """Send a ``GET`` request."""
        return PbootResponse(self._client.get(*args, **kwargs))

    def post(self, *args: t.Any, **kwargs: t.Any) -> PbootResponse:
        """Send a ``POST`` request."""
        return PbootResponse(self._client.post(*args, **kwargs))

    def put(self, *args: t.Any, **kwargs: t.Any) -> PbootResponse:
        """Send a ``PUT`` request."""
        return PbootResponse(self._client.put(*args, **kwargs))

    def patch(self, *args: t.Any, **kwargs: t.Any) -> PbootResponse:
        """Send a ``PATCH`` request."""
        return PbootResponse(self._client.patch(*args, **kwargs))

    def delete(self, *args: t.Any, **kwargs: t.Any) -> PbootResponse:
        """Send a ``DELETE`` request."""
        return PbootResponse(self._client.delete(*args, **kwargs))

    def head(self, *args: t.Any, **kwargs: t.Any) -> PbootResponse:
        """Send a ``HEAD`` request."""
        return PbootResponse(self._client.head(*args, **kwargs))

    def options(self, *args: t.Any, **kwargs: t.Any) -> PbootResponse:
        """Send an ``OPTIONS`` request."""
        return PbootResponse(self._client.options(*args, **kwargs))

    def request(self, method: str, *args: t.Any, **kwargs: t.Any) -> PbootResponse:
        """Send a request with the given method."""
        return PbootResponse(self._client.request(method, *args, **kwargs))

    def websocket_connect(self, *args: t.Any, **kwargs: t.Any) -> t.Any:
        """Open a WebSocket connection."""
        return self._client.websocket_connect(*args, **kwargs)

    @contextmanager
    def session_transaction(self, *args: t.Any, **kwargs: t.Any) -> t.Iterator[t.Any]:
        """Open a session for testing.

        Any changes made to the session inside the context are sent with
        the next request::

            with client.session_transaction() as sess:
                sess["value"] = 42
        """
        app = self.app
        scope = app._build_scope(*args, **kwargs)
        request = PbootRequest(scope)
        ctx = AppContext(app, request)
        ctx.push()
        try:
            session = ctx.session
            yield session
            # Save the session after the caller had a chance to change it.
            cookie = app.session_interface.save_session(app, session)
            if cookie:
                name, _, value = cookie.partition("=")
                self._client.cookies.set(name.strip(), value.split(";")[0].strip())
        finally:
            ctx.pop()

    def __enter__(self) -> PbootClient:
        self._client.__enter__()
        return self

    def __exit__(self, *args: t.Any) -> t.Any:
        return self._client.__exit__(*args)


class PbootCliRunner:
    """A CLI runner for testing the command line interface."""

    def __init__(self, app: Pboot, **kwargs: t.Any) -> None:
        self.app = app
        self._runner = CliRunner(**kwargs)

    def invoke(self, cli: t.Any, args: t.Any = None, **kwargs: t.Any) -> t.Any:
        """Invoke a CLI command."""
        return self._runner.invoke(cli, args, **kwargs)

    def __getattr__(self, name: str) -> t.Any:
        return getattr(self._runner, name)


__all__ = ["PbootCliRunner", "PbootClient", "PbootResponse"]
