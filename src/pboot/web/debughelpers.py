"""Helpers that provide better error messages in debug mode."""

from __future__ import annotations

import typing as t

from pboot.view.loaders import BaseLoader

from .ctx import _cv_app

if t.TYPE_CHECKING:  # pragma: no cover
    from .app import Pboot
    from .wrappers import Request


class UnexpectedUnicodeError(AssertionError, UnicodeError):
    """Raised in places where we want some better error reporting for
    unexpected unicode or binary data.
    """


class DebugFilesKeyError(KeyError, AssertionError):
    """Raised from request.files during debugging.

    The idea is that it can provide a better error message than just a
    generic KeyError.
    """

    def __init__(self, request: Request, key: str) -> None:
        buf = [
            f"You tried to access the file {key!r} in the request.files"
            " dictionary but it does not exist. The mimetype for the"
            f" request is {request.headers.get('content-type')!r} instead of"
            " 'multipart/form-data' which means that no file contents"
            " were transmitted. To fix this error you should send the"
            " request with the 'multipart/form-data' content type."
        ]
        self.msg = "".join(buf)

    def __str__(self) -> str:
        return self.msg


class FormDataRoutingRedirect(AssertionError):
    """This exception is raised in debug mode if a routing redirect would
    cause the browser to drop the method or body.

    This happens when the method is not GET, HEAD or OPTIONS and the
    status code is not 307 or 308.
    """

    def __init__(self, request: Request) -> None:
        buf = [
            f"A request was sent to '{request.url}', but routing issued"
            " a redirect to the canonical URL."
        ]
        buf.append(
            " Send requests to the canonical URL, or use 307 or 308 for"
            " routing redirects. Otherwise, browsers will drop form"
            " data.\n\n"
            "This exception is only raised in debug mode."
        )
        super().__init__("".join(buf))


def _dump_loader_info(loader: BaseLoader) -> t.Iterator[str]:
    yield f"class: {type(loader).__module__}.{type(loader).__name__}"
    for key, value in sorted(loader.__dict__.items()):
        if key.startswith("_"):
            continue
        if isinstance(value, (tuple, list)):
            if not all(isinstance(x, str) for x in value):
                continue
            yield f"{key}:"
            for item in value:
                yield f"  - {item}"
            continue
        elif not isinstance(value, (str, int, float, bool)):
            continue
        yield f"{key}: {value!r}"


def explain_template_loading_attempts(
    app: Pboot,
    template: str,
    attempts: list[
        tuple[
            t.Any,
            BaseLoader,
            tuple[str, str | None, t.Callable[[], bool] | None] | None,
        ]
    ],
) -> None:
    """Explain what the template loaders tried, to help find the template.

    :param app: The application that is loading the template.
    :param template: The name of the template.
    :param attempts: The loaders that were tried, with their result.
    """
    info = [f"Locating template {template!r}:"]
    total_found = 0
    blueprint = None

    if (ctx := _cv_app.get(None)) is not None and ctx.request is not None:
        blueprint = ctx.request.blueprint

    for idx, (srcobj, loader, triple) in enumerate(attempts):
        src_info = repr(srcobj)
        info.append(f"{idx + 1:5}: trying loader of {src_info}")

        for line in _dump_loader_info(loader):
            info.append(f"       {line}")

        if triple is None:
            detail = "no match"
        else:
            detail = f"found ({triple[1] or '<string>'!r})"
            total_found += 1
        info.append(f"       -> {detail}")

    seems_fishy = False
    if total_found == 0:
        info.append("Error: the template could not be found.")
        seems_fishy = True
    elif total_found > 1:
        info.append("Warning: multiple loaders returned a match for the template.")
        seems_fishy = True

    if blueprint is not None and seems_fishy:
        info.append(
            "  The template was looked up from an endpoint that belongs"
            f" to the blueprint {blueprint!r}."
        )
        info.append("  Maybe you did not place a template in the right folder?")

    app.logger.info("\n".join(info))


__all__ = [
    "DebugFilesKeyError",
    "FormDataRoutingRedirect",
    "UnexpectedUnicodeError",
    "attach_enctype_error_multidict",
    "explain_template_loading_attempts",
]


def attach_enctype_error_multidict(request: Request) -> None:
    """Patch ``request.files`` to raise a descriptive error about the
    ``multipart/form-data`` content type.

    :param request: The request to patch.
    """
    oldcls = request.files.__class__

    class newcls(oldcls):  # type: ignore[valid-type, misc]
        async def __getitem__(self, key: str) -> t.Any:
            try:
                return await super().__getitem__(key)
            except KeyError as e:
                raise DebugFilesKeyError(request, key).with_traceback(
                    e.__traceback__
                ) from None

    newcls.__name__ = oldcls.__name__
    newcls.__module__ = oldcls.__module__
    request.files.__class__ = newcls
