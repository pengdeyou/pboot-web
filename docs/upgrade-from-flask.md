# 从 Flask 升级到 Pboot

## 一句话结论

**可以升级，而且改动量比想象中小。**
Pboot 就是 ASGI 版的 Flask：内核换成异步运行时与类型校验，
但 Flask 的 API 风格原样保留（应用上下文、会话、模板、蓝图、信号、CLI、测试客户端）。

绝大多数项目升级完只需要改两样东西：

```python
# 之前
from flask import Flask
app = Flask(__name__)

# 之后
from pboot import Pboot
app = Pboot(__name__, flask_context=True)
```

`flask_context=True` 不能漏：Flask 风格的路由、`request` 代理、`g`、钩子、
session 都靠它。`flask2pboot` 工具会自动补上这个参数。

剩下的机械改动（`request.form` 变异步、函数变 `async def`）交给
Pboot 仓库里的 `tools/flask2pboot.py` 工具自动改。

## 升级能得到什么

| | 说明 |
| --- | --- |
| 异步运行时 | `async def` 视图、异步读取请求体、ASGI 服务器（uvicorn） |
| 类型驱动 | 用 `{id}` + 类型标注就能自动校验、自动出 OpenAPI 文档 |
| 双风格混用 | `<int:id>` 和 `{id}` 可以在同一个应用里共存 |
| Flask 能力不减 | 模板、会话、蓝图、信号、CLI、测试客户端、`flask2pboot` 工具 |
| SSE 一等公民 | `EventSourceResponse` + `yield` 就是流式推送 |

## 迁移前先看：行为差异

这些是升级后**可观察**的区别，其余行为保持一致。

| 方面 | Flask | Pboot |
| --- | --- | --- |
| 视图函数 | 同步为主 | `async def` 优先；同步函数仍可用（跑在线程池里） |
| 读取请求体 | `request.form`、`request.get_json()` | `await request.form()`、`await request.json()` |
| 路由规则 | `/user/<int:id>` | `/user/<int:id>` 照旧；另可写 `/user/{id}`（FastAPI 风格） |
| 返回值 | 字符串即 HTML，`dict` 即 JSON | 一样（`app.route` 是 Flask 语义，`app.get` 是 FastAPI 语义） |
| 静态目录 | `/static` | `/static`，自动挂载，不用自己写 `mount` |
| 重定向 | `redirect()` → 302 | 302，一致 |
| JSON 输出 | `jsonify` 紧凑 + 结尾换行（debug 下缩进） | 一致 |
| 测试客户端 | 不跟随重定向 | 一致 |
| 会话 | 签名 Cookie | 一致 |
| 开发服务器 | `flask run`（Werkzeug） | `pboot-web run`（uvicorn） |

更细的对照表见 [API 速查](reference.md)，迁移过程中的细节见 [迁移指南](migration-from-flask.md)。

## 五分钟迁移

### 第一步：换依赖

```console
$ pip uninstall flask
$ pip install pboot-web
```

其它依赖（SQLAlchemy、JWT 库、requests……）都不用动。

### 第二步：跑迁移工具

工具在 Pboot 仓库的 `tools/flask2pboot.py` 下，先看改动再落盘：

```console
$ python tools/flask2pboot.py --diff myproject/     # 看 diff
$ python tools/flask2pboot.py --apply myproject/    # 真正写入
```

它会做三件事：

| 改写 | 例子 |
| --- | --- |
| import | `import flask` → `import core`，`from flask import Flask` → `from pboot-web import Pboot` |
| 请求体读取 | `request.form` → `await request.form()`，`request.get_json()` → `await request.json()` |
| 异步化 | 含 `await` 的函数自动改成 `async def` |

改写基于 AST 定位、按字节偏移替换文本，**注释和排版都会保留**。

### 第三步：手工处理工具列出的项目

工具不会乱改没有对应实现的 API，而是把它们列出来：

```console
$ python tools/flask2pboot.py myproject/

=== myproject/app.py ===
  - import flask → import core
  - request.get_json() → await request.json()
  - 函数改为 async def

以下 2 处需要手工确认：
  ! myproject/app.py:42：.escape —— 改用 pboot.view.markup.escape
  ! myproject/app.py:88：.url_map —— Werkzeug 路由表，改用 app.routes
```

## 必须手工处理的 API

