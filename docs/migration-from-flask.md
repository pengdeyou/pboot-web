# 从 Flask / Pboot 3.x 迁移到 Pboot 4.x

Pboot 4.0 将框架内核从 Flask（WSGI）整体替换为 FastAPI（ASGI），
同时保留了 Pboot 3.x 的 Flask 风格 API。本文档说明两代 API 的差异与迁移方式。

想直接上手的话，看 [从 Flask 升级到 Pboot](upgrade-from-flask.md)；
本文档是更细的对照与差异说明。

## 自动迁移工具

仓库里带了一个改写工具 `tools/flask2pboot.py`，可以先把大部分机械改动做掉：

```console
$ python tools/flask2pboot.py myproject/            # 只报告，不改文件
$ python tools/flask2pboot.py --diff myproject/     # 打印 diff
$ python tools/flask2pboot.py --apply myproject/    # 真正写入
```

它会做三件事：

| 改写 | 例子 |
| --- | --- |
| import | `import flask` → `import core`，`from flask import Flask` → `from pboot-web import Pboot` |
| 请求体读取 | `request.form` → `await request.form()`，`request.get_json()` → `await request.json()` |
| 异步化 | 含有 `await` 的函数自动改成 `async def` |

改写基于 AST 定位 + 按位置替换文本，**注释和排版都会保留**。
凡是 Pboot 没有对应实现的 API（例如 `flask.escape`、`app.url_map`），
工具会单独列出来提醒手工处理，不会乱改。

工具改完不代表可以直接上线，仍要跑一遍测试。

## 兼容性是怎么保证的

Pboot 不是"看起来像 Flask"，而是**用真实的 Flask 逐项对照**：

| 手段 | 作用 |
| --- | --- |
| `tools/check_flask_api.py` | 对比 Pboot 与 Flask 的公开 API，缺一个就红 |
| `tests/test_flask_parity.py` | 同一个应用分别跑在两边，比较对外表现 |
| `tests/test_flask_migration.py` | 真实 Flask 项目被工具改写后，响应与原来逐字节一致 |

两者都在 CI 里跑，所以"Flask 兼容"这句话是被持续验证的：

```console
$ pip install flask
$ python tools/check_flask_api.py
$ pytest tests/test_flask_parity.py tests/test_flask_migration.py -q
```

已知无法兼容的部分只有一类：依赖 Werkzeug / WSGI 内部实现的 API
（`app.url_map`、`app.wsgi_app`、`app.dispatch_request` 等），
它们在 ASGI 架构下没有对应物，替代方案见 [API 速查](reference.md)。

## 核心变化

| 方面 | Pboot 3.x | Pboot 4.x |
| --- | --- | --- |
| 内核 | Flask / Werkzeug（WSGI） | Pboot kernel（ASGI） |
| 视图函数 | 同步为主 | `async def` 优先，同步函数同样可用 |
| 路径参数 | `<int:user_id>` | `<int:user_id>`（Flask 风格）或 `{user_id}`（FastAPI 风格） |
| 请求体读取 | `request.form`、`request.json` 同步属性 | `await request.form()`、`await request.json()` |
| 响应内容类型 | 字符串返回 `text/html` | `app.get` 返回 JSON；`app.route` 返回 HTML |
| 类型校验 | 无 | 声明式模型自动校验，自动生成 OpenAPI |
| 依赖注入 | 无 | `Depends()` |
| 服务器 | Werkzeug 开发服务器 | uvicorn |

## 应用创建

```python
# 3.x
from pboot import Pboot

app = Pboot(__name__)

# 4.x —— 写法不变
from pboot import Pboot

app = Pboot(__name__)
```

`Pboot` 现在同时接受 Flask 风格的构造参数与 FastAPI 的关键字参数：

```python
app = Pboot(__name__, debug=True, title="我的 API", version="1.0.0")
```

模板目录、静态目录也可以在创建时指定（和 Flask 的写法一致）：

```python
app = Pboot(
    __name__,
    template_folder="templates",
    static_folder="static",
    static_url_path="/static",
)
```

