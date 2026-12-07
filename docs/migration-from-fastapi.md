# 从 FastAPI 迁移

Pboot 的路由、类型校验、依赖注入、OpenAPI 这一层与 FastAPI 同形，`@app.get`、
`Annotated[str, Query(...)]`、`Depends`、`response_model`、`APIRouter`、`app.middleware("http")`、
`BackgroundTasks`、WebSocket、lifespan 都能照抄。所以迁移通常是三步：改 import、把模型
换成 `pboot.validator`、把响应类/中间件的包路径换过来。

迁移之后还能白拿一层 Flask 风格的东西（模板、会话、蓝图、钩子），但**不必**用——
纯 FastAPI 风格的应用不用开请求上下文，性能也更好。

## 一、换掉 import

| FastAPI / Starlette | Pboot |
| --- | --- |
| `from fastapi import FastAPI` | `from pboot import Pboot` |
| `app = FastAPI()` | `app = Pboot()` |
| `from fastapi import APIRouter, Depends, Query, Path, Body, Header, Cookie, Form, File, HTTPException, BackgroundTasks, Request, WebSocket` | 同一个 `from pboot import ...`，名字全在 |
| `from fastapi.responses import JSONResponse, PlainTextResponse, RedirectResponse, StreamingResponse, FileResponse, HTMLResponse` | `from pboot.web.responses import ...` |
| `from fastapi.staticfiles import StaticFiles` | `from pboot.web.staticfiles import StaticFiles` |
| `from fastapi.middleware.cors import CORSMiddleware` | `from pboot.web.middleware.cors import CORSMiddleware` |
| `from starlette.middleware.base import BaseHTTPMiddleware` | `from pboot.web.middleware import Middleware`（同 `BaseHTTPMiddleware` 语义） |
| `from fastapi.security import OAuth2PasswordBearer, HTTPBearer, ...` | `from pboot.web.security import ...` |
| `from fastapi.encoders import jsonable_encoder` | `from pboot.web.encoders import jsonable_encoder` |
| `from fastapi.testclient import TestClient` | `app.test_client()`（自带，不需要额外 import） |
| `from pydantic import BaseModel, Field` | `from pboot.validator import BaseModel, Field` |

启动方式两种都行，`uvicorn` 不用换：

```console
$ uvicorn app:app --reload
$ pboot-web --app app:app run --port 8000        # 自带 RSGI 运行时
```

## 二、模型：`pboot.validator` 不是 pydantic

Pboot 的校验层是自带的 `pboot.validator`，它按 pydantic 的 API 写（`BaseModel`、`Field`、
`field_validator`、`model_validator`、`model_dump()`、`model_validate()`、`ConfigDict`
都在），但不依赖 pydantic，两套类型系统互不认。

```python
from pboot.validator import BaseModel, Field


class Item(BaseModel):
    name: str
    price: float = Field(default=0.0, ge=0)


@app.post("/items", response_model=Item, status_code=201)
async def create(item: Item):
    return item
```

如果保留了 `from pydantic import BaseModel`，声明请求体会在**注册路由时**直接报错，不会
静默降级成查询参数：

```
ForeignModelError: <class 'Item'> 继承的是一个外部 BaseModel，而 Pboot 的校验层是
pboot.validator，两套类型系统互不认。把 `from pydantic import BaseModel` 改成
`from pboot.validator import BaseModel` 即可。
```

三种处理方式，按侵入程度选：

1. 业务模型直接换成 `pboot.validator.BaseModel`（推荐，绝大多数情况只是改一行 import）；
2. 必须复用第三方 pydantic 模型时，在边界上转换：用 `pboot.validator.BaseModel` 定义入口
   模型，进视图后再 `Model.model_validate(pydantic_obj.model_dump())`；
3. 只当普通返回值（不是请求体、不是 `response_model`）用的模型，原样返回即可，序列化走
   `jsonable_encoder`，不参与校验。

## 三、会照抄的部分

以下几块与 FastAPI 完全同形，迁移时基本不用动：

