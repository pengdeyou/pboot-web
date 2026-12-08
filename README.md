<div align="center">
  <img src="docs/_static/pboot-logo.svg" alt="Pboot" height="140">
</div>

# pboot-web

**pboot-web** 是一个 ASGI / RSGI Web 应用框架：一套代码同时提供
**Flask 风格的同步直觉**（上下文、蓝图、模板、会话、信号、CLI）与
**FastAPI 风格的类型驱动**（参数校验、依赖注入、自动 OpenAPI）。

| 事实 | 值 |
| --- | --- |
| 导入包 | `pboot`（框架本体在 `pboot.web`） |
| 版本 | 7.2.2 |
| Python | >= 3.11 |
| 运行时依赖 | `pboot-kernel`、`pboot-validator`、`pboot-view`、`pboot-aio`、`pboot-typing`、`pboot-cli` |
| 服务器 | `pboot>=7.0.2`（Rust，RSGI 原生接口）或 uvicorn（ASGI） |
| 许可 | BSD-3-Clause |

## 在 pboot 栈中的位置

```
pboot-typing → pboot-aio → pboot-kernel → pboot-web
                              ↑              ↑
                       pboot-view      pboot-validator
                                             ↑
                                  pboot-validator-core (Rust)

pboot-server（Rust 运行时）── 可直接跑 pboot.web 的 __rsgi__
pboot-cli    ── 提供 pboot-web 命令
pboot-pbatis ── 可选：数据访问层
pboot-gateway── 可选：网关组件
```

九个包共用一个顶层命名空间 `pboot`，不存在 `import flask` 与 `import pboot` 并存时的符号冲突，
也不会被项目里同名的局部变量遮蔽。

## 安装

```console
$ pip install -U pboot-web          # 框架
$ pip install -U "pboot-web[standard]"   # 框架 + pboot 服务器 + httpx + email-validator
```

可选 extras：

| extra | 作用 |
| --- | --- |
| `standard` | `uvicorn[standard]`、`httpx`、`email-validator` |
| `rsgi` | `pboot` 服务器（`pboot-web run` 默认走它） |
| `dotenv` | 加载 `.pbootenv` / `.env` |
| `otel` | OpenTelemetry 中间件 |

## 快速开始

```python
from pboot import Pboot

app = Pboot(__name__)


@app.get("/")
async def hello():
    return "Hello, Pboot!"
```

```console
$ pboot-web run
  * Running on http://127.0.0.1:8000/
```

改动即重载：`pboot-web run --reload`。多进程：`--workers 4`。

> 注意：**视图函数一律是 `async def`**。同步函数也能注册，但会在事件循环里直接执行，
> 阻塞整个 worker——需要跑阻塞代码请用 `await pboot.aio.to_thread.run_sync(...)`。

## 两种路由风格

### FastAPI 风格：类型驱动

```python
from pboot import Pboot, Depends, Header, Query

app = Pboot(__name__)


def get_token(x_token: str = Header(...)) -> str:
    return x_token


@app.get("/users/{user_id}")
async def show_user(
    user_id: int,
    q: str | None = Query(None, max_length=50),
    token: str = Depends(get_token),
):
    return {"user_id": user_id, "q": q, "token": token}
```

- 路径参数、查询参数、请求体、Header、Cookie、Form、File 都由类型标注驱动校验。
- 校验失败返回 **422**，结构是 `{"detail": [{"type", "loc", "msg", "input", "ctx"}]}`。
- `Header(...)` 表示必填，缺失就是 422；默认值写法 `Header("x")` 即选填。
- `Depends()` 支持嵌套依赖、`yield` 依赖（退出时清理）、`Security()` 组合鉴权。
- 返回值可以是 `dict` / `list` / `BaseModel` / `Response`；`dict` 与模型自动 JSON 化。

### Flask 风格：需要显式开启

```python
from pboot import Pboot

app = Pboot(__name__, flask_context=True)   # ← 关键


@app.route("/users/<int:user_id>")
async def show_user(user_id: int):
    return f"User {user_id}"
```

`flask_context=True` 才会挂上请求上下文代理，`@app.route`、`before_request`、`session`、
`flash`、`render_template`、`url_for`、蓝图才可用。**默认 `False`**：不付上下文的开销
（开启后每请求约多 11 µs），也避免同一应用里两种语义混着用。

未开启时注册 Flask 风格路由会立刻报错，而不是运行时静默失效：

```
RuntimeError: add_url_rule() needs the Flask request context.
Create the application with Pboot(flask_context=True) to use Flask-style routes,
request hooks and sessions.
```

两种风格可以在同一个应用里共存（开启 `flask_context=True` 后），但**同一个路由只用一种**。
FastAPI 风格的路由会进 OpenAPI，Flask 风格的不会。

## 响应类型

