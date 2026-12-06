# 快速开始

## 安装

```console
$ pip install -U pboot-web
```

需要开发服务器与测试客户端时：

```console
$ pip install -U "pboot-web[standard]"
```

## 第一个应用

新建 `app.py`：

```python
from pboot import Pboot

app = Pboot(__name__, flask_context=True)


@app.route("/")
async def index():
    return "Hello, Pboot!"
```

`@app.route` 是 Flask 风格写法，需要请求上下文，所以要显式传
`flask_context=True`；纯 FastAPI 风格的应用（`@app.get`）不用开，能省下
约 11 µs 的每请求开销。

启动：

```console
$ pboot-web run --app app
  * Running on http://127.0.0.1:8000/
```

或者用 ASGI 服务器直接跑：

```console
$ uvicorn app:app --reload
```

## 目录结构

Pboot 不强制项目结构，一个最小项目可以是：

```
myproject/
├── app.py
├── templates/
│   └── index.html
└── static/
    └── style.css
```

- `templates/` 里的模板可以直接用 `render_template("index.html")` 渲染
- `static/` 会被挂载到 `/static`

## 两种路由风格

### FastAPI 风格

路径参数用 `{}`，类型由注解决定，返回值自动序列化成 JSON：

```python
@app.get("/items/{item_id}")
async def read_item(item_id: int):
    return {"id": item_id}
```

请求 `/items/abc` 会返回 422，并附带详细的校验错误。

### Flask 风格

路径参数用 `<>`，直接作为函数参数，返回字符串就是 HTML：

```python
@app.route("/items/<int:item_id>")
async def read_item(item_id):
    return f"Item {item_id}"
```

判定规则：**路径里有 `<>` 就按 Flask 风格注册，否则按 FastAPI 风格注册。**

## 返回值

| 视图返回值 | 响应 |
| --- | --- |
| `str` | `text/html` |
| `bytes` | 二进制响应 |
| `dict` / `list` | `application/json` |
| `(body, status)` | 指定状态码 |
| `(body, status, headers)` | 指定状态码与响应头 |
| `Response` | 原样返回 |

Flask 风格路由适用上表全部规则；FastAPI 风格路由默认按声明式模型序列化。

## 配置

```python
app.config["SECRET_KEY"] = "your-secret"
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
```

配置也可以来自环境变量与文件：

```python
app.config.from_prefixed_env()          # 读 PBOOT_ 前缀的环境变量
app.config.from_pyfile("config.py")      # 读 Python 文件
app.config.from_object("myapp.config")  # 读模块的写变量
```

## 下一步

- [路由](routing.md)：更多路由用法、依赖注入、后台任务
- [上下文与会话](context-and-sessions.md)：怎么在视图里拿到请求、当前用户
- [模板](templates.md)：渲染页面
