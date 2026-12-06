# 部署

Pboot 同时实现两种服务器接口：同一个 `app` 对象交给 uvicorn / gunicorn 是 ASGI
应用，交给 Granian 就是 RSGI 应用（对象上直接有 `__rsgi__`），不需要额外的适配层。

## Granian（RSGI，默认）

```console
$ pip install "pboot-web[rsgi]"
$ granian --interface rsgi app:app --host 0.0.0.0 --port 8000 --workers 4
```

或者用 `pboot-web run`，默认接口就是 rsgi：

```console
$ pboot-web --app app:app run --host 0.0.0.0 --port 8000 --workers 4
```

RSGI 下请求和响应都是原生调用：请求体读一次，普通响应一次 `response_bytes`，
流式响应走 `response_stream`，`FileResponse` 走 `response_file`（交给服务器
零拷贝发文件）。中间没有 ASGI 的 `receive()`/`send()` 消息往返。

## 同步处理器的执行位置

`def` 写法的处理器默认进线程池，处理器里调用阻塞 API（数据库驱动、`requests`、
文件 IO）不会卡住事件循环。代价是每个请求一次跨线程交接，实测约 30µs：同一个两行
处理器，`def` 是 17k rps，`async def` 是 45k。

内部不阻塞的处理器可以打开内联执行，省掉这次交接：

```python
app = Pboot(sync_inline=True)   # 或者 PBOOT_SYNC_INLINE=1
```

打开后 `def` 处理器直接跑在事件循环里，实测 17k → 36k rps，与 `async def` 持平。
**但处理器一旦阻塞，整个 worker 的并发都会停在那里**——拿不准就写 `async def`，
或者保持默认。

RSGI 协议本身的限制：

| 能力 | RSGI | 说明 |
| --- | --- | --- |
| lifespan / `on_event` | ✓ | 走 Granian 的 `__rsgi_init__` / `__rsgi_del__`，每个 worker 各一次 |
| WebSocket | ✓ | 收发、关闭都正常 |
| 请求体流式读 | ✗ | 只能整块读，`request.stream()` 只产出一块 |
| WebSocket 握手阶段返回 HTTP 响应 | ✗ | `websocket.http.response` 扩展不可用，改用 `close(code=...)` |
| `http.response.push` / `early_hint` | ✗ | 无对应能力，忽略 |

反过来，需要 ASGI 的场景（挂到别的 ASGI 容器、依赖某些 ASGI 中间件）继续用
uvicorn 或 `granian --interface asgi`。

两点部署注意：Granian 按 import string 加载目标（`module:attr`），多 worker 与
`--reload` 下不能用「函数返回 app」的工厂写法；另外它在父进程和每个 worker 里
各导入一次目标模块，import 期的副作用会重复执行，连数据库、预热缓存这类工作
应该放进 lifespan，那里每个 worker 只跑一次。

## uvicorn

```console
$ uvicorn app:app --host 0.0.0.0 --port 8000
```

生产环境建议多进程：

```console
$ uvicorn app:app --host 0.0.0.0 --port 8000 --workers 4
```

同样的多进程也能用 `pboot-web run` 起，显式指定 ASGI 接口：

```console
$ pboot-web --app app:app run --interface asgi --host 0.0.0.0 --port 8000 --workers 4
```

## gunicorn

```console
$ gunicorn app:app -k uvicorn.workers.UvicornWorker -b 0.0.0.0:8000 -w 4
```

## 挂载在子路径

应用挂在 `/api` 下面时：

```console
$ uvicorn app:app --root-path /api
```

```python
app.root_path = "/api"
```

挂载到另一个 ASGI 应用里：

```python
from pboot import Pboot

main = Pboot(__name__)
main.mount("/api", api_app)
```

## 代理

在 Nginx 后面运行时代理头要透传：

```nginx
server {
    listen 80;
    server_name example.com;

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

## 配置

生产环境不要把密钥写进代码：

```console
$ export PBOOT_SECRET_KEY=$(openssl rand -hex 32)
```

```python
app.config.from_prefixed_env()   # 读取 PBOOT_ 前缀的环境变量
```

常用配置：

| 配置 | 说明 |
| --- | --- |
| `SECRET_KEY` | 会话签名密钥，生产环境必须设置 |
| `SESSION_COOKIE_SECURE` | 生产环境建议设为 `True` |
| `SESSION_COOKIE_SAMESITE` | 跨站场景设 `None` 并配 `SESSION_COOKIE_DOMAIN` |
| `MAX_CONTENT_LENGTH` | 请求体大小上限，超过返回 413 |
| `DEBUG` | 调试模式，等价于 `app.debug` |

## 限制请求体大小

生产环境建议给请求体加一个上限，避免大包拖垮服务：

```python
app.config["MAX_CONTENT_LENGTH"] = 16 * 1024 * 1024   # 16 MB
```

也可以在创建应用时用构造参数（优先级更高）：

```python
app = Pboot(__name__, max_body_size=16 * 1024 * 1024)
```

超过上限的请求会得到 `413 Content Too Large`。

## 优雅退出

```python
import signal

from pboot import Pboot

app = Pboot(__name__)


@app.on_event("shutdown")
async def shutdown():
    ...
```

## 后台任务

进程内的后台任务只在单进程里可靠。需要可靠执行的任务建议交给
Celery、RQ、arq 之类的独立队列：

```python
from pboot import BackgroundTasks


@app.post("/send")
async def send(tasks: BackgroundTasks):
    tasks.add_task(do_work, payload)
    return {"scheduled": True}
```

## 健康检查

```python
@app.route("/health")
async def health():
    return {"status": "ok"}
```

## 检查清单

- [ ] 设置了 `SECRET_KEY`，且各进程一致
- [ ] `SESSION_COOKIE_SECURE = True`（HTTPS 环境）
- [ ] 用多进程或多实例部署
- [ ] 配置了代理头透传
- [ ] 关掉调试模式
