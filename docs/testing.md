# 测试

## 测试客户端

```python
from pboot import Pboot

app = Pboot(__name__)


@app.route("/")
async def index():
    return "ok"


def test_index():
    client = app.test_client()
    resp = client.get("/")
    assert resp.status_code == 200
    assert resp.data == b"ok"
```

客户端保留了 Flask 风格的接口：

| 方法 | 说明 |
| --- | --- |
| `client.get(url)` | GET 请求 |
| `client.post(url, json=...)` | POST 请求 |
| `client.put` / `patch` / `delete` / `head` / `options` | 其它方法 |
| `client.open(url, method="POST")` | 任意方法 |
| `client.request(method, url)` | 任意方法 |
| `client.websocket_connect(url)` | WebSocket 连接 |

和 Flask 一样，**测试客户端默认不跟随重定向**，
需要跟随时加 `follow_redirects=True`：

```python
resp = client.get("/login")
assert resp.status_code == 302

resp = client.get("/login", follow_redirects=True)
assert resp.status_code == 200
```

响应对象：

| 属性 | 说明 |
| --- | --- |
| `resp.status_code` | 状态码 |
| `resp.data` | 响应体（字节） |
| `resp.text` | 响应体（文本） |
| `resp.json()` | 解析成 JSON |
| `resp.headers` | 响应头 |
| `resp.status` | 状态字符串，如 `"200 OK"` |

## 会话事务

```python
def test_login(client):
    with client.session_transaction() as sess:
        sess["user"] = "alice"

    assert client.get("/me").json() == {"user": "alice"}
```

## pytest 集成

异步视图用 `pytest-asyncio`：

```python
import pytest


@pytest.mark.asyncio
async def test_async_view(client):
    resp = client.get("/")
    assert resp.status_code == 200
```

也可以在 `pyproject.toml` 里开启自动模式，省掉每个测试的标记：

```toml
[tool.pytest.ini_options]
asyncio_mode = "auto"
```

## 依赖覆盖

```python
from pboot import Depends


async def current_user() -> str:
    return "real"


@app.get("/me")
async def me(user: str = Depends(current_user)):
    return {"user": user}


def test_override():
    app.dependency_overrides[current_user] = lambda: "fake"
    try:
        assert app.test_client().get("/me").json() == {"user": "fake"}
    finally:
        app.dependency_overrides.clear()
```

## 测试 CLI

```python
def test_cli(app):
    runner = app.test_cli_runner()
    result = runner.invoke(cli, ["--app", "myapp", "routes"])
    assert result.exit_code == 0
```

## 自带应用上下文测试

```python
def test_app_context(app):
    with app.app_context():
        assert current_app.name == app.name
```
