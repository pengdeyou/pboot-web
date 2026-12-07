"""Helper functions."""

from __future__ import annotations

import asyncio
import os
import posixpath
import typing as t
from urllib.parse import quote

from pboot.kernel.datastructures import MutableHeaders
from pboot.kernel.responses import (
    FileResponse,
    RedirectResponse,
    Response,
    StreamingResponse,
)

from .exceptions import HTTPException
from .globals import current_app, get_current_app, session
from .json.provider import DefaultJSONProvider
from .signals import message_flashed

if t.TYPE_CHECKING:  # pragma: no cover
    pass


_default_json_provider = DefaultJSONProvider(None)


class _BridgedStreamingResponse(StreamingResponse):
    """流式响应，收尾时一定把 ``body_iterator`` 关掉。

    客户端断开时框架会在 ``send()`` 上抛 ``ClientDisconnect``，异常一路传出去，
    ``async for`` 里的生成器既不会自然结束、也不会被自动 ``aclose()``——底层那条
    查询就会一直挂在数据库上。这里补一个 ``finally``，让下游的 ``close()`` 一定
    跑到。
    """

    async def __call__(self, scope, receive, send) -> None:  # type: ignore[no-untyped-def]
        try:
            await super().__call__(scope, receive, send)
        finally:
            aclose = getattr(self.body_iterator, "aclose", None)
            if aclose is not None:
                await aclose()


async def _sync_to_async(iterator: t.Iterable[t.Any]) -> t.AsyncIterator[t.Any]:
    """把同步可迭代搬成异步迭代器，一块一次线程跳。

    为什么不用现成的 ``iterate_in_threadpool``：它在普通同步视图里没问题，但用在
    **流式响应**里会把整个响应卡死（第一块之后再无下文）。这里自己用
    :func:`asyncio.to_thread` 取 ``next()``，语义一样、行为确定。

    收尾一定要让底层迭代器有机会知道「没人要了」：正常走完调 ``close()``；客户端
    中途断开、生成器被 ``aclose()`` 时同一个 ``finally`` 也会跑，生产端由此收手。
    """
    it = iter(iterator)
    done = object()
    try:
        while True:
            chunk = await asyncio.to_thread(next, it, done)
            if chunk is done:
                return
            yield chunk
    finally:
        close = getattr(it, "close", None)
        if close is not None:
            try:
                close()
            except (
                RuntimeError,
                ValueError,
            ):  # pragma: no cover - 迭代器正在别的线程里跑
                pass


def get_debug_flag() -> bool:
    """Get the ``PBOOT_DEBUG`` environment variable."""
    val = os.environ.get("PBOOT_DEBUG")
    if val is None or val.lower() in {"0", "false", "no"}:
        return False
    return True


def get_load_dotenv(default: bool = True) -> bool:
    """Get the ``PBOOT_SKIP_DOTENV`` environment variable.

    Returns ``False`` if dotenv should not be loaded.
    """
    val = os.environ.get("PBOOT_SKIP_DOTENV")
    if val is None:
        return default
    return val.lower() in {"0", "false", "no"}


def stream_with_context(
    generator: t.AsyncGenerator[t.AnyStr, None] | t.Generator[t.AnyStr, None, None],
) -> t.AsyncGenerator[t.AnyStr, None]:
    """Wrap a generator so that the request context stays available while
    it is consumed.
    """
    if hasattr(generator, "__aiter__"):
        return generator  # type: ignore[return-value]

    async def wrapper() -> t.AsyncGenerator[t.AnyStr, None]:
        for item in generator:
            yield item

    return wrapper()


def make_response(*args: t.Any) -> Response:
    """Make a response from the given values.

    This is most often used to convert the return value of a view function
    into a response object.

    - A single value is converted to a response.
    - A tuple with a body, and optional status code and headers.
    """
    if not args:
        return Response("")

    if len(args) == 1:
        args = args[0]

    if isinstance(args, Response):
        return args

    if isinstance(args, (str, bytes)):
        return Response(args, media_type="text/html")

    if isinstance(args, (dict, list)):
        provider = current_app.json if current_app else _default_json_provider
        return provider.response(args)

    if hasattr(args, "__aiter__"):
        return StreamingResponse(args)

    # 同步可迭代（生成器、list 之外的惰性序列）：这就是 Flask 里 yield 的写法。
    # 元组/列表不在此列：前者是 (body, status, headers) 的写法，后者是 JSON。
    if hasattr(args, "__iter__") and not isinstance(
        args, (str, bytes, bytearray, tuple, list, dict)
    ):
        return _BridgedStreamingResponse(_sync_to_async(args))

    if isinstance(args, tuple):
        if len(args) == 3:
            body, status, headers = args
        elif len(args) == 2:
            body, second = args
            if isinstance(second, (dict, list)) or hasattr(second, "items"):
                body, headers = args
                status = None
            else:
                body, status = args
                headers = None
        else:
            raise TypeError(
                "The view function did not return a valid response tuple."
                " The tuple must have the form (body, status, headers),"
                " (body, status), or (body, headers)."
            )

        response = make_response(body)
        if status is not None:
            response.status_code = int(status)
        if headers:
            if hasattr(headers, "items"):
                for key, value in headers.items():
                    response.headers[key] = value
            else:
                for key, value in headers:
                    response.headers.append(key, value)
        return response

    raise TypeError(
        "The view function did not return a valid response type."
        f" The function returned {type(args).__name__}."
    )


