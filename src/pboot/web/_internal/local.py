"""A minimal, dependency-free implementation of a context-local proxy.

Mirrors the behaviour of :class:`werkzeug.local.LocalProxy` that Pboot
relies on, without pulling in the whole WSGI-oriented Werkzeug package.
"""

from __future__ import annotations

import typing as t
from contextvars import ContextVar

T = t.TypeVar("T")


class LocalProxy(t.Generic[T]):
    """Proxy to an object held in a :class:`~contextvars.ContextVar`.

    The proxy forwards attribute access, item access and the common
    container protocol to the current object, so it can be used almost
    like the object itself.
    """

    __slots__ = ("_getter", "_unbound_message")

    def __init__(
        self,
        getter: t.Callable[[], T],
        unbound_message: str | None = None,
    ) -> None:
        object.__setattr__(self, "_getter", getter)
        object.__setattr__(self, "_unbound_message", unbound_message)

    def _get_current_object(self) -> T:
        try:
            obj = self._getter()
        except LookupError:
            message = object.__getattribute__(self, "_unbound_message")
            raise RuntimeError(message) from None

        if obj is None:
            message = object.__getattribute__(self, "_unbound_message")
            raise RuntimeError(message)

        return t.cast("T", obj)

    def __getattr__(self, name: str) -> t.Any:
        if name in {"_getter", "_unbound_message"}:  # pragma: no cover
            raise AttributeError(name)
        return getattr(self._get_current_object(), name)

    def __setattr__(self, name: str, value: t.Any) -> None:
        setattr(self._get_current_object(), name, value)

    def __delattr__(self, name: str) -> None:
        delattr(self._get_current_object(), name)

    def __getitem__(self, key: t.Any) -> t.Any:
        obj = t.cast("t.Any", self._get_current_object())
        return obj[key]

    def __setitem__(self, key: t.Any, value: t.Any) -> None:
        obj = t.cast("t.Any", self._get_current_object())
        obj[key] = value

    def __delitem__(self, key: t.Any) -> None:
        obj = t.cast("t.Any", self._get_current_object())
        del obj[key]

    def __contains__(self, key: t.Any) -> bool:
        obj = t.cast("t.Any", self._get_current_object())
        return bool(key in obj)

    def __iter__(self) -> t.Iterator[t.Any]:
        return iter(t.cast("t.Iterable[t.Any]", self._get_current_object()))

    def __len__(self) -> int:
        return len(t.cast("t.Sized", self._get_current_object()))

    def __bool__(self) -> bool:
        try:
            return bool(self._get_current_object())
        except RuntimeError:
            return False

    def __eq__(self, other: t.Any) -> bool:
        return bool(self._get_current_object() == other)

    def __ne__(self, other: t.Any) -> bool:
        return bool(self._get_current_object() != other)

    def __hash__(self) -> int:
        return hash(self._get_current_object())

    def __str__(self) -> str:
        return str(self._get_current_object())

    def __repr__(self) -> str:
        try:
            obj = self._get_current_object()
        except RuntimeError:
            return "<LocalProxy unbound>"
        return repr(obj)

    def __call__(self, *args: t.Any, **kwargs: t.Any) -> t.Any:
        func = t.cast("t.Callable[..., t.Any]", self._get_current_object())
        return func(*args, **kwargs)

    def __await__(self) -> t.Any:
        obj = t.cast("t.Any", self._get_current_object())
        return obj.__await__()

    def __aiter__(self) -> t.Any:
        obj = t.cast("t.Any", self._get_current_object())
        return obj.__aiter__()


def make_proxy(
    var: ContextVar[t.Any], name: str, unbound_message: str | None = None
) -> LocalProxy[t.Any]:
    """Build a :class:`LocalProxy` bound to ``var``."""

    def _getter() -> t.Any:
        return var.get(None)

    return LocalProxy(_getter, unbound_message)
