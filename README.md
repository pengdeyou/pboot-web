<div align="center">
  <img src="docs/_static/pboot-logo.svg" alt="Pboot" height="140">
</div>

# Pboot

**Pboot** 是一个现代 ASGI / RSGI Web 应用框架：视图函数可以是 `async def`，请求参数由类型标注驱动校验、
自动生成 OpenAPI 文档，同时提供 Flask 风格的上下文、蓝图、模板、会话与 CLI。

```python
from pboot import Pboot

app = Pboot(__name__)


@app.get("/")
async def hello():
    return "Hello, Pboot!"
```

```console
$ pboot-web run
  * Running on http://127.0.0.1:8000/ (Press CTRL+C to quit)
```

## 特性

- **异步原生**：基于 ASGI，`async def` 视图函数，配套 `pboot` 服务器运行
- **类型驱动**：请求参数与响应体由类型标注校验，自动生成 OpenAPI / Swagger
- **依赖注入**：`Depends()` / `Security()` 组合式依赖
- **Flask 风格兼容**：应用上下文、请求上下文、`g`、`session`、蓝图、模板、信号、CLI、测试客户端
- **完备**：内置路由、模板、会话、蓝图、信号、测试客户端与 CLI
- **可迁移**：内置 `flask2pboot` 改写工具，把 Flask 项目批量改成 Pboot

## 安装

```console
$ pip install -U pboot-web
```

开发安装（含 pboot 服务器、httpx）：

```console
$ pip install -U "pboot-web[standard]"
```

### 从源码开发

pboot 拆成 9 个仓库，其中 7 个都往同一个顶层包 `pboot` 里放子包，另外两个是需要 Rust
编译的扩展（`pboot-validator-core`、`pboot-server`），手工 `pip install -e` 很容易踩到
`import pboot` 拿到错误 `__init__.py`、或 rustc 版本不够的问题。仓库自带脚本一次装好：

```console
$ tools/dev-venv.sh             # 建 .venv、装 9 个仓库、编 Rust 扩展（约 7 分钟）
$ tools/dev-venv.sh --no-rust   # 只重装纯 Python 部分（几秒）
$ .venv/bin/python -m pytest -q
```

脚本会自动挑一个满足 MSRV（rustc >= 1.88）的 rustup 工具链，只作用于本次构建，
不改全局默认；也可以用 `PBOOT_RUST_TOOLCHAIN=1.100.0` 指定。

## 核心概念

### 应用与路由

FastAPI 风格（类型驱动 + 自动文档）：

```python
from pboot import Pboot
from pboot.web.params import Query

app = Pboot(__name__)


@app.get("/users/{user_id}")
async def show_user(user_id: int, q: str | None = Query(None)):
    return {"user_id": user_id, "q": q}
```

Flask 风格（路径参数直接作为函数参数）：

```python
@app.route("/users/<int:user_id>")
async def show_user(user_id: int):
    return f"User {user_id}"
```

### 蓝图

```python
from pboot import Blueprint

bp = Blueprint("api", __name__, url_prefix="/api")


@bp.get("/ping")
async def ping():
    return {"msg": "pong"}


@bp.route("/hello/<name>")
async def hello(name):
    return f"Hello {name}"
```

### 模板

```python
from pboot import render_template


@app.get("/hello/{name}")
async def hello(name: str):
    return render_template("hello.html", name=name)
```

### 配置

```python
app.config["SECRET_KEY"] = "your-secret"
```

## 命令行

```console
$ pboot-web --help
$ pboot-web run --port 8080
$ pboot-web routes
$ pboot-web shell
```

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

## 示例

`examples/` 目录下有三个可以直接运行的例子：

| 例子 | 内容 |
| --- | --- |
| [basic](examples/basic/app.py) | 两种路由风格各写一个 |
| [api](examples/api/app.py) | 类型校验、依赖注入与声明式模型 |
| [templates](examples/templates/app.py) | 模板、会话与消息闪存 |
| [blog](examples/blog/app.py) | 完整应用：蓝图、登录、表单上传、静态文件、SSE、WebSocket、JSON 接口 |

```console
$ pboot examples.blog.app:app --port 8000
```

## 从 Flask 迁移

仓库自带改写工具，把机械改动批量做掉：

```console
$ python tools/flask2pboot.py myproject/          # 只报告
$ python tools/flask2pboot.py --diff myproject/   # 看 diff
$ python tools/flask2pboot.py --apply myproject/  # 写入
```

它会把 `import flask` 改成 `import pboot`、`Flask` 改成 `Pboot`、
`request.form` 改成 `await request.form()`，并把相关函数改成 `async def`，
注释和排版都会保留。

## 环境变量

| 变量 | 说明 |
| --- | --- |
| `PBOOT_APP` | 指定要加载的应用或工厂函数（等价于 `--app`） |
| `PBOOT_DEBUG` | 开启调试模式 |
| `PBOOT_SKIP_DOTENV` | 跳过 `.pbootenv` / `.env` 加载 |

> 端口与主机请用 `--port` / `--host` 命令行参数指定。
> 从 Flask 或 FastAPI 迁移请查阅[迁移指南](docs/migration-from-flask.md)，FastAPI 项目
> 另见[从 FastAPI 迁移](docs/migration-from-fastapi.md)。

## 文档

文档源码在 `docs/`，可以用 mkdocs 起一个本地站点：

```console
$ uv sync --group docs
$ uv run --group docs mkdocs serve
```

| 文档 | 内容 |
| --- | --- |
| [快速开始](docs/quickstart.md) | 5 分钟跑起一个应用 |
| [路由](docs/routing.md) | 两种路由风格、参数、依赖注入、响应 |
| [上下文与会话](docs/context-and-sessions.md) | 上下文、`g`、`session`、闪存、信号 |
| [模板](docs/templates.md) | Jinja 模板与过滤器 |
| [蓝图](docs/blueprints.md) | 蓝图与嵌套蓝图 |
| [命令行](docs/cli.md) | `pboot-web run / routes / shell` |
| [测试](docs/testing.md) | 测试客户端与 pytest 集成 |
| [部署](docs/deployment.md) | 服务器、多进程、代理、配置 |
| [安全](docs/security.md) | 密钥、Cookie、请求体限制、文件下载 |
| [API 速查](docs/reference.md) | 常用 API 一览 |
| [从 Flask 迁移](docs/migration-from-flask.md) | 改写工具、请求体异步化、不兼容清单 |
| [从 FastAPI 迁移](docs/migration-from-fastapi.md) | 换包路径、换校验层、响应与中间件差异 |

## 参与贡献

问题反馈、功能建议与代码贡献都欢迎通过
[pboot-org/pboot](https://gitee.com/pboot-org/pboot/issues) 提交。

## 许可证

BSD-3-Clause，详见 [LICENSE.txt](LICENSE.txt)。
