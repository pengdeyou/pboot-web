# 从 FastAPI 升级到 Pboot

## 一句话结论

Pboot 的 API 与 FastAPI 同形（路由装饰器、依赖注入、`response_model`、自动文档），FastAPI 项目几乎不用改代码：
换掉两处 import 和一个类名，剩下的能力 1:1 保留；
换来的是 FastAPI 里没有的一整套「服务端」能力——模板、会话、蓝图、CLI、Flask 风格测试客户端。

```console
$ pip uninstall fastapi
$ pip install pboot-web
```

## 谁适合升级

| 你的情况 | 建议 |
| --- | --- |
| 只想用 FastAPI 的 API 能力 | **不用升级**，FastAPI 挺好的 |
| 要写页面，但不想自己拼模板 + 会话中间件 | 升级 |
| 团队里有人只会写 Flask 那一套 | 升级 |
| 想要 `pboot-web run` 这种零配置启动方式 | 升级 |
| 同一个应用里既有 `/user/{id}` 也有 `/user/<int:id>` | 升级 |

## 五分钟迁移

### 1. 改 import

```python
# 之前
from fastapi import FastAPI, Depends, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.security import OAuth2PasswordBearer

# 之后
from pboot import Pboot, Depends, HTTPException, UploadFile
from pboot.web.middleware.cors import CORSMiddleware
from pboot.web.responses import JSONResponse
from pboot.web.security import OAuth2PasswordBearer
```

只有 `fastapi` → `pboot-web` 一个词的差别，模块内部的结构完全一致。

### 2. 改应用类

```python
# 之前
from fastapi import FastAPI

app = FastAPI(title="订单服务", version="1.0.0")

# 之后
from pboot import Pboot

app = Pboot(title="订单服务", version="1.0.0")
```

`FastAPI` 的构造参数全部保留：`title`、`description`、`version`、`docs_url`、
`redoc_url`、`openapi_tags`、`dependencies`、`middleware`、`exception_handlers`、
`lifespan`、`root_path`、`debug`……

### 3. 其它代码不动

路由、依赖注入、声明式模型、异常处理、中间件、WebSocket、后台任务、
OpenAPI 文档，一行都不用改。

```python
from pboot import Pboot, Depends, HTTPException, Query
from pboot.validator import BaseModel

app = Pboot(title="订单服务")


class Order(BaseModel):
    id: int
    amount: float


def get_token() -> str:
    return "demo-token"


@app.get("/orders/{order_id}", response_model=Order)
async def read_order(order_id: int, token: str = Depends(get_token)) -> Order:
    if order_id <= 0:
        raise HTTPException(status_code=404, detail="订单不存在")
    return Order(id=order_id, amount=99.9)
```

## 不用改的部分

| FastAPI | Pboot | 说明 |
| --- | --- | --- |
| `FastAPI()` | `Pboot()` | 构造参数一致 |
| `@app.get/post/put/delete/patch` | 同 | 返回 JSON，自动进 OpenAPI |
| 路径参数 `{order_id}` | 同 | 类型由注解决定 |
| `Depends` / `Security` | 同 | 依赖注入语义完全一致 |
| `Query` / `Path` / `Body` / `Header` / `Cookie` / `Form` / `File` | 同 | 参数声明方式一致 |
| 声明式模型、`response_model` | 同 | 校验与序列化一致 |
| `app.dependency_overrides` | 同 | 测试里替换依赖 |
| `@app.exception_handler` | 同 | |
| `app.add_middleware`、`@app.middleware("http")` | 同 | |
| `CORSMiddleware` / `GZipMiddleware` / `TrustedHostMiddleware` | `pboot.web.middleware.*` | 模块路径换了个包名 |
| `lifespan=`（asynccontextmanager） | 同 | 推荐写法 |
| `@app.websocket` | 同 | |
| `BackgroundTasks` | 同 | |
| `HTTPException` / `RequestValidationError` | 同（`pboot.web.exceptions`） | |
| `app.openapi()`、`/docs`、`/redoc` | 同 | 文档地址不变 |
| `StaticFiles` | `pboot.web.staticfiles` | |
| `JSONResponse` / `ORJSONResponse` / `PlainTextResponse` / `FileResponse` | `pboot.web.responses` | |
| `jsonable_encoder` | `pboot.web.encoders` | |
| `OAuth2PasswordBearer` / `HTTPBearer` / `APIKeyHeader` | `pboot.web.security` | |
| `status` | `pboot.web.status` | |
| `from starlette.testclient import TestClient` | `pboot.kernel.testclient` | 也可用 `app.test_client()` |

