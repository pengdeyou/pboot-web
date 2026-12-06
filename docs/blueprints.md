# 蓝图

蓝图是一组可以复用的路由与钩子，注册到应用上之后才会生效。

```python
from pboot import Blueprint

bp = Blueprint("api", __name__, url_prefix="/api")


@bp.get("/items/{item_id}")
async def item(item_id: int):
    return {"id": item_id}


@bp.route("/hello/<name>")
async def hello(name):
    return f"Hello {name}"


app.register_blueprint(bp)
```

蓝图里的两种路由风格与应用一致：路径含 `<>` 走 Flask 语义，否则走 FastAPI 语义。

## 注册

```python
app.register_blueprint(bp)
app.register_blueprint(bp, url_prefix="/v2")   # 覆盖前缀
```

同一个蓝图可以注册到多个应用，也可以用不同的前缀注册多次。

## 端点名

蓝图里的端点名带蓝图前缀，形式是 `蓝图名.视图名`：

```python
from pboot import url_for

url_for("api.item", item_id=3)   # "/api/items/3"
```

## 嵌套蓝图

```python
parent = Blueprint("parent", __name__, url_prefix="/parent")
child = Blueprint("child", __name__, url_prefix="/child")


@child.get("/items")
async def items():
    ...


parent.register_blueprint(child)
app.register_blueprint(parent)
```

访问路径是 `/parent/child/items`，端点名是 `parent.child.items`。

## 蓝图钩子

只对当前蓝图的路由生效：

```python
bp.before_request
bp.after_request
bp.teardown_request
bp.teardown_appcontext
bp.context_processor
bp.url_value_preprocessor
bp.url_defaults
bp.errorhandler
```

对整个应用生效：

```python
bp.before_app_request
bp.after_app_request
bp.teardown_app_request
bp.app_context_processor
bp.app_url_value_preprocessor
bp.app_url_defaults
bp.app_errorhandler
```

## 错误处理

```python
@bp.errorhandler(404)
async def not_found(exc):
    return {"error": "not found"}, 404
```

## 模板与静态文件

```python
bp = Blueprint(
    "blog",
    __name__,
    template_folder="templates",
    static_folder="static",
    static_url_path="/static",
)
```

蓝图里的模板优先在蓝图自己的模板目录里查找。

带 `static_folder` 的蓝图会自动挂载静态文件，路径是
`{url_prefix}/{static_url_path}/<文件名>`，端点名是 `蓝图名.static`：

```python
bp = Blueprint("cdn", __name__, static_folder="assets")
app.register_blueprint(bp, url_prefix="/assets")

# 访问 /assets/assets/logo.png
# url_for("cdn.static", filename="logo.png")
```

`static_url_path` 不填时，默认取静态目录名（这里是 `assets`）。

## 延迟注册

蓝图可以先定义，注册到应用时再执行函数：

```python
def setup(state):
    state.app.add_url_rule("/late", "late", late_view)


bp.record(setup)
```

## 使用 FastAPI 的 APIRouter

如果需要 FastAPI 的完整能力（依赖、全局响应模型、标签等），
可以直接用 `APIRouter`，用 `include_router` 挂到应用上：

```python
from pboot import APIRouter

router = APIRouter(prefix="/v2", tags=["v2"])


@router.get("/items")
async def items():
    ...


app.include_router(router)
```
