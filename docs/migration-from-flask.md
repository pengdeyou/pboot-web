# 从 Flask 迁移

Pboot 保留了 Flask 的应用层语义：`@app.route`、蓝图、`request` 代理、`g`、`session`、
闪存、`render_template`、`abort`、`url_for`、测试客户端、命令行都在。所以迁移的重点
不是「把代码改写成别的样子」，而是两件具体的事：

1. 请求体从属性变成了协程，要 `await`；
2. Flask 风格的东西要显式开启请求上下文（`flask_context=True`）。

其余大多是删几行 Werkzeug 专有代码。

## 一、先跑改写工具

仓库里带了 `tools/flask2pboot.py`，把机械改动批量做掉：

```console
$ python tools/flask2pboot.py myproject/            # 只报告，不改文件
$ python tools/flask2pboot.py --diff myproject/     # 打印 diff
$ python tools/flask2pboot.py --apply myproject/    # 实际写入
```

它改三类东西：

| 类别 | 改写 |
| --- | --- |
| import | `import flask` → `import pboot`；`from flask import Flask` → `from pboot import Pboot`；`flask.<模块>` 一律指向 `pboot` |
| 应用构造 | 给 `Flask(...)` / `Pboot(...)` 补上 `flask_context=True` |
| 请求体与异步 | `request.form` / `.json` / `.data` / `.values` / `.files`（以及 `get_json()` 等）改成 `await request.form()` 这类写法，并把所在函数改成 `async def` |

改写是 AST 定位 + 按位置替换文本，不重新生成代码，**注释和排版都保留**，diff 好读。

改不动的会单独列出来（`app.url_map`、`app.wsgi_app`、`flask.escape`、
`Flask(..., instance_relative_config=...)` 之类），逐条对着第五节的表处理即可。

工具是「省手工」的，不是「保证能跑」的：改完照样要跑测试。

## 二、应用对象：开不开请求上下文

```python
from pboot import Pboot

app = Pboot(__name__, flask_context=True)
```

`flask_context=True` 是 Flask 项目必须加的一项。它决定每个请求是否压入 Flask 风格的
请求上下文，而这个上下文正是下面这些能力的前提：

- `@app.route` 注册的 Flask 风格路由
- `before_request` / `after_request` / `teardown_request` / `teardown_appcontext`
- 蓝图、`request` 代理、`g`、`session`
- `context_processor`

不开也能注册——会在注册那一刻直接抛 `RuntimeError`，不会拖到线上才炸。代价是每请求
约 11 µs 的上下文开销，所以纯 FastAPI 风格的应用（只写 `@app.get`）默认不开。混合应用
只要用了任何一条上表的能力，就得开。

构造参数和 Flask 一致，模板与静态目录也照旧：

```python
app = Pboot(
    __name__,
    flask_context=True,
    template_folder="templates",
    static_folder="static",
    static_url_path="/static",
)
```

## 三、请求体是协程

这是唯一一处「每一行都要看」的改动：

| Flask | Pboot |
| --- | --- |
| `request.form` | `await request.form()` |
| `request.json` / `request.get_json()` | `await request.json()` |
| `request.data` / `request.get_data()` | `await request.body()` |
| `request.values` | `await request.values()` |
| `request.files` | `await request.files()` |

这几个读的是请求体，ASGI 下请求体是流，读一次要真的去 `receive()`，所以只能异步。
`request.args`、`request.headers`、`request.cookies`、`request.method`、`request.path`、
`request.remote_addr`、`request.endpoint`、`request.view_args` 都还是属性，不用改。

`await request.form()` 返回的是表单映射，`await request.files()` 里是 `UploadFile`：

```python
@app.post("/upload")
async def upload(request):
    form = await request.form()
    files = await request.files()
    file = files["avatar"]
    data = await file.read()          # 需要落盘就自己 open() 写
    return {"name": form.get("name"), "size": len(data)}
```

上传的文件在请求结束时会被关闭，不需要自己 `close()`。

## 四、视图函数与返回值

`def` 和 `async def` 都能用。`def` 视图跑在线程池里，阻塞的数据库驱动、`requests`、
文件 IO 放在里面不会卡住事件循环；`async def` 里则**不要**调用阻塞 API。

返回值语义与 Flask 一致：

| 返回值 | 响应 |
| --- | --- |
| `str` | `text/html` |
| `bytes` | 二进制 |
| `dict` / `list` | `application/json` |
| `(body, status)` | 指定状态码 |
| `(body, status, headers)` | 指定状态码与响应头 |
| `Response` | 原样返回 |
| `render_template(...)` | `text/html` |