> 依赖里把 `fastapi` 换成 `pboot-web` 即可，其它第三方依赖（JWT 库、SQLAlchemy、
> pydantic-settings 等）都不用动。

## 会变的行为

升级后下面 5 条可观察行为和 FastAPI 不一样，其余一致。

### 1. 路径里出现 `<>` 会切换成 Flask 风格

Pboot 用**路径写法**判断路由风格，这是唯一需要留意的地方：

| 路径写法 | 语义 |
| --- | --- |
| `/orders/{order_id}` | FastAPI 风格，JSON + OpenAPI + 类型校验（和 FastAPI 一样） |
| `/orders/<int:order_id>` | Flask 风格，参数直接进函数，返回字符串即 HTML |

**FastAPI 项目里不会有 `<>`，所以升级后行为不变**；
但如果你以后想在同一个应用里混用两种风格，记住这条规则。

### 2. 测试客户端默认不跟随重定向

```python
# FastAPI：默认跟随
resp = client.get("/login")           # 302 → 200

# Pboot：默认不跟随（和 Flask 一致）
resp = client.get("/login")           # 302
resp = client.get("/login", follow_redirects=True)   # 200
```

如果原来的测试写的是 `assert resp.status_code == 200`（靠自动跟随拿到的），
改成 `follow_redirects=True` 即可。

### 3. `redirect()` 默认 302

FastAPI 没有 `redirect` 这个函数，用的是 `RedirectResponse`（默认 **307**）；
Pboot 提供了 Flask 风格的 `redirect()`，默认 **302**：

```python
from pboot import redirect

@app.get("/old")
async def old():
    return redirect("/new")           # 302
```

想保持 FastAPI 的行为就写 `redirect("/new", code=307)`，
或者继续用 `from pboot.web.responses import RedirectResponse`（默认仍是 307）。

### 4. JSON 输出的细节

FastAPI 风格的路由输出**完全不变**：

```python
@app.get("/api/x")
async def x():
    return {"a": 1}
# {"a":1}
```

只有 Flask 风格的路由（`@app.route`）会按 Flask 语义在结尾多一个换行，
`@app.get` 不受影响。

### 5. 静态目录会被自动挂载

Pboot 会自动把应用根目录下的 `static/` 挂到 `/static`：

```python
app = Pboot(__name__)   # static/ 存在时自动挂载到 /static
```

如果你原来自己写了 `app.mount("/static", StaticFiles(directory="static"))`，
同一个路径会被挂载两次，**先匹配到的自动挂载生效**，
你自己挂的那份文件会 404。两种处理方式：

```python
# 1. 删掉自定义挂载，用自动挂载（目录名保持 static 即可）
app = Pboot(__name__)

# 2. 关掉自动挂载，自己挂
app = Pboot(__name__, static_folder=None)
app.mount("/static", StaticFiles(directory="assets"), name="static")
```

## 新增能力

这部分是 FastAPI 里没有、或者要自己拼装才能有的：

### 模板

```python
from pboot import render_template

@app.route("/hello/{name}")
async def hello(name: str):
    return render_template("hello.html", name=name)
```

自带模板环境、模板继承、模板全局变量、`context_processor`，
不用再单独引入 `Jinja2Templates`。

### 会话、上下文与消息闪存

```python
from pboot import session, flash, redirect

@app.post("/login")
async def login():
    session["user"] = "alice"
    flash("登录成功")
    return redirect("/")
```

会话是签名的 Cookie，密钥用 `app.config["SECRET_KEY"]`；
`g`、请求上下文、消息闪存的行为和 Flask 一致。

### 蓝图

