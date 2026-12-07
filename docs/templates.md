# 模板

Pboot 用自带的模板引擎 `pboot.view` 渲染模板，模板目录默认是应用根目录下的 `templates/`。

从 Jinja2 过来的项目看 [从 Jinja2 迁移](migration-from-jinja2.md)：模板文件不用改，换 import 即可。

## 渲染

```python
from pboot import render_template


@app.route("/hello/<name>")
async def hello(name):
    return render_template("hello.html", name=name)
```

也可以渲染字符串：

```python
from pboot import render_template_string

render_template_string("Hello {{ name }}", name="Pboot")
```

## 模板上下文

模板里默认可用：

| 变量 | 说明 |
| --- | --- |
| `request` | 当前请求 |
| `session` | 当前会话 |
| `g` | 请求级别的命名空间 |
| `config` | 应用配置 |
| `url_for()` | 反向生成 URL |
| `get_flashed_messages()` | 读取闪存消息 |

注册额外的上下文变量：

```python
@app.context_processor
def inject():
    return {"current_user": "alice"}
```

## 过滤器与全局变量

```python
@app.template_filter("shout")
def shout(value):
    return value.upper()


@app.template_test("even")
def is_even(value):
    return value % 2 == 0


@app.template_global("now")
def now():
    return datetime.now()
```

也可以直接用模板引擎的装饰器（``pboot.view`` 是 pboot-web 自带的模板引擎）：

```python
from pboot.view import pass_environment

app.jinja_env.filters["shout"] = shout
```

## 自动转义

`.html`、`.htm`、`.xml`、`.xhtml` 结尾的模板默认开启自动转义，
避免 XSS。需要渲染原始 HTML 时用 `Markup`：

```python
from pboot.view.markup import Markup

render_template("index.html", content=Markup("<b>hi</b>"))
```

## 蓝图模板

蓝图可以带自己的模板目录，渲染时优先查找：

```python
bp = Blueprint("blog", __name__, template_folder="templates")
```

蓝图模板目录里的模板可以直接用名字渲染，渲染时会按
「蓝图 → 应用」的顺序查找。

## 调试模板找不到的问题

打开配置后，模板找不到时会打印每个加载器的查找过程：

```python
app.config["EXPLAIN_TEMPLATE_LOADING"] = True
```

## 流式渲染

```python
from pboot import stream_template


@app.route("/stream")
async def stream():
    return stream_template("big.html", rows=rows)
```

## 模板类

也可以直接用 `Jinja2Templates`：

```python
from pboot import Jinja2Templates, Request

templates = Jinja2Templates(directory="templates")


@app.get("/items")
async def items(request: Request):
    # request 放第一位；老的 ("items.html", {"request": ...}) 写法会报 TypeError
    return templates.TemplateResponse(request, "items.html", {"items": []})
```