| 返回 | 结果 |
| --- | --- |
| `str`（FastAPI 风格路由） | `application/json`，即 JSON 字符串 `"hello"` |
| `str`（Flask 风格路由） | `text/html; charset=utf-8` |
| `dict` / `list` | `application/json`（FastAPI 风格不带结尾换行，Flask 风格带 `\n`） |
| `Response` / `JSONResponse` / `HTMLResponse` / `PlainTextResponse` | 原样发送 |
| `BaseModel` | 按模型序列化 |
| 生成器（`yield`） | JSONL 流，`application/jsonl`，每行一个 JSON |
| `response_class=EventSourceResponse` + `yield ServerSentEvent(...)` | SSE，`text/event-stream` |
| `send_file()` / `send_from_directory()` | 文件下载，带 `Range` 与 ETag |

想让 FastAPI 风格路由返回纯文本，显式写 `PlainTextResponse("hello")`——直接 `return "hello"`
拿到的是带引号的 JSON 字符串，这是最容易踩的响应差异之一。

`redirect()` 默认 **302**（不是 FastAPI 的 307）；`abort(404)` 返回 HTML 错误页，
未匹配路由的 404 是 `{"detail": "Not Found"}`。

## 流式与 SSE

```python
from pboot import Pboot, EventSourceResponse, ServerSentEvent

app = Pboot(__name__)


@app.get("/ticks", response_class=EventSourceResponse)
async def ticks():
    for i in range(3):
        yield ServerSentEvent(data=f"tick {i}", event="tick", id=str(i))


@app.get("/rows")
async def rows():
    for i in range(3):
        yield {"i": i}          # JSONL，一行一条
```

一个常见坑：`EventSourceResponse(gen())` 这样**返回**响应对象不成立——路由层会把生成器
当普通值处理，报 `'generator' object has no attribute 'encode'`。正确写法只有上面这种
"在端点里 `yield` + `response_class`"。

## WebSocket

```python
from pboot import Pboot, WebSocket

app = Pboot(__name__)


@app.websocket("/ws")
async def ws(sock: WebSocket):
    await sock.accept()
    while True:
        msg = await sock.receive_text()
        await sock.send_text(msg.upper())
```

`WebSocketDisconnect` 在客户端断开时抛出；`sock.close(code)` 主动关闭。
`pboot` 服务器原生支持 WebSocket，不需要额外进程。

## 中间件、钩子与异常

```python
from pboot import Pboot, Response, jsonify

app = Pboot(__name__, flask_context=True)


@app.before_request
async def require_login():
    if request.path.startswith("/admin"):
        return redirect("/login")     # 返回响应即短路


@app.after_request
async def add_header(resp: Response) -> Response:
    resp.headers["x-app"] = "pboot"
    return resp


@app.errorhandler(404)
async def not_found(e):
    return jsonify(error="not found"), 404
```

- ASGI 中间件：`app.add_middleware(MiddlewareClass, **opts)`，或构造时传 `middleware=[...]`。
  自带 CORS、GZip、TrustedHost、HTTPSRedirect、Session、Authentication、请求体限制、OTel。
- 钩子：`before_request` / `after_request` / `teardown_request` / `teardown_appcontext`
  （Flask 风格，需 `flask_context=True`）。
- 启动/关闭：`@app.on_event("startup")` / `"shutdown"`，或 ASGI `lifespan`。
- 异常：`@app.errorhandler(404)`、`@app.errorhandler(HTTPException)`、
  `@app.exception_handler(MyError)`（类型匹配）；未处理异常在 `debug=True` 时返回 traceback 页面。

## 上下文、会话与信号

`g`、`request`、`session`、`current_app` 是上下文代理，绑定当前请求/应用：

```python
from pboot import g, session, request


@app.before_request
async def load_user():
    g.user = lookup(request.cookies.get("uid"))


@app.get("/me")
async def me():
    return {"user": g.user, "visits": session.get("visits", 0)}
```

- 会话是**签名 Cookie**（`SecureCookieSessionInterface`），设置 `SECRET_KEY` 后写入 `session`
  在请求结束自动回写；`permanent` 控制是否带 `Expires`。
- `flash()` / `get_flashed_messages()` 需要会话。
- 信号：`request_started`、`request_finished`、`got_request_exception`、`appcontext_pushed`、
  `template_rendered`、`message_flashed` 等，`@signal.connect` 订阅，用于埋点与审计。
- 异步上下文不会跨任务泄漏：`copy_current_request_context()` 显式携带，`after_this_request()` 就地挂钩。

## 模板

```python
from pboot import Pboot, render_template

app = Pboot(__name__)          # 默认从 ./templates 找


@app.get("/hello/{name}")
async def hello(name: str):
    return render_template("hello.html", name=name)
```

