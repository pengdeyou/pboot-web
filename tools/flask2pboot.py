#!/usr/bin/env python3
"""flask2pboot —— 把 Flask 项目迁移到 Pboot 的代码改写工具。

用法::

    python tools/flask2pboot.py myproject/            # 只报告，不改文件
    python tools/flask2pboot.py --diff myproject/     # 打印 diff
    python tools/flask2pboot.py --apply myproject/     # 实际改写文件

工具做三件事：

1. **改写 import** —— ``import flask`` → ``import pboot``，
   ``from flask import Flask`` → ``from pboot import Pboot``。
2. **改写请求体读取** —— Flask 的 ``request.form`` / ``request.get_json()``
   在 Pboot 里是异步的，改写成 ``await request.form()`` / ``await request.json()``，
   并把所在的函数改成 ``async def``。
3. **报告需要手工处理的地方** —— Werkzeug 专有的 API、``flask.escape`` 等
   Pboot 没有的接口。

代码改写基于 AST 定位 + 按位置替换文本，不重新生成代码，
因此注释和排版都会被保留。
"""

from __future__ import annotations

import argparse
import ast
import difflib
import sys
from collections.abc import Iterable
from pathlib import Path

# ---------------------------------------------------------------------------
# 映射表
# ---------------------------------------------------------------------------

#: ``flask.<模块>`` 一律指向公开入口 ``pboot``
MODULE_MAP: dict[str, str] = {
    "flask": "pboot",
    "flask.app": "pboot",
    "flask.apps": "pboot",
    "flask.blueprints": "pboot",
    "flask.cli": "pboot",
    "flask.config": "pboot",
    "flask.ctx": "pboot",
    "flask.debughelpers": "pboot",
    "flask.exceptions": "pboot",
    "flask.globals": "pboot",
    "flask.helpers": "pboot",
    "flask.json": "pboot",
    "flask.json.tag": "pboot",
    "flask.logging": "pboot",
    "flask.sansio": "pboot",
    "flask.sessions": "pboot",
    "flask.signals": "pboot",
    "flask.templating": "pboot",
    "flask.testing": "pboot",
    "flask.typing": "pboot",
    "flask.urls": "pboot",
    "flask.views": "pboot",
    "flask.wrappers": "pboot",
}

#: ``from flask import <名字>`` 的改名
NAME_MAP: dict[str, str] = {
    "Flask": "Pboot",
}

#: Pboot 顶层确实存在的名字（可以安全改写 import）
KNOWN_NAMES: set[str] = {
    "Pboot",
    "Blueprint",
    "APIRouter",
    "Config",
    "Request",
    "Response",
    "HTTPException",
    "WebSocketException",
    "Jinja2Templates",
    "MethodView",
    "View",
    "BackgroundTasks",
    "UploadFile",
    "Depends",
    "Security",
    "Body",
    "Cookie",
    "File",
    "Form",
    "Header",
    "Path",
    "Query",
    "SecureCookieSession",
    "SecureCookieSessionInterface",
    "SessionInterface",
    "after_this_request",
    "abort",
    "copy_current_request_context",
    "current_app",
    "flash",
    "g",
    "get_debug_flag",
    "get_flashed_messages",
    "get_load_dotenv",
    "get_root_path",
    "get_template_attribute",
    "has_app_context",
    "has_request_context",
    "json",
    "jsonify",
    "make_response",
    "redirect",
    "render_template",
    "render_template_string",
    "request",
    "send_file",
    "send_from_directory",
    "session",
    "status",
    "stream_template",
    "stream_template_string",
    "stream_with_context",
    "url_for",
}

#: Flask 有、Pboot 没有的顶层名字
UNSUPPORTED_NAMES: set[str] = {
    "escape",
    "Markup",
    "template_filter",
    "templating",
}