def url_for(endpoint: str, **values: t.Any) -> str:
    """Return the URL for the given endpoint.

    Values are substituted into the URL rule of the endpoint.
    """
    if "." not in endpoint:
        # Support the shorthand "blueprint.endpoint" as well as plain
        # endpoint names.
        pass

    return current_app.url_for(endpoint, **values)


def redirect(location: str, code: int = 302) -> RedirectResponse:
    """Return a redirect response to the given location.

    The default status code is 302, the same way Flask does it.
    """
    if code not in (301, 302, 303, 305, 307, 308):
        raise ValueError(f"Invalid status code {code} for redirect.")
    return RedirectResponse(url=location, status_code=code)


def abort(code: int, *args: t.Any, **kwargs: t.Any) -> t.NoReturn:
    """Raise an HTTP exception for the given status code.

    ``description=`` 是 Flask 的写法，等价于位置参数里的第一个 detail。
    抛的是 ``pboot.HTTPException``（``pboot.kernel.exceptions.HTTPException`` 的子类），
    所以 ``except HTTPException`` 和 ``@app.exception_handler(HTTPException)`` 都能接住。
    """
    description = kwargs.pop("description", None)

    if isinstance(code, Response):
        body = code.body
        if isinstance(body, bytes):
            detail: str = body.decode("utf-8", "replace")
        elif isinstance(body, str):
            detail = body
        else:
            detail = ""
        raise HTTPException(status_code=code.status_code, detail=detail)

    if not args:
        raise HTTPException(status_code=code, detail=description)

    detail = args[0]
    if not isinstance(detail, str):
        detail = detail.decode("utf-8", "replace")

    raise HTTPException(status_code=code, detail=detail)


def get_template_attribute(template_name: str, attribute: str) -> t.Any:
    """Load a attribute from a template.

    This is useful when a template contains a call to ``url_for`` or
    ``get_flashed_messages``, so that the attribute is available even when
    the template is rendered outside of a request.
    """
    template = current_app.jinja_env.get_template(template_name)
    return getattr(template, attribute)


def flash(message: str, category: str = "message") -> None:
    """Add a message to the flash messages.

    Messages are stored in the session, so they survive one request.
    """
    flashes = session.get("_flashes", [])
    flashes.append((category, message))
    session["_flashes"] = flashes
    session.modified = True
    message_flashed.send(get_current_app(), message=message, category=category)


def get_flashed_messages(
    with_categories: bool = False, category_filter: t.Iterable[str] = ()
) -> t.Any:
    """Get the flash messages that were stored in the session."""
    if "_flashes" not in session:
        return []

    flashes = list(session.get("_flashes", []))
    session.pop("_flashes", None)
    session.modified = True

    if category_filter:
        flashes = [f for f in flashes if f[0] in category_filter]

    if with_categories:
        return flashes

    return [f[1] for f in flashes]


def _prepare_send_file_kwargs(**kwargs: t.Any) -> dict[str, t.Any]:
    if kwargs.get("max_age") is not None:
        kwargs["max_age"] = int(kwargs["max_age"])

    if kwargs.get("attachment_filename") is not None:
        kwargs.setdefault("filename", kwargs.pop("attachment_filename"))

    return kwargs


def _content_disposition(filename: str, disposition_type: str) -> str:
    """Build a ``Content-Disposition`` header value.

    The format follows Werkzeug: an ASCII name is used as is, a name
    with non-ASCII characters is sent both in a simplified form and in
    the RFC 5987 encoded form.
    """
    try:
        filename.encode("ascii")
    except UnicodeEncodeError:
        import unicodedata

        simple = unicodedata.normalize("NFKD", filename)
        simple = simple.encode("ascii", "ignore").decode("ascii")
        quoted = quote(filename, safe="!#$&+-.^_`|~")
        return f"{disposition_type}; filename={simple}; filename*=UTF-8''{quoted}"

    return f"{disposition_type}; filename={filename}"


def _iter_file(file: t.IO[t.Any], chunk_size: int = 64 * 1024) -> t.Iterator[bytes]:
    """Read a file-like object in chunks."""
    while True:
        chunk = file.read(chunk_size)

        if not chunk:
            break

        if isinstance(chunk, str):
            chunk = chunk.encode("utf-8")

        yield chunk


