"""模板渲染（惰性门面）。

``Jinja2Templates``/``Environment`` 的导入必然拉起 view，实测约 40 ms；而绝大多数
应用在 ``import core`` 时并不渲染模板。这里只做名字转发，真正的实现在
``core._internal.jinja``，第一次取名字时才导入。
"""

import sys
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:  # pragma: no cover
    # 运行时靠下面的 __getattr__ 懒加载，类型检查期直接指向真身，
    # 否则 mypy 只看到一个「变量」，当注解用会报 valid-type。
    from pboot.web._internal.jinja import (
        DispatchingJinjaLoader as DispatchingJinjaLoader,
    )
    from pboot.web._internal.jinja import Environment as Environment
    from pboot.web._internal.jinja import Jinja2Templates as Jinja2Templates
    from pboot.web._internal.jinja import render_template as render_template
    from pboot.web._internal.jinja import (
        render_template_string as render_template_string,
    )
    from pboot.web._internal.jinja import stream_template as stream_template
    from pboot.web._internal.jinja import (
        stream_template_string as stream_template_string,
    )

_LAZY_EXPORTS = frozenset(
    {
        "BaseEnvironment",
        "BaseLoader",
        "DispatchingJinjaLoader",
        "Environment",
        "Jinja2Templates",
        "Template",
        "TemplateNotFound",
        "before_render_template",
        "render_template",
        "render_template_string",
        "stream_template",
        "stream_template_string",
        "template_rendered",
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