#: ``flask.<属性>`` → ``pboot.<属性>``（仅白名单内的属性可以安全改写）
SAFE_ATTRIBUTES: set[str] = {
    "Blueprint",
    "HTTPException",
    "Request",
    "Response",
    "abort",
    "after_this_request",
    "copy_current_request_context",
    "current_app",
    "flash",
    "g",
    "get_flashed_messages",
    "has_app_context",
    "has_request_context",
    "json",
    "jsonify",
    "make_response",
    "redirect",
    "render_template",
    "render_template_string",
    "request",
    "send_file",
    "send_from_directory",
    "session",
    "stream_with_context",
    "stream_template",
    "url_for",
}

#: 请求体读取方式：属性 → 改写后的表达式
REQUEST_ATTR_REWRITES: dict[str, str] = {
    "form": "await request.form()",
    "json": "await request.json()",
    "data": "await request.body()",
    "values": "await request.values()",
    "files": "await request.files()",
}

#: 请求体读取方法：方法名 → 改写后的表达式
#: 键必须是纯方法名——调用处的名字是 ``func.attr``，带括号的键永远匹配不上。
REQUEST_METHOD_REWRITES: dict[str, str] = {
    "get_json": "await request.json()",
    "get_data": "await request.body()",
    "get_form": "await request.form()",
}

#: 需要手工处理的 Flask / Werkzeug 专有 API
MANUAL_APIS: dict[str, str] = {
    "escape": "改用 pboot.view.markup 的 escape / Markup",
    "Markup": "改用 pboot.view.markup 的 escape / Markup",
    "url_map": "Werkzeug 路由表，改用 app.routes",
    "url_map_class": "Werkzeug 路由表，改用 app.routes",
    "url_rule_class": "Werkzeug 路由表，改用 app.routes",
    "create_url_adapter": "Werkzeug 内部实现，改用 app.url_path_for()",
    "wsgi_app": "WSGI 已不适用，直接把应用交给 ASGI 服务器",
    "dispatch_request": "由 ASGI 中间件与路由处理器接管",
    "full_dispatch_request": "由 ASGI 中间件与路由处理器接管",
    "finalize_request": "由 ASGI 中间件与路由处理器接管",
    "preprocess_request": "改用 before_request",
    "process_response": "改用 after_request",
    "do_teardown_request": "改用 teardown_request",
    "do_teardown_appcontext": "改用 teardown_appcontext",
    "make_aborter": "改用 abort() / HTTPException",
    "aborter_class": "改用 abort() / HTTPException",
    "trap_http_exception": "改用 errorhandler 直接按状态码匹配",
    "before_first_request": "Flask 2.3 已移除该装饰器",
}


class Edit:
    """一处文本替换。"""

    __slots__ = ("start", "end", "text", "note")

    def __init__(self, start: int, end: int, text: str, note: str) -> None:
        self.start = start
        self.end = end
        self.text = text
        self.note = note


class Report:
    """一个文件的改写结果。"""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.edits: list[Edit] = []
        self.manual: list[str] = []

    @property
    def changed(self) -> bool:
        return bool(self.edits)

    def note_manual(self, message: str) -> None:
        if message not in self.manual:
            self.manual.append(message)


class _Offsets:
    """把 AST 的行列位置换算成字节偏移。

    AST 的 ``col_offset`` 是 UTF-8 **字节**偏移，中文注释会让字符偏移
    和字节偏移错位，所以这里统一用字节计算。
    """

    def __init__(self, source: str) -> None:
        self.source = source
        self.data = source.encode("utf-8")
        self.starts: list[int] = []
        offset = 0
        for line in self.data.splitlines(keepends=True):
            self.starts.append(offset)
            offset += len(line)

    def index(self, line: int, col: int) -> int:
        # AST 的行号从 1 开始，列表下标从 0 开始。
        return self.starts[line - 1] + col

    def span(self, node: ast.AST) -> tuple[int, int]:
        return (
            self.index(node.lineno, node.col_offset),
            self.index(node.end_lineno, node.end_col_offset),  # type: ignore[attr-defined]
        )