def safe_join(
    directory: str | os.PathLike[str], *pathnames: str | os.PathLike[str]
) -> str:
    """Join a path to a directory, refusing to escape the directory.

    This is the same protection Flask's ``send_from_directory`` gives:
    a path like ``../../etc/passwd`` raises a 404 error instead of
    serving the file.
    """
    base = os.fspath(directory)

    if not base:
        base = "."

    parts = [base]

    for name in pathnames:
        filename = os.fspath(name)

        if filename:
            filename = posixpath.normpath(filename)

        # Windows 上 os.altsep 是 "\\"，其它平台是 None。
        alt_sep = getattr(os, "altsep", None)

        if (
            os.path.isabs(filename)
            or filename == ".."
            or filename.startswith("../")
            or (alt_sep and alt_sep in filename)
        ):
            raise HTTPException(status_code=404, detail="Not Found")

        parts.append(filename)

    return os.path.join(*parts)


def send_file(
    path: str | os.PathLike[str] | t.IO[t.Any],
    mimetype: str | None = None,
    as_attachment: bool = False,
    download_name: str | None = None,
    **kwargs: t.Any,
) -> Response:
    """Send the contents of a file to the client.

    The first argument can be a file path or a file-like object. File-like
    objects are streamed back to the client, which makes it possible to
    export data that is generated on the fly.

    A missing file raises a 404 error, the same way Flask does it.
    """
    filename = download_name

    if filename is None and isinstance(path, (str, os.PathLike)):
        filename = os.path.basename(os.fspath(path))

    if mimetype is not None:
        kwargs["media_type"] = mimetype

    disposition_type = "attachment" if as_attachment else "inline"

    if not isinstance(path, (str, os.PathLike)):
        # A file-like object, stream it back to the client.
        headers = MutableHeaders(kwargs.pop("headers", None) or {})

        if filename is not None:
            headers.setdefault(
                "content-disposition", _content_disposition(filename, disposition_type)
            )

        kwargs.pop("content_disposition_type", None)
        status_code = kwargs.pop("status_code", 200)
        background = kwargs.pop("background", None)

        return StreamingResponse(
            _iter_file(path),
            status_code=status_code,
            headers=headers,
            media_type=mimetype,
            background=background,
        )

    if not os.path.isfile(path):
        raise HTTPException(status_code=404, detail="Not Found")

    headers = MutableHeaders(kwargs.pop("headers", None) or {})

    if filename is not None:
        # Werkzeug 的格式与 PbootApp 的略有不同，这里统一成前者。
        headers.setdefault(
            "content-disposition", _content_disposition(filename, disposition_type)
        )

    kwargs["headers"] = headers
    kwargs.setdefault("content_disposition_type", disposition_type)

    return FileResponse(path, filename=filename, **kwargs)


def send_from_directory(
    directory: str | os.PathLike[str],
    path: str | os.PathLike[str],
    mimetype: str | None = None,
    as_attachment: bool = False,
    download_name: str | None = None,
    **kwargs: t.Any,
) -> Response:
    """Send a file from within a directory using :func:`send_file`.

    The path is not allowed to point outside the directory, so this is
    safe to use with user input.
    """
    filename = download_name

    if filename is None:
        filename = os.path.basename(os.fspath(path))

    return send_file(
        safe_join(directory, path),
        mimetype=mimetype,
        as_attachment=as_attachment,
        download_name=filename,
        **kwargs,
    )


def get_root_path(import_name: str) -> str:
    """Return the root path of the given import name.

    This is the directory that contains the module or package.
    """
    import importlib.util

    try:
        spec = importlib.util.find_spec(import_name)
    except (ImportError, ValueError, ModuleNotFoundError):
        spec = None

    if spec is None:
        # The module is not importable, fall back to the current directory.
        return os.getcwd()

    if spec.origin in {None, "namespace"}:
        locations = list(spec.submodule_search_locations or ())
        if locations:
            return os.path.dirname(os.path.commonprefix(locations))

        return os.getcwd()

    return os.path.dirname(os.path.abspath(spec.origin))


def _safe_join(directory: str, filename: str) -> str:
    """Join a directory and a filename, ensuring the result stays inside the
    directory.
    """
    filename = quote(filename, safe="/")
    parts = [p for p in filename.split("/") if p not in ("", ".", "..")]
    if not parts:
        raise NotFound()
    return os.path.join(directory, *parts)


class BuildError(Exception):
    """Raised when a URL cannot be built for an endpoint."""

    def __init__(self, endpoint: str, values: dict[str, t.Any], message: str) -> None:
        super().__init__(message)
        self.endpoint = endpoint
        self.values = values
        self.message = message


class NotFound(HTTPException):
    """Raised when a requested file does not exist."""

    def __init__(self) -> None:
        super().__init__(status_code=404, detail="Not Found")


__all__ = [
    "abort",
    "flash",
    "get_debug_flag",
    "get_flashed_messages",
    "get_load_dotenv",
    "get_root_path",
    "get_template_attribute",
    "make_response",
    "redirect",
    "send_file",
    "send_from_directory",
    "stream_with_context",
    "url_for",
]
