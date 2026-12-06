#!/usr/bin/env python3
"""检查 Pboot 与 Flask 3.x 的公开 API 是否保持一致。

用法::

    pip install flask
    python tools/check_flask_api.py

没有安装 Flask 时会直接跳过（返回 0）。

脚本会对比：

* 顶层导出的名字
* ``Flask`` / ``Pboot`` 应用的公开属性
* ``Blueprint`` 的公开属性
* 常用子模块（helpers、templating、json、testing ...）的公开名字

已知的差异（依赖 Werkzeug / WSGI 内部实现，无法在 ASGI 下提供）
列在 ``KNOWN_DIFFERENCES`` 里，新增差异会让检查失败。
"""

from __future__ import annotations

import importlib
import sys
import typing as t

# Windows 控制台默认是遗留代码页（cp1252），打印中文会抛 UnicodeEncodeError。
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")

#: 依赖 Werkzeug / WSGI 内部实现、在 ASGI 架构下没有对应物的 API
KNOWN_DIFFERENCES: set[str] = {
    # 应用类：Flask 的分发流水线与 Werkzeug 路由表
    "aborter_class",
    "app_ctx_globals_class",
    "create_url_adapter",
    "dispatch_request",
    "do_teardown_appcontext",
    "do_teardown_request",
    "finalize_request",
    "full_dispatch_request",
    "handle_url_build_error",
    "inject_url_defaults",
    "make_aborter",
    "make_default_options_response",
    "preprocess_request",
    "process_response",
    "raise_routing_exception",
    "trap_http_exception",
    "url_map_class",
    "url_rule_class",
    "wsgi_app",
    # 顶层名字：Flask 改名为 Pboot
    "Flask",
}

#: 只在 Flask 内部使用的名字，不属于公开 API
IGNORED_NAMES: set[str] = {
    "annotations",
    "t",
    "typing",
    "ft",
    "sys",
    "os",
    "re",
    "json",
    "copy",
    "time",
    "datetime",
    "timezone",
    "timedelta",
    "chain",
    "cabc",
    "weakref",
    "click",
    "importlib",
    "werkzeug",
    "ContextVar",
    "LocalProxy",
    "ExitStack",
    "TracebackType",
    "urlsplit",
    "environ",
    "getcwd",
    "getenv",
    "update_wrapper",
    "current_app",
    "request_ctx",
    "app_ctx",
    "session",
    "g",
    "request",
    "HTTPException",
    "RequestContext",
    "RequestRedirect",
    "BadRequest",
    "BadRequestKeyError",
    "Headers",
    "ImmutableDict",
    "InternalServerError",
    "MapAdapter",
    "RoutingException",
    "Rule",
    "BaseResponse",
    "BaseRequest",
    "Client",
    "EnvironBuilder",
    "Result",
    "ScriptInfo",
    "SessionMixin",
    "FlaskClient",
    "FlaskCliRunner",
    "AppGroup",
    "SansioBlueprint",
    "App",
    "Blueprint",
    "T_shell_context_processor",
    "T_teardown",
    "T_template_filter",
    "T_template_global",
    "T_template_test",
    "cache",
    "send_from_directory",
    "stream_with_context",
    "app",
    "blueprints",
    "scaffold",
}

#: 需要逐个对比的子模块
MODULES = (
    "helpers",
    "templating",
    "json",
    "testing",
    "config",
    "ctx",
    "globals",
    "sessions",
    "signals",
    "wrappers",
    "views",
    "blueprints",
)


def public_names(obj: t.Any) -> set[str]:
    """The public names of a module or class."""
    return {name for name in dir(obj) if not name.startswith("_")}


def main() -> int:
    try:
        import flask
    except ImportError:
        print("没有安装 Flask，跳过兼容性检查。")
        print("  pip install flask")
        return 0

    import pboot

    differences: list[str] = []

    # 1) 顶层导出
    for name in sorted(public_names(flask) - public_names(core)):
        if name in KNOWN_DIFFERENCES or name in IGNORED_NAMES:
            continue
        differences.append(f"pboot 顶层缺少 {name}")

    # 2) 应用类
    for name in sorted(public_names(flask.Flask) - public_names(core.Pboot)):
        if name in KNOWN_DIFFERENCES or name in IGNORED_NAMES:
            continue
        differences.append(f"pboot.Pboot 缺少 {name}")

    # 3) 蓝图类
    for name in sorted(public_names(flask.Blueprint) - public_names(core.Blueprint)):
        if name in KNOWN_DIFFERENCES or name in IGNORED_NAMES:
            continue
        differences.append(f"pboot.Blueprint 缺少 {name}")

    # 4) 子模块
    for module in MODULES:
        try:
            flask_module = importlib.import_module(f"flask.{module}")
        except ImportError:  # pragma: no cover
            continue

        try:
            pboot_module = importlib.import_module(f"pboot.{module}")
        except ImportError:
            differences.append(f"pboot.{module} 模块不存在")
            continue

        for name in sorted(public_names(flask_module) - public_names(pboot_module)):
            if name in KNOWN_DIFFERENCES or name in IGNORED_NAMES:
                continue
            differences.append(f"pboot.{module} 缺少 {name}")

    if differences:
        print(f"发现 {len(differences)} 处与 Flask 的 API 差异：")
        for item in differences:
            print(f"  - {item}")
        print("\n确认是有意为之的话，把名字加进 KNOWN_DIFFERENCES。")
        return 1

    print("OK: Pboot 的公开 API 与 Flask 保持一致")
    return 0


if __name__ == "__main__":
    sys.exit(main())
