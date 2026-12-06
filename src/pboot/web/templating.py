"""模板渲染（惰性门面）。

``Jinja2Templates``/``Environment`` 的导入必然拉起 view，实测约 40 ms；而绝大多数
应用在 ``import core`` 时并不渲染模板。这里只做名字转发，真正的实现在
``core._internal.jinja``，第一次取名字时才导入。
"""

import sys
from typing import Any

_LAZY_EXPORTS = frozenset(
    {
        "DispatchingJinjaLoader",
        "Environment",
        "Jinja2Templates",
        "render_template",
        "render_template_string",
        "stream_template",
        "stream_template_string",
    }
)

__all__ = sorted(_LAZY_EXPORTS)


def __getattr__(name: str) -> Any:
    if name in _LAZY_EXPORTS:
        from pboot.web._internal import jinja as _templating_impl

        value = getattr(_templating_impl, name)
        sys.modules[__name__].__dict__[name] = value
        return value
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    return sorted(set(globals()) | _LAZY_EXPORTS)