## 路由：两套风格并存

### FastAPI 风格（推荐用于 API）

```python
from pboot import Query

@app.get("/users/{user_id}")
async def show_user(user_id: int, q: str | None = Query(None)):
    return {"user_id": user_id, "q": q}
```

* 路径参数用 `{}`，类型由注解决定
* 返回值自动序列化为 JSON
* 自动进入 OpenAPI 文档

### Flask 风格（适合页面与模板）

```python
@app.route("/users/<int:user_id>")
async def show_user(user_id):
    return f"User {user_id}"
```

* 路径参数用 `<>`，直接作为函数关键字参数
* 返回字符串即为 `text/html`，返回 `dict` 即为 JSON
* 返回 `(body, status)`、`(body, status, headers)` 可自定义状态码与响应头

> 判定规则很直白：路径里出现 `<>` 就按 Flask 风格注册，否则按 FastAPI 风格注册。
> 同一个应用里两种风格可以混用。

## 上下文与会话

上下文的语义没有变化：

```python
from pboot import g, request, session, current_app
```

区别在于请求体是异步读取的：

```python
@app.post("/submit")
async def submit():
    data = await request.json()      # 3.x: request.json
    form = await request.form()      # 3.x: request.form
    return {"ok": True}
```

会话仍然是签名 Cookie，`session["user"] = "x"` 的写法完全一致。

## 蓝图

```python
from pboot import Blueprint

bp = Blueprint("api", __name__, url_prefix="/api")

@bp.get("/ping")
async def ping():
    return {"msg": "pong"}

app.register_blueprint(bp)
```

蓝图支持嵌套（`parent.register_blueprint(child)`）、`before_request` /
`after_request` / `context_processor` / `errorhandler` 等钩子。

## 模板

```python
from pboot import render_template

@app.route("/hello/<name>")
async def hello(name):
    return render_template("hello.html", name=name)
```

Jinja 环境、模板过滤器、模板全局变量、`context_processor` 的用法保持不变。

## 错误处理

```python
@app.errorhandler(404)
async def not_found(exc):
    return {"error": "not found"}, 404
```

`abort(404)`、`abort(400, "错误信息")` 同样可用。

## 测试

```python
def test_index():
    client = app.test_client()
    resp = client.get("/")
    assert resp.status_code == 200
    assert resp.data == b"ok"
```

测试客户端保留了 Flask 风格的 `.data`、`.status_code`、`.headers`、`.json()`，
底层由 pboot 的进程内测试客户端（httpx）实现。

测试客户端和 Flask 一样**默认不跟随重定向**，
想跟随就加 `follow_redirects=True`：

```python
resp = client.get("/login")
assert resp.status_code == 302

resp = client.get("/login", follow_redirects=True)
assert resp.status_code == 200
```

## 命令行

```console
$ pboot-web --app myapp run --port 8000
$ pboot-web --app myapp routes
$ pboot-web --app myapp shell
```

`run` 命令使用 uvicorn 启动 ASGI 服务，需要安装 `pboot-web[standard]`。

## 需要注意的差异清单

1. **请求体异步读取**：`await request.form()` / `await request.json()` /
   `await request.files()` / `await request.values()`。
2. **`request.values` 是方法**：`await request.values()`。
3. **静态目录**：默认挂载在 `/static`，需要 `static` 目录存在于应用根目录；
   `url_for("static", filename="style.css")` 与 Flask 一致，返回 `/static/style.css`。
4. **同步视图函数仍可用**，但会在线程池中执行，不要在里面做阻塞的异步操作。
5. **中间件**：使用 `app.middleware("http")` 写法。
6. **`app.root_path`** 保持 ASGI 语义（挂载路径），应用所在目录请用 `app.app_root_path`。
7. **`send_file` 默认是内联展示**（Flask 语义），要下载请传 `as_attachment=True`；
   第一个参数也可以是文件对象，用于把实时生成的数据导出成 CSV 之类的文件。
8. **上传的文件在请求结束时会被关闭**，不需要自己 `close()`。
