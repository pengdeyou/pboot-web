"""The application object.

This module re-exports the names that Pboot 3.x exposed from
``pboot.web.app``, so that ``from pboot.web.app import Pboot`` keeps working.
"""

from __future__ import annotations

import sys

from pboot.web._internal.applications import Pboot as Pboot

from .blueprints import Blueprint as Blueprint
from .config import Config as Config
from .config import ConfigAttribute as ConfigAttribute
from .ctx import AppContext as AppContext
from .globals import current_app as current_app
from .globals import g as g
from .globals import request as request
from .globals import session as session
from .helpers import BuildError as BuildError
from .helpers import make_response as make_response
from .helpers import redirect as redirect
from .helpers import url_for as url_for
from .json.provider import DefaultJSONProvider as DefaultJSONProvider
from .json.provider import JSONProvider as JSONProvider
from .sessions import SecureCookieSession as SecureCookieSession
from .sessions import SecureCookieSessionInterface as SecureCookieSessionInterface
from .sessions import SessionInterface as SessionInterface
from .views import MethodView as MethodView
from .views import View as View
from .wrappers import Request as Request
from .wrappers import Response as Response

#: The sans-IO application base class of Pboot 3.x.
App = Pboot

_LAZY_TEMPLATING_EXPORTS = frozenset({"DispatchingJinjaLoader", "Environment"})


def __getattr__(name: str) -> object:
    if name in _LAZY_TEMPLATING_EXPORTS:
        from . import templating

        value = getattr(templating, name)
        sys.modules[__name__].__dict__[name] = value
        return value
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = [
    "App",
    "AppContext",
    "Blueprint",
    "BuildError",
    "Config",
    "ConfigAttribute",
    "DefaultJSONProvider",
    "DispatchingJinjaLoader",  # noqa: F822 - 由模块 __getattr__ 提供
    "Environment",  # noqa: F822 - 由模块 __getattr__ 提供
    "JSONProvider",
    "MethodView",
    "Pboot",
    "Request",
    "Response",
    "SecureCookieSession",
    "SecureCookieSessionInterface",
    "SessionInterface",
    "View",
    "current_app",
    "g",
    "make_response",
    "redirect",
    "request",
    "session",
    "url_for",
]
