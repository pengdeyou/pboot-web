"""JSON provider.

A standard set of JSON operations for an application. Subclasses of this can
be used to customize JSON behavior or use different JSON libraries.
"""

from __future__ import annotations

import dataclasses
import decimal
import json
import typing as t
import uuid
import weakref
from datetime import date

from pboot.kernel.responses import JSONResponse, Response

from pboot.web._internal.structures import http_date

if t.TYPE_CHECKING:  # pragma: no cover
    from ..app import Pboot


def _default(o: t.Any) -> t.Any:
    """Serialize the given object to a JSON-compatible value."""
    if isinstance(o, date):
        return http_date(o)

    if isinstance(o, (decimal.Decimal, uuid.UUID)):
        return str(o)

    if dataclasses.is_dataclass(o) and not isinstance(o, type):
        return dataclasses.asdict(o)

    if hasattr(o, "__html__"):
        return str(o.__html__())

    raise TypeError(f"Object of type {type(o).__name__} is not JSON serializable")


class JSONProvider:
    """A standard set of JSON operations for an application.

    To implement a provider for a specific library, subclass this base class
    and implement at least :meth:`dumps` and :meth:`loads`.

    :param app: An application instance.
    """

    def __init__(self, app: Pboot | None = None) -> None:
        self._app: Pboot | None = None if app is None else weakref.proxy(app)  # type: ignore[assignment]

    def dumps(self, obj: t.Any, **kwargs: t.Any) -> str:
        """Serialize data as JSON."""
        raise NotImplementedError

    def dump(self, obj: t.Any, fp: t.IO[str], **kwargs: t.Any) -> None:
        """Serialize data as JSON and write to a file."""
        fp.write(self.dumps(obj, **kwargs))

    def loads(self, s: str | bytes, **kwargs: t.Any) -> t.Any:
        """Deserialize JSON data from a string."""
        raise NotImplementedError

    def load(self, fp: t.IO[t.AnyStr], **kwargs: t.Any) -> t.Any:
        """Deserialize JSON data from a file."""
        return self.loads(fp.read(), **kwargs)

    def response(self, *args: t.Any, **kwargs: t.Any) -> Response:
        """Create a JSON response.

        Either positional or keyword arguments can be given, not both.
        If no arguments are given, ``None`` is serialized.

        The ``status_code`` and ``headers`` keyword arguments control the
        response instead of the payload.
        """
        status_code = kwargs.pop("status_code", None)
        headers = kwargs.pop("headers", None)

        if args and kwargs:
            raise TypeError(
                "app.json.response() takes either positional or keyword"
                " arguments, but not both."
            )

        if not args and not kwargs:
            obj: t.Any = None
        elif len(args) == 1:
            obj = args[0]
        else:
            obj = list(args)

        response_kwargs: dict[str, t.Any] = {}
        if status_code is not None:
            response_kwargs["status_code"] = status_code
        if headers is not None:
            response_kwargs["headers"] = headers

        return JSONResponse(obj, **response_kwargs)


class DefaultJSONProvider(JSONProvider):
    """The default JSON provider, backed by the standard library's
    :mod:`json` module.
    """

    default: t.Callable[[t.Any], t.Any] = staticmethod(_default)
    """A function called for objects that cannot otherwise be serialized."""

    ensure_ascii = True
    """Whether to escape non-ASCII characters in the output."""

    sort_keys = True
    """Whether to sort the keys of dictionaries in the output."""

    compact: bool | None = None
    """Whether to use a compact representation.

    ``True`` always uses the compact form, ``False`` always uses the
    indented form, and ``None`` (the default) uses the indented form in
    debug mode. This is the same rule Flask uses.
    """

    mimetype = "application/json"
    """The mimetype used for JSON responses."""

    def dumps(self, obj: t.Any, **kwargs: t.Any) -> str:
        """Serialize data as JSON.

        :param obj: The data to serialize.
        :param kwargs: May be passed to the underlying JSON library.
        """
        kwargs.setdefault("default", self.default)
        kwargs.setdefault("ensure_ascii", self.ensure_ascii)
        kwargs.setdefault("sort_keys", self.sort_keys)

        return json.dumps(obj, **kwargs)

    def loads(self, s: str | bytes, **kwargs: t.Any) -> t.Any:
        """Deserialize JSON data from a string.

        :param s: The string or bytes to parse.
        :param kwargs: May be passed to the underlying JSON library.
        """
        return json.loads(s, **kwargs)

    def response(self, *args: t.Any, **kwargs: t.Any) -> Response:
        """Create a JSON response using the application's provider.

        Like Flask's ``jsonify``, the body ends with a newline.
        """
        status_code = kwargs.pop("status_code", None)
        headers = kwargs.pop("headers", None)
        obj = self._prepare_response_obj(args, kwargs)

        dump_args: dict[str, t.Any] = {}

        debug = bool(getattr(self._app, "debug", False))

        if (self.compact is None and debug) or self.compact is False:
            dump_args.setdefault("indent", 2)
        else:
            dump_args.setdefault("separators", (",", ":"))

        content = (self.dumps(obj, **dump_args) + "\n").encode("utf-8")
        return Response(
            content=content,
            status_code=status_code or 200,
            headers=headers,
            media_type=self.mimetype,
        )

    def _prepare_response_obj(
        self, args: tuple[t.Any, ...], kwargs: dict[str, t.Any]
    ) -> t.Any:
        if args and kwargs:
            raise TypeError(
                "app.json.response() takes either positional or keyword"
                " arguments, but not both."
            )

        if not args and not kwargs:
            return None

        if len(args) == 1:
            return args[0]

        if args:
            return list(args)

        return dict(kwargs)