```python
from pboot import Blueprint

bp = Blueprint("shop", __name__, url_prefix="/shop")


@bp.route("/items/<int:item_id>")
async def item(item_id: int):
    return f"商品 {item_id}"
```

蓝图支持嵌套、`before_request` / `after_request` / `teardown_request`、
`context_processor`、`errorhandler` 等钩子。

### 命令行

```console
$ pboot-web --app main run --port 8000     # 启动服务
$ pboot-web --app main routes              # 列出路由
$ pboot-web --app main shell               # 进入应用上下文
```

### Flask 风格测试客户端

```python
def test_index():
    client = app.test_client()
    resp = client.get("/")
    assert resp.status_code == 200
    assert resp.data == b"ok"           # 字节
```

### SSE 一等公民

```python
from pboot import EventSourceResponse, ServerSentEvent


@app.get("/events", response_class=EventSourceResponse)
async def events():
    yield ServerSentEvent(data={"count": 3})
```

## 迁移清单

按顺序走一遍：

- [ ] 把依赖里的 `fastapi` 换成 `pboot-web`，`pip install -e .` 确认能装上
- [ ] 全局替换 `from fastapi` → `from pboot-web`，`FastAPI(` → `Pboot(`
- [ ] 搜一遍路径，确认没有意外出现的 `<>`：`grep -rn "@app\.\(get\|post\|put\|delete\)" src | grep "<"`
- [ ] 检查重定向相关的断言（302 / 303 / 307）
- [ ] 检查依赖「自动跟随重定向」的测试，补 `follow_redirects=True`
- [ ] 检查自己挂载 `/static` 的代码，避免和自动挂载冲突
- [ ] 对比 OpenAPI：`curl http://127.0.0.1:8000/openapi.json | diff - <(curl http://旧服务/openapi.json)`
- [ ] 跑一遍测试套件
- [ ] 部署：uvicorn 照旧可用，也可以换成 `pboot-web --app main run`

## 部署

uvicorn 依然是一等公民：

```console
$ uvicorn main:app --host 0.0.0.0 --port 8000
```

也可以用 Pboot 自带的 CLI（内部同样是 uvicorn）：

```console
$ pboot-web --app main run --host 0.0.0.0 --port 8000 --reload
```

多进程、反向代理、挂载子路径等见 [部署](deployment.md)。

## 常见问题

**Q：Pboot 和 FastAPI 能一起装吗？**
不能，它们是同一份内核的两个包，同时装没有意义。选一个即可。

**Q：为什么 Pboot 要改应用类名？**
因为九个包共用一个 `pboot` 命名空间，对外只暴露一个名字：应用类是
`pboot.web._internal.applications.Pboot`，从顶层 `from pboot import Pboot` 取。
`FastAPI` 这个名字不再保留（没有别名），搜到就得换，避免同一份代码里
分不清哪套内核在跑。

**Q：我的 FastAPI 项目用了 `app.on_event("startup")`，还能用吗？**
能用，但上游已经标记为废弃，建议改成 `lifespan=`：

```python
from contextlib import asynccontextmanager

from pboot import Pboot


@asynccontextmanager
async def lifespan(app: Pboot):
    # 启动前
    yield
    # 关闭后


app = Pboot(lifespan=lifespan)
```

**Q：需要改 `requirements.txt` 里的其它依赖吗？**
不需要额外装 ASGI 框架和校验库，它们由 `pboot-kernel` 与 `pboot-validator` 提供。
但**代码里的 import 要改**：模型基类换成 `from pboot.validator import BaseModel`，
ASGI 类型换成 `from pboot.kernel...`。类名、函数签名、行为与 FastAPI 写法一一对应，
改的只是导入路径。注意别混用——如果你的模型继承的是外部校验库的 `BaseModel`，
而 pboot-web 用的是 `pboot.validator`，两套类型系统互不认，会报校验不通过。

**Q：OpenAPI 文档里的 title 会变吗？**
不会。`Pboot(title="...")` 和 `FastAPI(title="...")` 生成一样的文档。

**Q：从 Flask 迁移过来的项目怎么办？**
用仓库里的 `tools/flask2pboot.py`，见 [迁移指南](migration-from-flask.md)。