```python
from typing import Annotated

from pboot import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status

router = APIRouter(prefix="/items", tags=["items"])


async def get_token(authorization: str = Header(...)) -> str:
    if not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="bad token")
    return authorization[7:]


@router.get("/{item_id}", response_model=Item)
async def read(item_id: int, q: Annotated[str | None, Query(max_length=50)] = None,
               token: str = Depends(get_token)):
    return {"name": q or str(item_id), "price": 0.0}


@router.post("/", status_code=status.HTTP_201_CREATED)
async def create(item: Item, tasks: BackgroundTasks):
    tasks.add_task(send_mail, item.name)
    return item


app.include_router(router)
```

逐项对照：

| 能力 | 说明 |
| --- | --- |
| 路径/查询/请求头/Cookie/表单/文件参数 | `Path` / `Query` / `Header` / `Cookie` / `Form` / `File`，`Annotated` 与默认值两种写法都支持 |
| 请求体与校验 | 声明 `BaseModel` 参数即校验，失败返回 422 与字段级错误 |
| 依赖注入 | `Depends`，依赖可嵌套；`yield` 形式的依赖会在请求结束后收尾 |
| 路由分组 | `APIRouter(prefix=..., tags=..., dependencies=...)` + `include_router` |
| 响应模型 | `response_model=` 过滤多余字段，`status_code=` 指定默认状态码，`responses=` 补文档 |
| OpenAPI | `/openapi.json`、`/docs`、`/redoc` 默认开启，`title` / `version` / `description` 走构造参数 |
| 中间件 | `@app.middleware("http")` 与 `app.add_middleware(...)` |
| 异常 | `HTTPException(status_code, detail)`、`@app.exception_handler(...)`、`app.add_exception_handler(...)` |
| 生命周期 | `app.router.lifespan_context = lifespan`，或 `@app.on_event("startup")` |
| 后台任务 | `BackgroundTasks.add_task(...)`，响应发出后执行 |
| WebSocket | `@app.websocket("/ws")`，`ws.accept() / receive_text() / send_text() / close()` |
| 挂载 | `app.mount("/static", StaticFiles(directory="static"))` |
| 测试 | `app.test_client()`，`.json()` / `.status_code` / `.data` |

## 四、需要留意的差异

**请求上下文默认不开。** `Pboot()` 不压 Flask 风格上下文，`request` 代理、`g`、`session`、
`before_request`、蓝图、`@app.route` 都不生效，注册时直接 `RuntimeError`。纯 FastAPI 风格
不需要它；一旦混入 Flask 风格的东西，构造时加 `flask_context=True`，代价是每请求约 11 µs。

**`Request` 对象是 Pboot 自己的包装。** FastAPI 风格的 `Request` 参数上照旧有
`request.headers`、`request.query_params`、`await request.json()`、`await request.body()`，
表单要 `await request.form()`。Flask 风格的别名（`request.args`、`request.path`、
`request.remote_addr`）挂在请求上下文代理上，也就是要 `flask_context=True` 才有。

**响应类走 `pboot.web.responses`。** `StreamingResponse`、`FileResponse`、`JSONResponse`、
`PlainTextResponse`、`HTMLResponse`、`RedirectResponse` 都在。从 `starlette.responses`
导入的类**不能**直接塞给 Pboot 的 `response_class`——换成上表路径再试。

**校验错误的响应体形状一致**（`{"detail": [{"loc": ..., "msg": ..., "type": ...}]}`），
前端按 FastAPI 的错误结构解析的代码不用改。

**`TestClient` 换成了 `app.test_client()`。** 返回值提供 `.status_code` / `.data` /
`.headers` / `.json()`，默认不跟随重定向；需要跟随就 `follow_redirects=True`。它底层仍是
httpx，但不要再去 `from fastapi.testclient import TestClient` 包一层。

**lifespan 在 RSGI 下也有效**：`pboot-web run` 会走运行时的 `__rsgi_init__` / `__rsgi_del__`，
每个 worker 各跑一次；连数据库、预热缓存放这里，别放模块顶层（多 worker 会重复执行）。

## 五、五处会变的行为

这些是「不报错、但字节或语义和 FastAPI 不同」的地方，逐字节对比测试会撞上：

