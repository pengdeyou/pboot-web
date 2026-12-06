"""JSON handling.

The functions here use the application's JSON provider when an application
context is active, so that applications can customize JSON behavior.
"""

from __future__ import annotations

import json as _json
import typing as t

from ..globals import current_app

if t.TYPE_CHECKING:  # pragma: no cover
    from pboot.kernel.responses import Response


def dumps(obj: t.Any, **kwargs: t.Any) -> str:
    """Serialize data as JSON.

    If :data:`~core.current_app` is available, it will use its
    ``app.json.dumps()`` method, otherwise it will use :func:`json.dumps`.
    """
    if current_app:
        return current_app.json.dumps(obj, **kwargs)

    return _json.dumps(obj, **kwargs)


def dump(obj: t.Any, fp: t.IO[str], **kwargs: t.Any) -> None:
    """Serialize data as JSON and write to a file."""
    if current_app:
        current_app.json.dump(obj, fp, **kwargs)
    else:
        _json.dump(obj, fp, **kwargs)


def loads(s: str | bytes, **kwargs: t.Any) -> t.Any:
    """Deserialize JSON data from a string."""
    if current_app:
        return current_app.json.loads(s, **kwargs)

    return _json.loads(s, **kwargs)


def load(fp: t.IO[t.AnyStr], **kwargs: t.Any) -> t.Any:
    """Deserialize JSON data from a file."""
    if current_app:
        return current_app.json.load(fp, **kwargs)

    return _json.load(fp, **kwargs)


#: Keyword arguments that control the response instead of the payload.
_RESPONSE_KEYS = {"status_code", "headers", "mimetype", "media_type"}


def jsonify(*args: t.Any, **kwargs: t.Any) -> Response:
    """Serialize the given arguments as JSON, and return a
    :class:`~starlette.responses.Response` object with the
    ``application/json`` mimetype.

    Either positional or keyword arguments can be given, not both.
    If no arguments are given, ``None`` is serialized.

    The ``status_code`` and ``headers`` keyword arguments control the
    response instead of the payload.
    """
    response_kwargs = {k: kwargs.pop(k) for k in list(kwargs) if k in _RESPONSE_KEYS}

    if args and kwargs:
        raise TypeError(
            "jsonify() takes either positional or keyword arguments, but not both."
        )

    if args:
        payload: t.Any = args[0]
    else:
        payload = kwargs

    return current_app.json.response(payload, **response_kwargs)