| Flask | Pboot 的做法 |
| --- | --- |
| `flask.escape` / `flask.Markup` | 改用 `pboot.view.markup` 的 `escape` / `Markup` |
| `app.url_map`、`app.url_rule_class` | 改用 `app.routes` |
| `app.wsgi_app` | 直接把应用交给 ASGI 服务器 |
| `app.dispatch_request` / `process_response` / `preprocess_request` | 改用 `before_request` / `after_request` 钩子 |
| `app.before_first_request` | Flask 2.3 已移除，用 `lifespan=` |
| `request.get_json(silent=True)` | Pboot 的 `await request.json()` 遇到非法 JSON 会抛异常 |
| `flask.json.JSONEncoder` | 改用 `app.json` 提供者（`ensure_ascii` / `sort_keys` / `compact`） |
| `app.env` | 改用 `os.environ` |

## 升级后多出来的能力

### FastAPI 风格路由：类型校验 + 自动文档

```python
from pboot import Pboot
from pboot.validator import BaseModel

app = Pboot()


class Item(BaseModel):
    name: str
    price: float


@app.get("/items/{item_id}", response_model=Item)
async def read_item(item_id: int) -> Item:
    return Item(name="杯子", price=9.9)
```

打开 `/docs` 就能看到带参数校验的交互式文档。

### 两种路由风格混用

```python
@app.route("/legacy/<int:id>")        # Flask 风格：参数直接进函数
async def legacy(id: int):
    return f"id={id}"


@app.get("/modern/{id}")               # FastAPI 风格：类型驱动 + OpenAPI
async def modern(id: int):
    return {"id": id}
```

### 命令行

```console
$ pboot-web --app myapp run --port 8000
$ pboot-web --app myapp routes
$ pboot-web --app myapp shell
```

## 升级后的验证清单

- [ ] 跑一遍原有的测试套件
- [ ] 抽查几个关键接口，把响应和升级前对比（下面有现成脚本）
- [ ] 确认模板能渲染：`render_template` 的路径和上下文都没变
- [ ] 确认会话能写能读：登录态、flash 消息
- [ ] 确认蓝图路由都在：`pboot-web --app myapp routes` 和升级前的 `flask routes` 对一遍
- [ ] 确认静态文件：`/static/xxx.css` 能访问
- [ ] 生产部署换成 uvicorn（见下）

### 逐字节对比升级前后

把同一个应用分别跑在两个框架上，对比响应：

```python
# compare.py
import sys

app = sys.argv[1]  # "flask:myapp:app" 或 "pboot-web:myapp:app"

with app.test_client() as client:
    for path in ("/", "/api/items", "/login"):
        resp = client.get(path)
        print(path, resp.status_code, repr(resp.text))
```

同一份业务代码在 Flask 和 Pboot 上的输出**应当完全一致**，
不一致的地方就是需要留意的行为差异。

## 部署

Flask 用 Werkzeug/Gunicorn，Pboot 用 uvicorn：

```console
# 之前
$ gunicorn -w 4 myapp:app

# 之后
$ uvicorn myapp:app --workers 4 --host 0.0.0.0 --port 8000
# 或者
$ pboot-web --app myapp run --workers 4 --port 8000
```

反向代理、Docker、挂载子路径等见 [部署](deployment.md)。

## 常见问题

**Q：同步视图函数还能用吗？**
能，但会跑在线程池里，不要在里面做阻塞的异步操作。
建议用迁移工具改成 `async def`。

**Q：`request.form` 报 TypeError？**
请求体在 Pboot 里是异步读取的，要 `await request.form()`；
`request.args`（查询参数）仍然是同步属性，不用改。

**Q：模板里的 `url_for('static', filename='...')` 还能用吗？**
能，返回值和 Flask 一样。

**Q：蓝图里的模板找不到？**
把 `template_folder` 放在蓝图上即可，查找顺序和 Flask 一致：
先蓝图自己的目录，再应用的目录。

**Q：怎么回退？**
升级只改源码，不动数据；回退就是改回 `import flask` 并装回 Flask。

**Q：能不能先不升级，只用 Pboot 的一部分？**
可以。`Pboot` 的 FastAPI 风格路由和 Flask 风格路由可以共存，
新功能用 FastAPI 风格写，老代码慢慢迁。

**Q：从 FastAPI 项目过来怎么办？**
见 [从 FastAPI 升级](upgrade-from-fastapi.md)。