class Migrator(ast.NodeVisitor):
    """把一个 Flask 模块改写成 Pboot 模块。"""

    def __init__(self, source: str, report: Report) -> None:
        self.source = source
        self.report = report
        self.offsets = _Offsets(source)
        self.module_aliases: set[str] = set()
        self.request_names: set[str] = {"request"}
        self.async_functions: set[int] = set()
        self._handled: set[int] = set()
        self._stack: list[ast.AST] = []

    def collect_module_aliases(self, tree: ast.AST) -> None:
        """先扫一遍 import，确定 flask 模块在本地叫什么。"""
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name == "flask":
                        self.module_aliases.add(alias.asname or "flask")

    # -- 工具 ------------------------------------------------------------

    def _replace(self, node: ast.AST, text: str, note: str) -> None:
        start, end = self.offsets.span(node)
        self.report.edits.append(Edit(start, end, text, note))

    def _enclosing_functions(self) -> list[ast.FunctionDef | ast.AsyncFunctionDef]:
        return [
            node
            for node in self._stack
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        ]

    def _mark_async(self) -> None:
        """把包含 ``await`` 的函数（及其所有外层函数）标记为 async。"""
        for func in self._enclosing_functions():
            self.async_functions.add(id(func))

    # -- import 处理 -----------------------------------------------------

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            if alias.name != "flask" and not alias.name.startswith("flask."):
                continue

            if alias.name == "flask":
                # import flask → import pboot
                self._replace(alias, "pboot", "import flask → import pboot")
                self.module_aliases.add("flask")
                continue

            target = MODULE_MAP.get(alias.name)
            if target is None:
                self.report.note_manual(
                    f"第 {node.lineno} 行：flask.{alias.name} 没有对应模块，请手工确认"
                )
                continue

            # 只替换模块名部分，保留 "as" 别名
            start = self.offsets.index(alias.lineno, alias.col_offset)
            self.report.edits.append(
                Edit(
                    start,
                    start + len(alias.name),
                    target,
                    f"import {alias.name} → import {target}",
                )
            )

        self.generic_visit(node)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        module = node.module or ""

        if module != "flask" and not module.startswith("flask."):
            self.generic_visit(node)
            return

        if module.startswith("flask."):
            target = MODULE_MAP.get(module)
            if target is None:
                self.report.note_manual(
                    f"第 {node.lineno} 行：{module} 没有对应模块，请手工确认"
                )
                self.generic_visit(node)
                return

            start = self.offsets.index(node.lineno, node.col_offset)
            self.report.edits.append(
                Edit(
                    start, start + len(module), target, f"from {module} → from {target}"
                )
            )
            self.generic_visit(node)
            return

        # from flask import ...
        # col_offset 指向 "from" 关键字，模块名在 "from " 之后。
        start = self.offsets.index(node.lineno, node.col_offset + len("from "))
        self.report.edits.append(
            Edit(start, start + len(module), "pboot", "from flask → from pboot")
        )

        for alias in node.names:
            original = alias.name
            renamed = NAME_MAP.get(original, original)

            if original in UNSUPPORTED_NAMES:
                self.report.note_manual(
                    f"第 {node.lineno} 行：{original} 在 Pboot 中不存在"
                    f"（{MANUAL_APIS.get(original, '请手工替换')}）"
                )
                continue

            if renamed != original:
                alias_start = self.offsets.index(alias.lineno, alias.col_offset)
                self.report.edits.append(
                    Edit(
                        alias_start,
                        alias_start + len(original),
                        renamed,
                        f"{original} → {renamed}",
                    )
                )
            elif original not in KNOWN_NAMES:
                self.report.note_manual(
                    f"第 {node.lineno} 行：pboot 顶层没有 {original}，请手工确认"
                )

        self.generic_visit(node)

    # -- 属性访问 ---------------------------------------------------------

    def visit_Attribute(self, node: ast.Attribute) -> None:
        if id(node) in self._handled:
            self.generic_visit(node)
            return

        # flask.xxx → pboot.xxx
        if (
            isinstance(node.value, ast.Name)
            and node.value.id in self.module_aliases
            and node.attr in SAFE_ATTRIBUTES
        ):
            self._replace(node.value, "pboot", f"flask.{node.attr} → pboot.{node.attr}")

        # request.<attr> → (await request.<attr>())
        if isinstance(node.value, ast.Name) and node.value.id in self.request_names:
            if node.attr in REQUEST_ATTR_REWRITES:
                replacement = REQUEST_ATTR_REWRITES[node.attr]
                self._replace(
                    node, f"({replacement})", f"request.{node.attr} → {replacement}"
                )
                self._mark_async()

                if node.attr == "json":
                    self.report.note_manual(
                        f"第 {node.lineno} 行：Flask 的 request.json 在非法 JSON 时"
                        "返回 None，Pboot 的 request.json() 会抛异常"
                    )

        self.generic_visit(node)

    def visit_Call(self, node: ast.Call) -> None:
        func = node.func

        if (
            isinstance(func, ast.Attribute)
            and isinstance(func.value, ast.Name)
            and func.value.id in self.request_names
        ):
            name = func.attr

            if name in REQUEST_METHOD_REWRITES:
                replacement = REQUEST_METHOD_REWRITES[name]
                self._replace(node, replacement, f"request.{name}() → {replacement}")
                self._mark_async()
                self._handled.add(id(func))
                self._handled.add(id(node))

                if node.args or node.keywords:
                    self.report.note_manual(
                        f"第 {node.lineno} 行：request.{name}() 带参数，"
                        "请手工确认改写结果"
                    )
                if name == "get_json" and any(
                    kw.arg == "silent" for kw in node.keywords
                ):
                    # silent=True 在 Flask 里表示「解析失败不报错，返回 None」，
                    # Pboot 的 request.json() 没有这个开关，必须让人知道语义变了。
                    self.report.note_manual(
                        f"第 {node.lineno} 行：get_json(silent=True) 的 silent 语义"
                        "没有对应项，请求体不合法时会抛异常，请手工处理"
                    )
            elif name in REQUEST_ATTR_REWRITES:
                # 已经是方法调用：request.form() → await request.form()
                replacement = REQUEST_ATTR_REWRITES[name]
                self._replace(node, replacement, f"request.{name}() → {replacement}")
                self._mark_async()
                self._handled.add(id(func))
                self._handled.add(id(node))

        # Flask(...) 迁移后是 Pboot(...)。新版本默认不再压 Flask 请求上下文，
        # 而迁移过来的应用全都依赖它（路由、钩子、session），所以这里补上。
        self._add_flask_context(node)
        self.generic_visit(node)

    def _add_flask_context(self, node: ast.Call) -> None:
        func = node.func
        name = func.id if isinstance(func, ast.Name) else None
        if name not in {"Flask", "Pboot"}:
            return
        if any(kw.arg == "flask_context" for kw in node.keywords):
            return
        start, end = self.offsets.span(node)
        close = end - 1  # 调用末尾的 ')'
        i = close - 1
        while i > start and self.source[i] in " \t\r\n":
            i -= 1
        # 最后一个实参后面已经有逗号时不能再补一个，否则 f(a, , b=1) 不合法。
        text = (
            " flask_context=True" if self.source[i] == "," else ", flask_context=True"
        )
        self.report.edits.append(
            Edit(close, close, text, "补上 flask_context=True（Flask 风格应用需要）")
        )
        self.report.note_manual(
            f"第 {node.lineno} 行：已补上 flask_context=True，"
            "纯 FastAPI 风格的应用可以删掉它换回性能"
        )

    # -- 其它 -------------------------------------------------------------

    def visit_Name(self, node: ast.Name) -> None:
        if isinstance(node.ctx, ast.Load) and node.id in {"Flask"}:
            self._replace(node, "Pboot", "Flask → Pboot")

        self.generic_visit(node)

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._stack.append(node)
        self.generic_visit(node)
        self._stack.pop()

        if id(node) in self.async_functions:
            start = self.offsets.index(node.lineno, node.col_offset)
            self.report.edits.append(
                Edit(start, start + len("def"), "async def", "函数改为 async def")
            )

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._stack.append(node)
        self.generic_visit(node)
        self._stack.pop()


