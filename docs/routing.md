# 路由

## 注册路由

### 用方法装饰器（FastAPI 风格）

```python
@app.get("/items")
@app.post("/items")
async def items():
    ...
```

可用方法：`get`、`post`、`put`、`patch`、`delete`、`head`、`options`、`trace`、`query`。

### 用 `route` 装饰器（Flask 风格）

```python
@app.route("/items", methods=["GET", "POST"])
async def items():
    ...
```

也可以直接注册函数：

```python
async def items():
    ...

app.add_url_rule("/items", "items", items)
```

### 路径转换器

Flask 风格的 `<>` 语法支持 Werkzeug 的转换器写法，Pboot 映射到自己的路径转换器：

| 写法 | 含义 | 例子 |
| --- | --- | --- |
| `<name>` | 字符串（默认） | `/user/<name>` |
| `<int:name>` | 整数 | `/user/<int:id>` |
| `<float:name>` | 浮点数 | `/item/<float:price>` |
| `<path:name>` | 包含斜杠的路径 | `/files/<path:subpath>` |
| `<uuid:name>` | UUID | `/user/<uuid:uid>` |

FastAPI 风格用 `{}` 加类型标注：

```python
@app.get("/items/{item_id}")
async def read_item(item_id: int):
    ...
```

## 请求参数

### 路径参数

```python
@app.get("/items/{item_id}")
async def read_item(item_id: int):
    ...
```

### 查询参数

```python
from typing import Annotated

from pboot import Query


@app.get("/search")
async def search(q: Annotated[str, Query(max_length=50)] = "", page: int = 1):
    ...
```

也可以直接用 `Query` 作为默认值：

```python
@app.get("/search")
async def search(q: str | None = Query(None, description="关键词")):
    ...
```

### 请求体

用声明式模型声明：

```python
from pboot.validator import BaseModel


class Item(BaseModel):
    name: str
    price: float = 0.0


@app.post("/items")
async def create_item(item: Item):
    return item
```

模型会被自动校验，校验失败返回 422 与详细错误。

表单与文件上传：

```python
from pboot import File, Form, UploadFile


@app.post("/upload")
async def upload(name: str = Form(...), file: UploadFile = File(...)):
    ...
```

## 依赖注入

```python
from pboot import Depends


async def current_user() -> str:
    return "alice"


@app.get("/me")
async def me(user: str = Depends(current_user)):
    return {"user": user}
```

依赖本身也可以有依赖，形成依赖树：

```python
async def token() -> str:
    return "secret"


async def current_user(t: str = Depends(token)) -> str:
    return f"user-of-{t}"
```

## 依赖注入与 Flask 风格

Flask 风格路由不使用依赖注入，路径参数直接作为关键字参数传入，
需要请求对象时声明 `request` 参数：

```python
@app.route("/items/<int:item_id>")
async def read_item(item_id, request):
    ...
```

## 响应

### 状态码与响应头

```python
@app.get("/items", status_code=201)
async def create():
    return {"ok": True}
```

### 手动构造响应

```python
from pboot import Response


@app.get("/raw")
async def raw():
    return Response("raw body", media_type="text/plain")
```

### 响应模型

```python
class Out(BaseModel):
    id: int
    name: str


@app.get("/out", response_model=Out)
async def read():
    return {"id": 1, "name": "x", "secret": "dropped"}
```

`secret` 字段会在响应中被过滤掉。

## 异常

```python
from pboot import HTTPException


@app.get("/missing")
async def missing():
    raise HTTPException(status_code=404, detail="没有这个资源")
```

也可以用 Flask 风格的 `abort`：

```python
from pboot import abort


@app.get("/missing")
async def missing():
    abort(404, "没有这个资源")
```

### 全局错误处理

```python
@app.errorhandler(404)
async def not_found(exc):
    return {"error": "not found"}, 404


@app.errorhandler(ValueError)
async def value_error(exc):
    return {"error": str(exc)}, 400
```

## 后台任务

```python
from pboot import BackgroundTasks


@app.post("/send")
async def send(tasks: BackgroundTasks):
    tasks.add_task(send_email, "user@example.com")
    return {"scheduled": True}
```

任务在响应返回之后执行。

## 路由命名与反向查找

```python
@app.get("/items/{item_id}", name="item")
async def read_item(item_id: int):
    ...
```

```python
from pboot import url_for

url_for("item", item_id=3)   # "/items/3"
```

蓝图里的路由端点名是 `蓝图名.视图名`，例如 `url_for("api.item", item_id=3)`。

## WebSocket

```python
from pboot import WebSocket


@app.websocket("/ws")
async def ws(socket: WebSocket):
    await socket.accept()
    await socket.send_text("hello")
    await socket.close()
```
