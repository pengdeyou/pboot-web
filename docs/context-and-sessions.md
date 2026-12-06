# 上下文与会话

## 先决定要不要请求上下文

Flask 风格的请求上下文是**按需开启**的，因为它每请求要多花约 11 µs：

```python
app = Pboot(__name__)                     # 默认不开：`@app.get`、`Depends` 照常可用
app = Pboot(__name__, flask_context=True)  # 需要 request 代理、g、钩子、session 时
```

不开的时候 `pboot.web.request`、`g`、`session`、`before_request`/`after_request`、
蓝图和 `@app.route` 都不可用，注册它们会直接抛 `RuntimeError`，不会留到线上
才出问题。

## 应用上下文

应用上下文里放着当前应用与全局对象。请求处理期间会自动压栈，
也可以手动压栈：

```python
from pboot import current_app, has_app_context

with app.app_context():
    current_app.name
```

`has_app_context()` 判断当前有没有应用上下文。

## 请求上下文

请求上下文里额外放着当前请求与会话：

```python
from pboot import has_request_context, request, session

if has_request_context():
    request.path
    session.get("user")
```

也可以手动构造：

```python
with app.test_request_context("/items?q=1"):
    ...
```

## `g`

`g` 是请求级别的命名空间，用来在请求处理过程中传递数据：

```python
from pboot import g


@app.before_request
async def load_user():
    g.user = await current_user()
```

`g` 在每个请求里都是全新的，不会跨请求泄漏。

## 请求对象

```python
@app.route("/items", methods=["POST"])
async def create():
    data = await request.json()      # 解析 JSON 请求体
    form = await request.form()      # 解析表单
    values = await request.values()  # 查询参数 + 表单
    body = await request.body()      # 原始字节
```

常用属性：

| 属性 | 说明 |
| --- | --- |
| `request.method` | 请求方法 |
| `request.path` | 路径 |
| `request.url` | 完整 URL |
| `request.args` | 查询参数（等价于 `query_params`） |
| `request.headers` | 请求头 |
| `request.cookies` | Cookie |
| `request.endpoint` | 匹配到的端点名 |
| `request.blueprint` | 匹配到的蓝图名 |
| `request.view_args` | 路径参数 |
| `request.remote_addr` | 客户端 IP |

## 会话

会话是签名过的 Cookie，默认名字是 `session`。要使用它需要设置密钥：

```python
app.config["SECRET_KEY"] = "your-secret"
```

使用：

```python
from pboot import session


@app.route("/login", methods=["POST"])
async def login():
    session["user"] = "alice"
    return "ok"


@app.route("/me")
async def me():
    return session.get("user", "anonymous")
```

常用配置：

| 配置 | 默认值 | 说明 |
| --- | --- | --- |
| `SESSION_COOKIE_NAME` | `session` | Cookie 名 |
| `SESSION_COOKIE_PATH` | `/` | Cookie 路径 |
| `SESSION_COOKIE_SECURE` | `False` | 只在 HTTPS 下发送 |
| `SESSION_COOKIE_HTTPONLY` | `True` | 禁止 JavaScript 读取 |
| `SESSION_COOKIE_SAMESITE` | `None` | 跨站策略 |
| `PERMANENT_SESSION_LIFETIME` | 31 天 | 永久会话有效期 |

标记为永久会话：

```python
session.permanent = True
```

## 消息闪存

闪存消息存放在会话里，读取一次后清空，常用于「提交成功后跳转到列表页」：

```python
from pboot import flash, get_flashed_messages


@app.route("/submit", methods=["POST"])
async def submit():
    flash("提交成功")
    return redirect("/")


@app.route("/")
async def index():
    messages = get_flashed_messages()
    messages = get_flashed_messages(with_categories=True)  # 带分类
    return render_template("index.html", messages=messages)
```

## 请求钩子

```python
@app.before_request
async def before():
    """请求处理前执行，返回非 None 会短路响应。"""


@app.after_request
async def after(response):
    """响应生成后执行，可以修改响应头。"""
    response.headers["X-Frame-Options"] = "DENY"
    return response


@app.teardown_request
async def teardown(exc=None):
    """请求结束后执行。"""


@app.teardown_appcontext
async def teardown_app(exc=None):
    """应用上下文结束后执行。"""
```

蓝图可以注册自己的钩子，只对该蓝图的路由生效：

```python
bp.before_request
bp.after_request
```

也可以注册应用级的：

```python
bp.before_app_request
bp.after_app_request
```

## 单个请求的响应修改

```python
from pboot import after_this_request


@app.route("/")
async def index():
    @after_this_request
    def add_header(response):
        response.headers["X-Extra"] = "1"

    return "ok"
```

## 信号

```python
from pboot.web.signals import request_started, request_finished


@request_started.connect
def on_started(sender, **extra):
    ...
```

内置信号：`request_started`、`request_finished`、`request_tearing_down`、
`got_request_exception`、`appcontext_pushed`、`appcontext_popped`、
`appcontext_tearing_down`、`template_rendered`、`before_render_template`、
`message_flashed`。
