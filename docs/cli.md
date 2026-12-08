# 命令行

安装后可以使用 `pboot-web` 命令。

```console
$ pboot-web --help
```

## 指定应用

```console
$ pboot-web --app myapp run
$ pboot-web --app "myapp.app:app" run
```

也可以用环境变量：

```console
$ export PBOOT_APP=myapp.app
$ pboot-web run
```

`--app` 支持三种写法：

| 写法 | 含义 |
| --- | --- |
| `myapp` | 在模块 `myapp` 里找名为 `app` 的应用 |
| `myapp:app` | 模块 `myapp` 里名为 `app` 的对象 |
| `myapp:create_app` | 模块 `myapp` 里的工厂函数 |

当前工作目录会自动加入模块搜索路径，所以在项目根目录里直接写
`pboot-web --app app run` 就能加载同目录下的 `app.py`。

## run

```console
$ pboot-web run --host 0.0.0.0 --port 8000 --reload
```

| 参数 | 说明 |
| --- | --- |
| `--host` | 监听地址，默认 `127.0.0.1` |
| `--port` | 监听端口，默认 `8000` |
| `--reload` | 代码变更后自动重载 |
| `--workers` | 工作进程数 |
| `--root-path` | 应用挂载的子路径前缀 |
| `--interface` | `rsgi`（默认，原生协议）、`asgi` 或 `wsgi` |
| `--runtime-threads` | 每个 worker 的运行线程数，默认 `1` |
| `--access-log` | 打印每个请求，默认关闭 |

默认用 RSGI 接口跑：请求不经过 ASGI 消息层，响应是一次 `proto.response_*` 调用。
需要 ASGI（比如挂到别的 ASGI 容器里、复用现成的 ASGI 中间件）时加
`--interface asgi`：

```console
$ pip install pboot                       # 运行时
$ pboot-web run --interface asgi          # 走标准 ASGI 三参数协议
```

只认 WSGI 的服务器 / 本地验证 WSGI 适配器时用 `--interface wsgi`：

```console
$ pboot-web --app app:app run --interface wsgi
```

这条走标准库 `wsgiref` 的线程化服务器：单进程、HTTP/1.0，`--workers` 大于 1 与
`--reload` 会直接报错。生产请用 gunicorn 的 sync worker 或 waitress 加载
`wsgi:application`，见[部署](deployment.md)里的「WSGI 服务器」一节。

`--reload` 和多进程都要按名字重新导入应用，所以 `--app` 要写成可导入的形式。

## routes

列出所有注册的路由：

```console
$ pboot-web routes
GET  /api/items/{item_id}   api.item
GET  /hello/{name}           hello
GET  /openapi.json           openapi
GET  /docs                   swagger_ui_html
```

选项：`--sort endpoint|methods|rule`、`--all-methods`（显示 HEAD/OPTIONS）。

## shell

在应用上下文里启动交互式 shell：

```console
$ pboot-web shell
Python 3.13.0 on darwin
App: myapp
>>> current_app
<Pboot ...>
```

## 应用自定义命令

扩展可以用 `app.cli` 注册自己的命令：

```python
@app.cli.command()
def seed():
    """填充数据库。"""
    from pboot import current_app

    click.echo(f"seeding {current_app.name}")
```

```console
$ pboot-web seed
seeding myapp
```

命令会自动在应用上下文里执行。自定义命令也会出现在 `pboot-web --help` 里。

## 调试模式

```console
$ pboot-web --debug run
```

或者设置环境变量：

```console
$ export PBOOT_DEBUG=1
```

## 环境变量

| 变量 | 说明 |
| --- | --- |
| `PBOOT_APP` | 要加载的应用 |
| `PBOOT_DEBUG` | 开启调试模式 |
| `PBOOT_SKIP_DOTENV` | 跳过 `.env` 加载 |
