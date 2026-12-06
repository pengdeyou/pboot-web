"""Context-local proxies: ``current_app``, ``g``, ``request`` and ``session``."""

from __future__ import annotations

import typing as t

from pboot.web._internal.local import LocalProxy

from .ctx import _cv_app

if t.TYPE_CHECKING:  # pragma: no cover
    from .app import Pboot
    from .ctx import AppContext, _AppCtxGlobals
    from .sessions import SessionMixin
    from .wrappers import Request


_no_app_msg = """\
Working outside of application context.

Attempted to use functionality that expected a current application to be set. To
solve this, set up an app context using 'with app.app_context()'. See the
documentation on app context for more information.
"""

_no_req_msg = """\
Working outside of request context.

Attempted to use functionality that expected an active HTTP request. See the
documentation on request context for more information.
"""


def _current_ctx() -> AppContext:
    ctx = _cv_app.get(None)
    if ctx is None:
        raise RuntimeError(_no_app_msg)
    return ctx


def get_current_app() -> Pboot:
    """Return the current application object itself, not the proxy."""
    return _current_ctx().app


class _AppContextProxy(LocalProxy["AppContext"]):
    def _get_current_object(self) -> AppContext:
        return _current_ctx()


class _CurrentAppProxy(LocalProxy["Pboot"]):
    def _get_current_object(self) -> Pboot:
        return _current_ctx().app


class _GlobalsProxy(LocalProxy["_AppCtxGlobals"]):
    def _get_current_object(self) -> _AppCtxGlobals:
        return _current_ctx().g


class _RequestProxy(LocalProxy["Request"]):
    def _get_current_object(self) -> Request:
        ctx = _cv_app.get(None)
        if ctx is None or ctx.request is None:
            raise RuntimeError(_no_req_msg)
        return ctx.request


class _SessionProxy(LocalProxy["SessionMixin"]):
    def _get_current_object(self) -> SessionMixin:
        ctx = _cv_app.get(None)
        if ctx is None or ctx.request is None:
            raise RuntimeError(_no_req_msg)
        return ctx.session


#: The current application context.
app_ctx: AppContext = _AppContextProxy(lambda: _current_ctx(), _no_app_msg)  # type: ignore[assignment]

#: The current application.
current_app: Pboot = _CurrentAppProxy(lambda: _current_ctx().app, _no_app_msg)  # type: ignore[assignment]

#: Namespace for data stored during the current application context.
g: _AppCtxGlobals = _GlobalsProxy(lambda: _current_ctx().g, _no_app_msg)  # type: ignore[assignment]

#: The current request.
request: Request = _RequestProxy(
    lambda: t.cast("Request", _current_ctx().request), _no_req_msg
)  # type: ignore[assignment]

#: The current session.
session: SessionMixin = _SessionProxy(lambda: _current_ctx().session, _no_req_msg)  # type: ignore[assignment]


class _RequestContextProxy(LocalProxy["AppContext"]):
    def _get_current_object(self) -> AppContext:
        ctx = _cv_app.get(None)
        if ctx is None or ctx.request is None:
            raise RuntimeError(_no_req_msg)
        return ctx


#: The current request context.
request_ctx: AppContext = _RequestContextProxy(  # type: ignore[assignment]
    lambda: _current_ctx(), _no_req_msg
)
