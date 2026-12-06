"""Application logging."""

from __future__ import annotations

import logging
import sys
import typing as t

if t.TYPE_CHECKING:  # pragma: no cover
    from .app import Pboot


def errors_stream() -> t.TextIO:
    """Find the most appropriate error stream for the application.

    If a request is active, log to ``sys.stderr``, otherwise use
    ``sys.stderr`` as well, as ASGI servers provide their own error
    handling.
    """
    return sys.stderr


def has_level_handler(logger: logging.Logger) -> bool:
    """Check if there is a handler in the logging chain that will handle the
    given logger's effective level.
    """
    level = logger.getEffectiveLevel()
    current: logging.Logger | None = logger

    while current:
        if any(handler.level <= level for handler in current.handlers):
            return True

        if not current.propagate:
            break

        current = current.parent

    return False


#: Log messages with the format
#: ``[%(asctime)s] %(levelname)s in %(module)s: %(message)s``.
default_handler: logging.Handler = logging.StreamHandler(errors_stream())
default_handler.setFormatter(
    logging.Formatter("[%(asctime)s] %(levelname)s in %(module)s: %(message)s")
)


def create_logger(app: Pboot) -> logging.Logger:
    """Get the application's logger and configure it if needed.

    The logger name will be the same as the application's import name.
    """
    logger = logging.getLogger(app.name)

    if app.debug and not logger.level:
        logger.setLevel(logging.DEBUG)

    if not has_level_handler(logger):
        logger.addHandler(default_handler)

    return logger


def wsgi_errors_stream() -> t.TextIO:
    """Alias of :func:`errors_stream`, kept for compatibility."""
    return errors_stream()


__all__ = [
    "create_logger",
    "default_handler",
    "errors_stream",
    "has_level_handler",
    "wsgi_errors_stream",
]