def collect_manual_apis(tree: ast.AST, report: Report) -> None:
    """找出 Flask 专有 API，交给使用者手工处理。"""
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute):
            if node.attr in MANUAL_APIS and not (
                isinstance(node.value, ast.Name) and node.value.id == "flask"
            ):
                report.note_manual(
                    f"第 {node.lineno} 行：.{node.attr} —— {MANUAL_APIS[node.attr]}"
                )
        elif isinstance(node, ast.Call):
            func = node.func
            if isinstance(func, ast.Name) and func.id in {"Flask"}:
                for keyword in node.keywords:
                    if keyword.arg in {"instance_relative_config", "host", "port"}:
                        report.note_manual(
                            f"第 {node.lineno} 行：Flask(..., {keyword.arg}=...) "
                            "这个参数在 Pboot 中没有对应项，请手工确认"
                        )


def migrate_source(source: str, path: Path) -> tuple[str, Report]:
    """改写一个文件的源码，返回新源码和报告。"""
    report = Report(path)

    try:
        tree = ast.parse(source)
    except SyntaxError as exc:  # pragma: no cover - 由调用方报告
        report.note_manual(f"第 {exc.lineno} 行：语法错误，无法解析（{exc.msg}）")
        return source, report

    migrator = Migrator(source, report)
    migrator.collect_module_aliases(tree)
    migrator.visit(tree)
    collect_manual_apis(tree, report)

    if not report.edits:
        return source, report

    edits = sorted(report.edits, key=lambda edit: edit.start)
    data = migrator.offsets.data
    result = data
    for edit in reversed(edits):
        result = result[: edit.start] + edit.text.encode("utf-8") + result[edit.end :]

    return result.decode("utf-8"), report


