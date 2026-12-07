# 从 Jinja2 迁移

`pboot.view` 是同源码谱系的模板引擎，语法、过滤器、扩展、`Environment` 参数一字不差：
同一份模板在 Jinja2 3.1 与 `pboot.view` 上渲染出来是**逐字节相同**的结果。所以迁移不用
碰模板文件，只用换 import、换 `Markup` 的来源，再决定在 pboot 应用里怎么拿到环境。

## 一、换 import

| Jinja2 | Pboot |
| --- | --- |
| `from jinja2 import Environment, Template` | `from pboot.view import Environment, Template` |
| `from jinja2 import FileSystemLoader, PackageLoader, DictLoader, ChoiceLoader, PrefixLoader, FunctionLoader, ModuleLoader, BaseLoader` | `from pboot.view import ...`，名字全在 |
| `from jinja2 import select_autoescape, pass_context, pass_environment, pass_eval_context, clear_caches, is_undefined, Undefined, StrictUndefined, ChainableUndefined, DebugUndefined, make_logging_undefined` | `from pboot.view import ...`，名字全在 |
| `from jinja2 import TemplateNotFound, TemplateSyntaxError, UndefinedError, TemplateAssertionError, TemplateRuntimeError, TemplatesNotFound` | `from pboot.view import ...`，异常类型同名 |
| `from jinja2 import BytecodeCache, FileSystemBytecodeCache, MemcachedBytecodeCache` | `from pboot.view import ...` |
| `from jinja2.sandbox import SandboxedEnvironment, ImmutableSandboxedEnvironment` | `from pboot.view.sandbox import ...` |
| `from jinja2.nativetypes import NativeEnvironment` | `from pboot.view.nativetypes import NativeEnvironment` |
| `from jinja2.meta import find_undeclared_variables` | `from pboot.view.meta import find_undeclared_variables` |
| `from jinja2.ext import do, i18n, loopcontrols, debug` | `from pboot.view.ext import ...` |
| `from markupsafe import Markup, escape, soft_str` | `from pboot.view.markup import ...` |

顶层公开名字是一个超集：把 `jinja2` 换成 `pboot.view` 之后，`dir()` 里能用的东西一个不少，
只多出一个 `markup` 子模块。

扩展还有一种写法是字符串，同样要改——包里已经没有 `jinja2` 了，启动时会 `ImportError`：

```python
# 之前
env = Environment(extensions=["jinja2.ext.i18n"])
# 之后
env = Environment(extensions=["pboot.view.ext.i18n"])
```

## 二、不用再装 MarkupSafe

转义和 `Markup` 类型都做进引擎里了，`pboot.view` 没有第三方运行时依赖。

两边靠 `__html__` 协议互通，所以混着用不会二次转义：

```python
from markupsafe import Markup as JMarkup
from pboot.view.markup import Markup

# 传进来：仍然按 HTML 原样输出
render("<p>{{ x }}</p>", x=JMarkup("<b>hi</b>"))   # -> <p><b>hi</b></p>
```

反方向要注意：`isinstance(pboot.view.markup.Markup("x"), markupsafe.Markup)` 是 `False`。
库里如果拿 `isinstance(..., Markup)` 判断「这段是安全的 HTML」，把类型换成
`pboot.view.markup.Markup` 再判断，或者干脆只认 `hasattr(x, "__html__")`。

`Markup` 的格式化语义不变，插进去的参数会被转义：

```python
Markup("<b>%s</b>") % "<i>"     # -> <b>&lt;i&gt;</b>
```

## 三、模板本身不用改

实测口径（Jinja2 3.1.6 对比 `pboot.view`）：同一份含 `{% macro %}`、`loop.cycle`、
空白控制、`filesizeformat` / `urlencode` / `sort` 的模板，两边渲染结果字符串完全相等。

| 项目 | 结果 |
| --- | --- |
| `env.filters` 键集合 | 完全一致 |
| `env.tests` 键集合 | 完全一致 |
| `env.globals` 键集合 | 完全一致 |
| `Environment.__init__` 参数 | 完全一致（含 `enable_async`、`bytecode_cache`、`trim_blocks`、`undefined`） |
| `Template.__init__` 参数 | 完全一致 |
| 语法错误 / 运行时异常类型与文案 | 一致（`TemplateSyntaxError: Expected an expression, got 'end of statement block'`） |
| 异步渲染 | `enable_async=True` + `render_async()` 都在 |
| sandbox / nativetypes / meta / i18n / do / loopcontrols / debug | 都在 |

## 四、字节码缓存会重建一次

`FileSystemBytecodeCache` 的文件名从 `__jinja2_<hash>.cache` 变成 `__view_<hash>.cache`，
升级后第一次请求会重新编译模板（一次性开销），旧的 `__jinja2_*.cache` 可以直接删。