路由注册规则很直白：路径里出现 `<>` 就按 Flask 风格注册，否则按 FastAPI 风格注册。
两种风格可以在同一个应用里混用，所以 API 部分可以顺手改成 `@app.get("/items/{id}")`
拿自动校验与 OpenAPI，页面部分保持 `@app.route`。

```python
@app.route("/items/<int:item_id>")      # Flask 风格：参数直接是关键字参数
async def page(item_id, request): ...


@app.get("/api/items/{item_id}")        # FastAPI 风格：注解即校验，返回即 JSON
async def api(item_id: int): ...
```

## 五、Flask 有、这里没有的东西

一类是依赖 WSGI / Werkzeug 内部实现的 API，在 ASGI 下没有对应物：

| 原写法 | 替代 |
| --- | --- |
| `app.wsgi_app` | 直接把 `app` 交给 ASGI 服务器；只能在 WSGI 服务器下时用 `app.wsgi_app`（PEP 3333 适配器） |
| `app.url_map` / `url_map_class` / `url_rule_class` | `app.routes` |
| `app.create_url_adapter(request)` | `app.url_path_for(name, **params)` |
| `app.dispatch_request` / `full_dispatch_request` / `finalize_request` | 由 ASGI 中间件与路由处理器接管 |
| `app.preprocess_request` / `process_response` | `before_request` / `after_request` |
| `app.do_teardown_request` / `do_teardown_appcontext` | `teardown_request` / `teardown_appcontext` |
| `app.make_aborter` / `aborter_class` | `abort()` / `HTTPException` |
| `app.trap_http_exception` | `errorhandler` 直接按状态码匹配 |
| `app.app_ctx_globals_class` | `pboot.web.g` |
| `@app.before_first_request` | Flask 2.3 就已移除，改用 lifespan 或首次访问判断 |
| `flask.escape` / `flask.Markup` | `pboot.view.markup` 的 `escape` / `Markup` |

另一类是生态扩展：Flask-Login、Flask-WTF、Flask-SQLAlchemy 这类依赖 `flask` 全局代理
与 WSGI 钩子的扩展不能直接装上来用。Pboot 对应的官方件目前只有 ORM 一层：

```python
from pboot.pbatis import Pbatis      # pboot-pbatis，Pbatis 是 SQLAlchemy 的兼容分支
```

其余按需用原生 API 自己写薄封装，通常比适配一个扩展更省事。

数据库这一层要改的配置（`SQLALCHEMY_*` → `PBATIS_*`、必须开 `flask_context`）单独写在
[升级到 pbatis](upgrade-to-pbatis.md) 里。

## 六、会话、闪存、模板、蓝图

这几块的写法完全不用改，只是需要两件事：`flask_context=True`（第二节）和会话密钥。

```python
app.config["SECRET_KEY"] = "your-secret"


@app.post("/login")
async def login(request):
    form = await request.form()
    session["user"] = form["user"]
    flash("登录成功")
    return redirect("/")


@app.route("/")
async def index():
    return render_template("index.html", messages=get_flashed_messages())
```

蓝图照旧 `Blueprint(...)` + `app.register_blueprint(bp)`，支持 `url_prefix`、嵌套蓝图、
蓝图级 `before_request` / `after_request` / `errorhandler` / `context_processor`。
`url_for` 也照旧，端点名在蓝图里是 `蓝图名.视图名`；`url_for("static", filename="a.css")`
仍然生成 `/static/a.css`。

## 七、错误处理

```python
from pboot import abort


@app.errorhandler(404)
async def not_found(exc):
    return {"error": "not found"}, 404


@app.errorhandler(ValueError)
async def bad_value(exc):
    return {"error": str(exc)}, 400


@app.route("/missing")
async def missing():
    abort(404, "没有这个资源")
```

`abort(code)`、`abort(code, description)`、`HTTPException(status_code, detail)` 三种都行。

一处细节：Flask 风格视图里 `abort(404)` 返回的是 **HTML 错误页**（与 Flask 一致），但
**路由没匹配到**的 404 是 JSON `{"detail": "Not Found"}`——因为那一步在进入视图之前就发生了。
想要统一的 404 页面，注册一个处理器自己渲染：

```python
@app.errorhandler(404)
async def not_found(exc):
    return render_template("404.html"), 404
```

## 八、文件下载

```python
from pboot import send_file, send_from_directory


@app.route("/export/<name>")
async def export(name):
    return send_from_directory("/srv/exports", name, as_attachment=True)
```

两点与 Flask 需要留意：