def iter_python_files(paths: Iterable[str]) -> list[Path]:
    """展开命令行给出的路径，返回所有 Python 文件。"""
    files: list[Path] = []

    for raw in paths:
        path = Path(raw)

        if path.is_dir():
            for item in sorted(path.rglob("*.py")):
                if any(
                    part in {".venv", "venv", "__pycache__", ".git"}
                    for part in item.parts
                ):
                    continue
                files.append(item)
        elif path.suffix == ".py":
            files.append(path)

    return files


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="把 Flask 项目改写成 Pboot 项目",
    )
    parser.add_argument("paths", nargs="+", help="要处理的目录或文件")
    parser.add_argument(
        "--apply", action="store_true", help="真正写入文件（默认只报告）"
    )
    parser.add_argument("--diff", action="store_true", help="打印 diff")
    parser.add_argument(
        "--quiet", action="store_true", help="只输出汇总，不打印每个文件的明细"
    )
    args = parser.parse_args(argv)

    files = iter_python_files(args.paths)

    if not files:
        print("没有找到 Python 文件", file=sys.stderr)
        return 1

    changed_files = 0
    total_edits = 0
    manual_items: list[str] = []

    for path in files:
        source = path.read_text(encoding="utf-8")
        new_source, report = migrate_source(source, path)

        if report.changed:
            changed_files += 1
            total_edits += len(report.edits)

            if not args.quiet:
                print(f"\n=== {path} ===")
                seen: set[str] = set()
                for edit in report.edits:
                    if edit.note in seen:
                        continue
                    seen.add(edit.note)
                    print(f"  - {edit.note}")

        if args.diff and report.changed:
            diff = difflib.unified_diff(
                source.splitlines(keepends=True),
                new_source.splitlines(keepends=True),
                fromfile=str(path),
                tofile=str(path),
            )
            sys.stdout.writelines(diff)

        if report.manual:
            for item in report.manual:
                manual_items.append(f"{path}: {item}")

        if args.apply and report.changed:
            path.write_text(new_source, encoding="utf-8")

    print(
        f"\n扫描 {len(files)} 个文件，改写 {changed_files} 个文件，共 {total_edits} 处。"
    )

    if manual_items:
        print(f"\n以下 {len(manual_items)} 处需要手工确认：")
        for item in manual_items:
            print(f"  ! {item}")

    if not args.apply and changed_files:
        print("\n加 --apply 参数才会真正写入文件。")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