## 五、在 pboot 应用里怎么拿环境

**推荐用 `render_template`**，它会自动注入 `request`、`session`、`g`、`config`、`url_for()`、
`get_flashed_messages()`，也会按「蓝图 → 应用」的顺序找模板：

```python
from pboot import render_template


@app.route("/hello/<name>")
async def hello(name):
    return render_template("hello.html", name=name)
```

三条硬约束，踩了就报错：

1. **应用要开 `flask_context=True`。** `render_template` 内部走 `current_app`，FastAPI 风格
   的纯 ASGI 应用里没有应用上下文，实测直接 `RuntimeError: Working outside of application
   context`。模板相关的一切（`app.jinja_env`、`url_for`、闪存消息）都依赖它。
2. **不要自己 `Environment(loader=...)` 再交给视图。** 那样既没有上面的全局变量，也不会
   自动挂蓝图目录。要定制就改 `app.jinja_env`（加过滤器、全局变量），或者覆盖
   `app.create_jinja_environment()`。
3. **`template_folder` 默认是 `templates/`**，相对应用根目录；蓝图各自的 `template_folder`
   会自动参与查找。

自动转义策略与 Flask 一致：`.html`、`.htm`、`.xml`、`.xhtml` 开，其它关。要改就重写
`app.select_jinja_autoescape()`。

直接拿环境也行，只是没有应用上下文时 `render()` 里的 `url_for` 之类用不了：

```python
tpl = app.jinja_env.get_template("hello.html")
html = tpl.render(name="ann")
```

`Jinja2Templates` 的用法和 Starlette 新版一致，`request` 放第一位：

```python
from pboot import Jinja2Templates, Request

templates = Jinja2Templates(directory="templates")


@app.get("/items")
async def items(request: Request):
    return templates.TemplateResponse(request, "items.html", {"items": []})
```

Starlette 老写法 `TemplateResponse("items.html", {"request": request})` 在这里会抛
`TypeError: unhashable type: 'dict'`——模板名位置收到的是 dict。

## 六、流式渲染

`stream_template()` 返回的是 async generator。**Flask 风格路由可以裸返回**，框架会把它
当流式响应发出去；**FastAPI 风格路由（`@app.get`）不行**，它会先去试 JSON 编码：

```console
ValueError: 'async_generator' object is not iterable
```

包一层响应对象在两种风格里都对，还能顺手给上 `content-type`：

```python
from pboot import stream_template
from pboot.web.responses import StreamingResponse


@app.route("/big")
async def big():
    return StreamingResponse(
        stream_template("big.html", rows=rows), media_type="text/html"
    )
```

两点实际行为值得知道：

- `stream_template()` 自己只 `yield` 一次（模板渲染完再发），不是增量渲染。真要边渲染边发，
  用模板对象的 `generate()` 逐块产出：

```python
@app.route("/big")
async def big():
    tpl = app.jinja_env.get_template("big.html")
    return StreamingResponse(tpl.generate(rows=rows), media_type="text/html")
```

- FastAPI 风格路由里裸返回 `tpl.generate()`（同步生成器）不会报错，但会被编码成 JSON 数组
  ——实测响应体是 `["<li>","3","</li>"]`、`content-type: application/json`。同步生成器能分块
  的前提是视图按 Flask 风格注册。

## 七、性能

冷导入（同一解释器，7 次中位数）：`pboot.view` 约 120 ms，`jinja2` 约 139 ms，差的是一个
`markupsafe`。pboot-web 自己更省一层：`import pboot` 不会拉起模板引擎，第一次真正渲染时
才导入（约 40 ms），只跑 API 的进程不付这份钱。

## 八、检查清单

- [ ] `grep -rn "jinja2" .` 清零：`from jinja2 ...`、`"jinja2.ext.*"` 扩展名、`markupsafe` 的
      `Markup`/`escape` 导入都算。
- [ ] `isinstance(x, markupsafe.Markup)` 的判断改成 `pboot.view.markup.Markup` 或 `__html__`。
- [ ] 应用能拿到应用上下文（`Pboot(..., flask_context=True)`），否则 `render_template` 直接报错。
- [ ] 删掉自己搭的 `Environment`，改用 `app.jinja_env` / `render_template`，确认蓝图模板目录
      与 `url_for` 还正常。
- [ ] `Jinja2Templates.TemplateResponse` 换成 `(request, name, context)` 顺序。
- [ ] 流式页面的返回值包上 `StreamingResponse`，并给了 `media_type`。
- [ ] 升级后首次部署允许模板重编译，清掉旧的 `__jinja2_*.cache`。