模板引擎是 [pboot-view](https://gitee.com/pboot-org/pboot-view)（Jinja 兼容语法）。
`app.jinja_env`、`@app.template_filter`、`@app.template_global` 注册扩展；
蓝图可带自己的 `template_folder`，`render_template` 按注册顺序查找。

> 引擎的异步支持有限：协程函数在 `{{ }}` 中会被自动 await，但模板语法不支持
> `await` / `async for` 关键字。

## 蓝图

```python
from pboot import Blueprint

bp = Blueprint("api", __name__, url_prefix="/api")


@bp.get("/ping")
async def ping():
    return {"msg": "pong"}


@bp.route("/hello/<name>")
async def hello(name):
    return f"Hello {name}"


app.register_blueprint(bp)
```

蓝图支持嵌套（`bp.register_blueprint(child)`）、`before_app_request`、
`before_app_first_request`、`/` 前缀归一。路由名是 `蓝图名.端点名`，`url_for("api.ping")`。

## 静态文件

- 构造时 `static_folder="static"`（默认）→ 自动挂到 `/static/`，优先于同前缀的 `mount()`。
- `static_folder=None` 关掉自动挂载，自己挂：`app.mount("/assets", StaticFiles(directory="public"))`，
  `StaticFiles` 从 `pboot.web.staticfiles`（或 `pboot.kernel.staticfiles`）导入。
- 生产环境建议交给 `pboot` 服务器的 `--static-path-route` / `--static-path-mount`，
  由 Rust 侧直接发文件，不经过 Python。

## OpenAPI

FastAPI 风格的路由自动进文档：`GET /openapi.json` 是 schema，`GET /docs` 是可交互页面
（`/redoc` 也可用）。`Depends`、`Query(description=...)`、`Field(title=...)`、
`pboot.typing.Doc` 都会反映到文档里；`include_in_schema=False` 可隐藏某个路由。

```python
@app.get("/items/{item_id}", tags=["items"], summary="取一件商品")
async def get_item(item_id: int) -> Item: ...
```

## 配置

```python
app.config["SECRET_KEY"] = "change-me"
app.config.from_mapping(DEBUG=True)
app.config.from_object("myproject.settings")
app.config.from_envvar("MY_SETTINGS")
```

| 环境变量 | 说明 |
| --- | --- |
| `PBOOT_APP` | 应用或工厂函数（等价 `--app`） |
| `PBOOT_DEBUG` | 开启调试 |
| `PBOOT_SKIP_DOTENV` | 跳过 `.pbootenv` / `.env` 加载 |

端口与主机用 `--host` / `--port` 指定；配置对象是大小写不敏感的 dict 子类，
`SECRET_KEY`、`SESSION_COOKIE_*`、`MAX_CONTENT_LENGTH`、`PREFERRED_URL_SCHEME` 等键沿用 Flask 语义。

## 命令行

```console
$ pboot-web --help
$ pboot-web run --host 0.0.0.0 --port 8080 --reload
$ pboot-web run --interface asgi --workers 4 --access-log
$ pboot-web routes --sort rule
$ pboot-web shell
```

```python
@app.cli.command()
def seed():
    """填充种子数据。"""
```

`run` 的选项：`--host`、`--port`、`--reload`、`--workers`、`--root-path`、
`--interface {rsgi,asgi,wsgi}`、`--runtime-threads`、`--access-log`。
默认 `rsgi`（pboot 服务器的原生接口）；没装 `pboot` 时 ASGI 档回退 `uvicorn`。

## 测试

```python
from pboot import Pboot

app = Pboot(__name__)


@app.get("/")
async def index():
    return "ok"


def test_index():
    client = app.test_client()
    resp = client.get("/")
    assert resp.status_code == 200
    assert resp.data == b"ok"
```

`test_client()` 是同步接口（进程内跑 ASGI），支持 `headers`、`query_string`、`json=`、
`data=`、`follow_redirects`（默认 **不跟随**）、`websocket_connect()`。
`app.test_cli_runner()` 对应 CLI 测试。

## 部署

```console
$ pboot app:app --host 0.0.0.0 --port 8000 --workers 4 --interface rsgi
$ pboot app:app --interface asgi --http 2 --ssl-cert cert.pem --ssl-key key.pem
```

- **RSGI**：pboot-web 自己实现 `__rsgi__`，中间没有 ASGI 适配层；HTTP/2、WebSocket、
  静态文件都由 Rust 侧直出，是 pboot 自己的接口。
- **ASGI**：`uvicorn app:app`，或任何 ASGI 服务器；`--interface asgi` 走 pboot 服务器的 ASGI 通道。
  同机基准里 ASGI 比 RSGI 略快（差在 RSGI 入口那层 Python 粘合），要极限吞吐选 ASGI，
  要用 RSGI 的能力选 RSGI。
- **WSGI**：`a2wsgi.WSGIMiddleware` 包一层（`pboot.kernel.middleware.wsgi` 已弃用）。
- 反向代理场景记得配 `--url-path-prefix` 或应用侧 `ProxyFix` 等价中间件，并信任 `X-Forwarded-*`。

## 性能

`docs/performance.md`（2026-12-08，4 核 8G，客户端与服务端同机、未绑核，
`GET /json` 返回 43 字节，`oha -z 5s -c 64`，每档 10 轮轮转取均值，**单 worker**）：

| 栈 | req/s |
| --- | --- |
| pboot（ASGI 接口） | 69,980 |
| pboot（RSGI 接口） | 59,762 |
| FastAPI + pboot ASGI | 16,043 |
| FastAPI + uvicorn[standard] | 10,861 |
| pboot 应用 + gunicorn 4 sync（WSGI） | 8,275 |
| Flask + gunicorn 4 sync（WSGI） | 6,927 |

读法：同一台机器、同一个窗口里的**相对**关系才有效；4 workers 那一列在这台机器上反而更低
（客户端先饱和），不要当扩展性结论。完整的接口对照、分层拆解与跨语言对比见
[docs/performance.md](https://gitee.com/pboot-org/pboot/blob/main/docs/performance.md)。

## 从 Flask / FastAPI 迁移

- 仓库自带改写工具：`python tools/flask2pboot.py --apply myproject/`
  （`import flask`→`import pboot`、`Flask`→`Pboot`、`request.form`→`await request.form()`）。
- 迁移总览：[docs/migration.md](https://gitee.com/pboot-org/pboot/blob/main/docs/migration.md)
  —— 判断起点、import 三列对照、行为差异清单、分阶段切流。
- 细节：[从 Flask 迁移](docs/migration-from-flask.md)、[从 FastAPI 迁移](docs/migration-from-fastapi.md)。
- 数据层：[升级到 pbatis](https://gitee.com/pboot-org/pboot/blob/main/docs/upgrade-to-pbatis.md)。

## 从源码开发

pboot 拆成 9 个核心仓库（另有 `pboot-pbatis`、`pboot-gateway` 两个可选仓库），其中 7 个往同一个顶层包 `pboot` 里放子包，另外两个是需要 Rust
编译的扩展（`pboot-validator-core`、`pboot-server`），手工 `pip install -e` 很容易踩到
`import pboot` 拿到错误的 `__init__.py`，或 rustc 版本不够。仓库自带脚本一次装好：

```console
$ tools/dev-venv.sh             # 建 .venv、装 9 个仓库、编 Rust 扩展（约 7 分钟）
$ tools/dev-venv.sh --no-rust   # 只重装纯 Python 部分（几秒）
$ .venv/bin/python -m pytest -q
```

脚本会挑一个满足 MSRV（rustc >= 1.88）的 rustup 工具链，只作用于本次构建，
不改全局默认；也可用 `PBOOT_RUST_TOOLCHAIN=1.100.0` 指定。

## 示例

| 例子 | 内容 |
| --- | --- |
| [basic](examples/basic/app.py) | 两种路由风格各写一个 |
| [api](examples/api/app.py) | 类型校验、依赖注入、声明式模型 |
| [templates](examples/templates/app.py) | 模板、会话、消息闪存 |
| [blog](examples/blog/app.py) | 完整应用：蓝图、登录、上传、静态文件、SSE、WebSocket、JSON 接口 |

```console
$ pboot examples.blog.app:app --port 8000
```

## 文档

| 文档 | 内容 |
| --- | --- |
| [快速开始](docs/quickstart.md) | 5 分钟跑起一个应用 |
| [路由](docs/routing.md) | 两种路由风格、参数、依赖注入、响应 |
| [上下文与会话](docs/context-and-sessions.md) | 上下文、`g`、`session`、闪存、信号 |
| [模板](docs/templates.md) | 模板语法与过滤器 |
| [蓝图](docs/blueprints.md) | 蓝图与嵌套蓝图 |
| [命令行](docs/cli.md) | `run` / `routes` / `shell` |
| [测试](docs/testing.md) | 测试客户端与 pytest 集成 |
| [部署](docs/deployment.md) | 服务器、多进程、代理、配置 |
| [安全](docs/security.md) | 密钥、Cookie、请求体限制、文件下载 |
| [API 速查](docs/reference.md) | 常用 API 一览 |
| [错误码](docs/errors.md) | 校验错误 `type` 的逐条说明 |

## 参与贡献

问题与 PR 走 [pboot-org/pboot](https://gitee.com/pboot-org/pboot/issues)。
提交前跑 `tools/dev-venv.sh` 并确保 `pytest` 与 `ruff` 干净。

## 许可证

BSD-3-Clause，详见 [LICENSE.txt](LICENSE.txt)。