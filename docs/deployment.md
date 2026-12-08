# 部署

Pboot 同时实现两种服务器接口：同一个 `app` 对象交给 `pboot`（本项目自带的 Rust
运行时）就是 RSGI 应用（对象上直接有 `__rsgi__`），交给任何 ASGI 容器就是标准
ASGI 应用，都不需要额外的适配层。

只认 WSGI 的服务器（gunicorn 的 sync worker、waitress、mod_wsgi、uWSGI）也能跑，
但要经过 `pboot.web.wsgi` 这一层适配，见下面「WSGI 服务器」。两条原生接口仍然是
首选：WSGI 模式下每个请求占一个线程、响应整体缓冲、没有 lifespan。

## pboot 运行时（RSGI，默认）

```console
$ pip install pboot
$ pboot app:app --interface rsgi --host 0.0.0.0 --port 8000 --workers 4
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
app = Pboot(sync_inline=True)  # 或者 PBOOT_SYNC_INLINE=1
```

打开后 `def` 处理器直接跑在事件循环里，实测 17k → 36k rps，与 `async def` 持平。
**但处理器一旦阻塞，整个 worker 的并发都会停在那里**——拿不准就写 `async def`，
或者保持默认。

RSGI 协议本身的限制：

| 能力 | RSGI | 说明 |
| --- | --- | --- |
| lifespan / `on_event` | ✓ | 走运行时的 `__rsgi_init__` / `__rsgi_del__`，每个 worker 各一次 |
| WebSocket | ✓ | 收发、关闭都正常 |
| 请求体流式读 | ✗ | 只能整块读，`request.stream()` 只产出一块 |
| WebSocket 握手阶段返回 HTTP 响应 | ✗ | `websocket.http.response` 扩展不可用，改用 `close(code=...)` |
| `http.response.push` / `early_hint` | ✗ | 无对应能力，忽略 |

反过来，需要 ASGI 的场景（挂到别的 ASGI 容器、依赖某些 ASGI 中间件）用
`--interface asgi`，或直接把 `app` 交给任意 ASGI 服务器。

两点部署注意：运行时按 import string 加载目标（`module:attr`），多 worker 与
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

## WSGI 服务器

迁不走的老环境只给 WSGI 时，用适配器把 `app` 包一层。写一个模块，例如 `wsgi.py`：

```python
from app import app            # 你自己的 pboot 应用
from pboot.web.wsgi import wsgi_app

application = wsgi_app(app)
```

然后按服务器的习惯起：

```console
$ gunicorn wsgi:application -b 0.0.0.0:8000 -w 8          # sync worker
$ waitress-serve --listen=0.0.0.0:8000 wsgi:application    # 多线程
$ pboot-web --app app:app run --interface wsgi              # 本地调试用
```

`pboot-web run --interface wsgi` 是标准库 `wsgiref` 的线程化服务器，只用于本地；
它单进程、HTTP/1.0、没有 `--reload`，`--workers` 大于 1 会直接报错。

适配器做的事很少：把 environ 翻成 ASGI 的 `scope`，请求体按 `CONTENT_LENGTH` 读，
`receive()`/`send()` 接到 WSGI 的输入和 `start_response`。三个实现细节决定了它的行为：

| 行为 | 说明 |
| --- | --- |
| 每线程一个事件循环 | 请求在调用线程自己的循环上跑，第一次用到时创建，之后复用 |
| 就绪回调直跑 | 处理器不用等 I/O 时绕过 `run_until_complete()` 的 select，只在真等待时才退回正常循环 |
| 响应整体缓冲 | 先收齐 body 再 `start_response`，缺 `Content-Length` 时由适配器补上 |
| HEAD / 204 / 304 | HEAD 保留头、body 置空；204/304 去掉 `Content-Length` |
| 逐跳头 | `Connection`、`Transfer-Encoding` 这类按 PEP 3333 丢掉 |

实测（本机 macOS、16 核，`ab -k -c 64 -n 40000` 打一个返回 `{"ok":true,"n":42}` 的路由）：

| 配置 | 请求/秒 |
| --- | --- |
| pboot + gunicorn 8 sync worker（WSGI） | 3359 |
| 同样 8 worker 的纯 WSGI 空壳应用 | 3449 |
| pboot + uvicorn 8 worker（ASGI） | 6386 |

适配器本身的开销（同进程预热后取中位数，一次 JSON 请求）：ASGI 直调 13µs，走 WSGI
适配 65µs。65µs 里最大的一块曾经是 `run_until_complete()` 每请求进出一次事件循环——
macOS 上光是空 select 就要 80~150µs，所以加了「就绪回调直跑」的快路径，从 200µs 降到
65µs。跨线程把请求交给一个公共循环反而更慢（实测 349µs），没采用。

WSGI 模式下拿不到的东西，选之前先确认不需要：

| 能力 | WSGI 模式 |
| --- | --- |
| lifespan / `on_event` | ✗ 不触发，启动时要做的事改成首次使用就绪 |
| 流式响应 / SSE | ✗ 响应整体缓冲后才发 |
| WebSocket | ✗ WSGI 没有这个概念，另开 ASGI/RSGI 端口 |
| 客户端断开检测 | ✗ `receive()` 拿不到 disconnect，请求体读完就一直等 |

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
app.config.from_prefixed_env()  # 读取 PBOOT_ 前缀的环境变量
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
app.config["MAX_CONTENT_LENGTH"] = 16 * 1024 * 1024  # 16 MB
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
async def shutdown(): ...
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
