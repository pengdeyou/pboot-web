# Pboot 文档

Pboot 是一个 ASGI Web 框架，保留 FastAPI 与 Flask 两套易用 API。ASGI 层、校验与模板引擎
都是 pboot 自己的组件（`pboot.kernel`、`pboot.validator`、`pboot.view`），随框架一起发版。

## 目录

| 章节 | 内容 |
| --- | --- |
| [快速开始](quickstart.md) | 5 分钟跑起一个应用 |
| [路由](routing.md) | 两种路由风格、路径转换器、依赖注入、响应 |
| [上下文与会话](context-and-sessions.md) | 应用上下文、请求上下文、`g`、`session`、消息闪存、信号 |
| [模板](templates.md) | Jinja 模板、过滤器、上下文处理器 |
| [蓝图](blueprints.md) | 蓝图、嵌套蓝图、蓝图钩子 |
| [命令行](cli.md) | `pboot-web run / routes / shell` 与自定义命令 |
| [测试](testing.md) | 测试客户端、会话事务、pytest 集成 |
| [部署](deployment.md) | uvicorn、多进程、挂载子路径、后台任务 |
| [安全](security.md) | 密钥、Cookie、请求体限制、文件下载与 CSRF |
| [API 速查](reference.md) | Flask 3.x → Pboot 4.x API 对照表 |
| [从 Flask 迁移](migration-from-flask.md) | 迁移指南与差异清单 |
| [从 Flask 升级](upgrade-from-flask.md) | Flask 项目的升级说明 |
| [从 FastAPI 升级](upgrade-from-fastapi.md) | FastAPI 项目的升级说明 |
| [升级到 6.0](upgrade-to-6.md) | 包名改为 `core` / `kernel` / `validator` / `view` 的迁移说明 |

## 本地阅读

文档用 mkdocs 组织，在仓库根目录执行：

```console
$ uv sync --group docs
$ uv run --group docs mkdocs serve
```

浏览器打开 <http://127.0.0.1:8000/> 即可。

## 本地阅读

文档用 mkdocs 组织，在仓库根目录执行：

```console
$ uv sync --group docs
$ uv run --group docs mkdocs serve
```

浏览器打开 <http://127.0.0.1:8000/> 即可。

## 设计理念

1. **异步优先**。视图函数写 `async def`，请求体用 `await request.form()` 读取。
2. **类型驱动**。请求参数与响应体由类型标注校验，自动生成 OpenAPI 文档。
3. **两种风格并存**。路径写 `<int:id>` 就是 Flask 语义，写 `{id}` 就是 FastAPI 语义，
   同一个应用里可以混用，不用为了迁就框架改写整套路由。
4. **渐进增强**。Flask 风格的模板、蓝图、信号、CLI、测试客户端都在，
   从 Flask 过来的项目几乎不用改代码。

## 一分钟速览

```python
from pboot import Pboot

app = Pboot(__name__, flask_context=True)  # 用到下面的 Flask 风格路由才需要


@app.get("/api/users/{user_id}")          # FastAPI 风格
async def read_user(user_id: int):
    return {"user_id": user_id}


@app.route("/hello/<name>")                # Flask 风格
async def hello(name):
    return f"Hello {name}!"
```

```console
$ pboot-web run
  * Running on http://127.0.0.1:8000/
```

打开 <http://127.0.0.1:8000/docs> 可以看到自动生成的交互式接口文档。
