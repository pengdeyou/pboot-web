# 代码结构

Pboot 的源码只有两类东西：**公开面** 和 **内部实现**。公开面就是 `pboot-web` 包的
`__init__.py`（`from pboot-web import Pboot`），内部实现都在 `pboot.web` 里；
`pboot.kernel`、`pboot.validator`、`pboot.view` 是三个独立发行的自研组件。

```
src/pboot/web/
├── __init__.py          # 框架本体的名字出口（对外由 pboot-web/__init__.py 再导出）
├── app.py               # Pboot 应用对象（Flask 的 flask.app 对位）
├── cli.py               # 命令行（pboot.web.cli）
├── exceptions.py routing.py params.py param_functions.py
├── requests.py responses.py datastructures.py websockets.py sse.py
├── staticfiles.py testclient.py testing.py encoders.py types.py typing.py
├── concurrency.py background.py views.py
├── config.py ctx.py globals.py helpers.py blueprints.py sessions.py
├── signals.py templating.py wrappers.py logging.py debughelpers.py
├── middleware/ security/ openapi/ telemetry/ json/ dependencies/ _compat/
└── _internal/           # 内部实现，不构成兼容承诺
```

## 三条规则

**一、根目录的文件名就是导入契约。** 根目录每一个模块都对应一个别人认识的名字：
要么与 Flask 对位（`pboot.web.config`、`pboot.web.globals`、`pboot.web.blueprints`、
`pboot.web.sessions`…），要么与 FastAPI 的模块划分对位（`pboot.web.routing`、
`pboot.web.responses`、`pboot.web.datastructures`…）。两者都是给用户写的代码用，
所以它们留在根目录，且不轻易改名。

**二、`_internal/` 里的东西随时可变。** 引擎实现（`applications`、`flask_compat`、
`utils`、`exception_handlers`）、Werkzeug 的替代品（`local`、`importer`、
`structures`）、限流与限额（`body_limit`、`form_limits`）、模板实现（`jinja`）、
版本号（`version`）、以及 3.x 的 `sansio` 兼容别名，都在这里。它们的模块名可以在
任何小版本里调整，不构成兼容承诺。

**三、跨层只用绝对导入。** 从 `_internal/` 往外引用一律写
`from pboot.web.routing import …`，不写相对路径，读代码时不用数点。

## 什么时候该放哪

| 你要加的东西 | 放哪 |
| --- | --- |
| 用户会 `import` 的新模块（新协议对象、新响应类型） | 根目录，并在 `__init__.py` 导出 |
| 现有模块的实现细节、辅助函数 | 已有模块内部，或 `_internal/` |
| 新的中间件 | `middleware/` |
| 新的安全方案 | `security/` |
| OpenAPI 相关模型与文档页 | `openapi/` |
| 遥测（OpenTelemetry） | `telemetry/` |
| 校验层版本差异的适配 | `_compat/` |

判断标准很简单：**用户会写这行 import 吗？** 会，就放根目录；不会，就放 `_internal/`。

## 从旧版本迁移路径

4.3.x 里这些模块曾在根目录，现在移进了 `_internal/`。按表替换即可，
名字本身没变。

| 旧路径 | 新路径 |
| --- | --- |
| `pboot.web.applications` | `pboot.web._internal.applications` |
| `pboot.web.compat` | `pboot.web._internal.flask_compat` |
| `pboot.web.utils` | `pboot.web._internal.utils` |
| `pboot.web.exception_handlers` | `pboot.web._internal.exception_handlers` |
| `pboot.web.logger` | `pboot.web._internal.logger` |
| `pboot.web._datastructures` | `pboot.web._internal.structures` |
| `pboot.web._local` | `pboot.web._internal.local` |
| `pboot.web._import` | `pboot.web._internal.importer` |
| `pboot.web._version` | `pboot.web._internal.version` |
| `pboot.web._body_limit` | `pboot.web._internal.body_limit` |
| `pboot.web._form_limits` | `pboot.web._internal.form_limits` |
| `pboot.web._templating_impl` | `pboot.web._internal.jinja` |
| `pboot.web.sansio.*` | `pboot.web._internal.sansio.*` |

两条建议：

- 这些路径本来就不是给人用的。真正需要的东西基本都在 `from pboot-web import …` 里，
  先查 `core/__init__.py` 有没有导出，能用就别引模块。
- 迁移时直接全局搜索 `from pboot.web.` 和 `import core.`，命中上表的就替换；
  没命中的说明是公开路径，不用动。