| 行为 | FastAPI | Pboot | 影响 |
| --- | --- | --- | --- |
| `redirect("/x")` | `RedirectResponse` 默认 **307** | **302** | 307 保留方法（POST 还 POST），302 会变 GET；需要 307 就 `RedirectResponse("/x", status_code=307)` |
| FastAPI 风格路由的 JSON | `{"a":1}` | `{"a":1}` | 完全一致 |
| Flask 风格路由的 JSON | — | `{"a":1}\n` | 结尾多一个换行（Flask 语义），逐字节比对时差 1 字节 |
| 路由未匹配的 404 | `{"detail":"Not Found"}` | 同左 | 一致；但 Flask 风格视图里 `abort(404)` 返回的是 **HTML 错误页** |
| 路径里含 `<>` | 不支持 | 注册成 Flask 风格 | FastAPI 项目路径里没有 `<>`，实际不会遇到 |

还有一个静态目录的坑：应用默认把 `static/` 挂到 `/static`，而且**优先于**同前缀的自定义
`mount()`。想在 `/static` 上挂自己的 `StaticFiles`，要么换前缀，要么关掉自动挂载：

```python
app = Pboot(__name__, static_folder=None)
app.mount("/static", StaticFiles(directory="assets"), name="assets")
```

## 六、迁移后多出来的东西

这些是 FastAPI 侧没有、但在 Pboot 里现成可用的：

| 能力 | 用法 |
| --- | --- |
| Flask 风格路由 | `@app.route("/x/<int:id>")`，返回 `str` 即 HTML，返回 `dict` 即 JSON |
| 服务端模板 | `render_template(...)`、`stream_template(...)`，Jinja 环境可配 |
| 会话与闪存 | `session[...]`、`flash()`、`get_flashed_messages()`（需 `SECRET_KEY`） |
| 请求钩子 | `before_request` / `after_request` / `teardown_request` |
| 蓝图 | `Blueprint(...)`，支持嵌套与蓝图级钩子 |
| 信号 | `pboot.web.signals` 下的 `request_started` / `request_finished` 等 |
| CLI | `pboot-web run / routes / shell`，`@app.cli.command()` 自定义 |
| 固定头快路径 | `json_bytes_response(body)`、`arrow_bytes_response(body)`，省掉逐请求重建响应头 |
| SSE | `EventSourceResponse` + `ServerSentEvent` |
| 数据库分块 | `db.stream_json(...)`（pboot-pbatis），边查边发，首字节从「查完」提前到「第一块」 |

## 七、流式响应的两种写法

FastAPI 时代是 `return StreamingResponse(it(), media_type="application/x-ndjson")`，
这里仍然可用；另外多了一条更省事的：**直接把生成器返回**。

```python
from pboot.web.responses import StreamingResponse


@app.get("/a")
async def via_response():
    async def it():
        for i in range(10):
            yield f"{i}\n".encode()
    return StreamingResponse(it(), media_type="text/plain")


@app.get("/b")
async def via_generator():
    def it():
        for i in range(10):
            yield f"{i}\n".encode()
    return it()          # 同步生成器也直接分块，不需要包一层
```

别用 `Response(generator)` 包：`Response` 会按字节序列化内容，生成器会报
`AttributeError: 'generator' object has no attribute 'encode'`。客户端中途断开时框架会关掉
迭代器，底层连接随请求一起收尾。

## 八、迁移检查清单

- [ ] `FastAPI()` → `Pboot()`，`FastAPI` 相关 import 换成 `pboot`
- [ ] `pydantic.BaseModel` → `pboot.validator.BaseModel`（含 `Field`、校验器）
- [ ] 响应类、`StaticFiles`、`CORSMiddleware`、`BaseHTTPMiddleware`、`security` 的包路径换掉
- [ ] `TestClient` → `app.test_client()`
- [ ] 混用了 Flask 风格路由/钩子/会话的，加 `flask_context=True`
- [ ] 部署脚本里的 `uvicorn` 可保留，也可以换 `pboot-web run`
- [ ] 跑一遍测试，重点看 422 错误结构、`/openapi.json`、流式响应头
