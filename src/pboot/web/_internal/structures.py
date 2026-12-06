"""Small data structures shared across Pboot.

These replace the handful of helpers that would otherwise require the
WSGI-oriented Werkzeug package.
"""

from __future__ import annotations

import typing as t
from datetime import UTC, date, datetime
from email.utils import format_datetime


class CallbackDict(dict[str, t.Any]):
    """A dict that calls a function passed every time it is modified.

    :param initial: The initial value for the dict.
    :param on_update: The function to call when the dict is modified.
    """

    def __init__(
        self,
        initial: t.Mapping[str, t.Any] | None = None,
        on_update: t.Callable[[t.Any], t.Any] | None = None,
    ) -> None:
        super().__init__(initial or ())
        self.on_update = on_update

    def __setitem__(self, key: str, value: t.Any) -> None:
        super().__setitem__(key, value)
        self._on_update()

    def __delitem__(self, key: str) -> None:
        super().__delitem__(key)
        self._on_update()

    def update(self, *args: t.Any, **kwargs: t.Any) -> None:
        super().update(*args, **kwargs)
        self._on_update()

    def pop(self, *args: t.Any, **kwargs: t.Any) -> t.Any:
        rv = super().pop(*args, **kwargs)
        self._on_update()
        return rv

    def popitem(self) -> tuple[str, t.Any]:
        rv = super().popitem()
        self._on_update()
        return rv

    def clear(self) -> None:
        super().clear()
        self._on_update()

    def setdefault(self, key: str, default: t.Any = None) -> t.Any:
        rv = super().setdefault(key, default)
        self._on_update()
        return rv

    def _on_update(self) -> None:
        if self.on_update is not None:
            self.on_update(self)


def http_date(dt: datetime | date | None = None) -> str:
    """Format a datetime or a date as an HTTP date string."""
    if dt is None:
        dt = datetime.now(UTC)
    elif not isinstance(dt, datetime):
        # 只有日期没有时间, 按当天零点处理。
        dt = datetime(dt.year, dt.month, dt.day, tzinfo=UTC)
    elif dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return format_datetime(dt, usegmt=True)


def parse_date(value: str | None) -> datetime | None:
    """Parse an HTTP date string into a datetime."""
    if not value:
        return None

    from email.utils import parsedate_to_datetime

    try:
        dt = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None

    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)

    return dt