- `send_file` 默认**内联展示**，要当附件下载必须显式 `as_attachment=True`；
- `send_from_directory` 直接吃用户输入也不会被 `../` 穿越，越界一律 404。

## 九、测试与命令行

测试客户端保留 Flask 的接口，默认同样**不跟随重定向**：

```python
def test_login(app):
    client = app.test_client()
    resp = client.get("/login")
    assert resp.status_code == 302

    resp = client.get("/login", follow_redirects=True)
    assert resp.status_code == 200


def test_api(app):
    resp = app.test_client().get("/api/items")
    assert resp.json()["items"] == []
```

`.data` / `.status_code` / `.headers` / `.json()` 都在，底层是 httpx 的 `TestClient`。
`app.test_request_context(path)`、`app.app_context()` 这类上下文管理器也保留。

命令行的命令从 `flask` 换成 `pboot-web`：

```console
$ pboot-web --app app:app run --port 8000
$ pboot-web --app app:app routes
$ pboot-web --app app:app shell
```

`@app.cli.command()` 自定义命令的写法不变。

## 十、部署

Flask 的 WSGI 容器（gunicorn 的同步 worker、uWSGI）不能直接跑 ASGI 应用。三种可行姿势：

```console
$ pboot-web --app app:app run --host 0.0.0.0 --port 8000 --workers 4   # 自带 RSGI 运行时
$ pboot app:app --interface rsgi --workers 4                          # 同上，直接用运行时
$ uvicorn app:app --workers 4                                         # 任意 ASGI 容器
```

细节见[部署](deployment.md)。

## 十一、流式响应与大导出

Flask 时代常见写法是 `Response(generator)`。这里**不要**这么写——`Response` 会把内容
当字节序列化，生成器直接报 `AttributeError`。要让响应分块发，就是把生成器本身返回：

```python
@app.route("/export.csv")
async def export_csv():
    def rows():
        yield b"id,name\n"
        for i in range(1_000_000):
            yield f"{i},row-{i}\n".encode()

    return rows()          # 分块响应，Transfer-Encoding: chunked
```

同步生成器、异步生成器都行，取一块发一块；客户端断开时框架会关掉迭代器，不会让后台
还在那儿空转。SSE 用 `EventSourceResponse`：

```python
from pboot import EventSourceResponse, ServerSentEvent


@app.get("/events", response_class=EventSourceResponse)
async def events():
    yield ServerSentEvent(data={"count": 3})
```

如果数据来自数据库，别把整表读进内存再 `yield`，用 ORM 的分块查询直接对着连接吐字节：

```python
from pbatis import select
from pbatis.orm import DeclarativeBase
from pboot.pbatis import Pbatis


class Base(DeclarativeBase): ...


db = Pbatis(model_class=Base)


@app.route("/dball")
async def dump():
    return db.stream_json(select(Log).order_by(Log.id), fmt="ndjson")
```

50 万行 / 110 MB 的实测：一次性 `query_json` 首字节 1.9 s、进程峰值 160 MB；
`stream_json` 首字节 0.13 s、峰值 71 MB（基线 68 MB），总时间基本不变。

## 十二、迁移检查清单

- [ ] `Pboot(__name__, flask_context=True)`
- [ ] 所有 `request.form` / `.json` / `.data` / `.values` / `.files` 加 `await` 与括号
- [ ] 用到 `await` 的视图改成 `async def`（同步视图仍可用，但别在里面 await）
- [ ] `app.config["SECRET_KEY"]` 已设置（会话、闪存都靠它签名）
- [ ] 删掉 `wsgi_app` / `url_map` / `dispatch_request` 这类调用，按第五节替换
- [ ] `Response(generator)` 改成直接返回生成器
- [ ] `send_file` 的下载场景补 `as_attachment=True`
- [ ] 部署脚本从 WSGI 容器换成 ASGI（`pboot-web run` / `uvicorn`）
- [ ] 跑一遍测试，重点看重定向（默认不跟随）与 `Content-Type`

## 兼容性是怎么保证的

Pboot 不是「看起来像 Flask」，而是拿真 Flask 逐项对照的，三个检查都在 CI 里跑：

| 手段 | 作用 |
| --- | --- |
| `tools/check_flask_api.py` | 对比 Pboot 与 Flask 的公开 API，缺一个就红 |
| `tests/test_flask_parity.py` | 同一个应用分别跑在两边，比较对外表现 |
| `tests/test_flask_migration.py` | 真实 Flask 项目被工具改写后，响应与原来**逐字节一致** |

自己也可以复现：

```console
$ pip install flask
$ python tools/check_flask_api.py
$ pytest tests/test_flask_parity.py tests/test_flask_migration.py -q
```
