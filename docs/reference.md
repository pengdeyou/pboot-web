# API 速查

## 应用类

Pboot 4.0 的应用类保留 Flask 3.x 的绝大部分公开方法，
下面按用途列出对照关系。

### 创建与配置

| API | 说明 |
| --- | --- |
| `Pboot(import_name, **kwargs)` | 创建应用，`import_name` 用于定位模板与静态目录 |
| `Pboot(..., template_folder=..., static_folder=..., static_url_path=...)` | 指定模板目录与静态目录（Flask 风格） |
| `app.config` | 配置字典，支持 `from_envvar` / `from_prefixed_env` / `from_pyfile` / `from_object` / `from_file` / `from_mapping` / `get_namespace` |
| `app.config_class` | 配置类，默认 `core.Config` |
| `app.default_config` | 默认配置项，可被子类覆盖 |
| `app.debug` | 调试模式 |
| `app.testing` | 是否处于测试模式 |
| `app.secret_key` | 会话签名密钥 |
| `app.logger` | 应用日志器 |

### 路由

| API | 说明 |
| --- | --- |
| `app.route(rule, **options)` | 注册 Flask 风格路由 |
| `app.get/post/put/patch/delete/head/options/trace/query(path, **kwargs)` | FastAPI 风格路由 |
| `app.add_url_rule(rule, endpoint, view_func, **options)` | 注册路由 |
| `app.endpoint(endpoint)` | 给视图函数指定端点名 |
| `app.url_for(endpoint, **values)` | 反向生成 URL，支持 `_external` / `_anchor` / `_method` / `_scheme` |
| `app.url_path_for(name, **params)` | 按路由名反向查找 URL |
| `app.url_defaults(f)` | 注册 URL 默认值 |
| `app.url_value_preprocessor(f)` | 注册 URL 参数预处理器 |

### 请求处理钩子

| API | 说明 |
| --- | --- |
| `app.before_request(f)` | 请求前钩子 |
| `app.after_request(f)` | 请求后钩子 |
| `app.teardown_request(f)` | 请求结束钩子 |
| `app.teardown_appcontext(f)` | 应用上下文结束钩子 |
| `app.context_processor(f)` | 模板上下文处理器 |
| `app.errorhandler(code_or_exception)` | 错误处理器 |
| `app.register_error_handler(code_or_exception, f)` | 同上 |
| `app.handle_http_exception(e)` / `handle_user_exception(e)` / `handle_exception(e)` | 异常处理入口 |
| `app.should_ignore_error(e)` | 是否忽略该异常 |

### 蓝图

| API | 说明 |
| --- | --- |
| `app.register_blueprint(bp, **options)` | 注册蓝图，也可以传 `APIRouter` |
| `app.include_router(router, **kwargs)` | 挂载 FastAPI 风格的路由 |
| `app.iter_blueprints()` | 遍历已注册蓝图 |

### 模板

| API | 说明 |
| --- | --- |
| `app.jinja_env` | Jinja 环境 |
| `app.jinja_loader` | 模板加载器 |
| `app.jinja_environment` | Jinja 环境类，可覆盖 |
| `app.jinja_options` | Jinja 默认选项 |
| `app.create_jinja_environment()` | 创建 Jinja 环境 |
| `app.create_global_jinja_loader()` | 创建全局模板加载器 |
| `app.select_jinja_autoescape()` | 自动转义策略 |
| `app.template_filter(name)` / `add_template_filter(name)` | 注册过滤器 |
| `app.template_test(name)` / `add_template_test(name)` | 注册测试 |
| `app.template_global(name)` / `add_template_global(name)` | 注册全局变量 |
| `app.update_template_context(context)` | 合并模板上下文 |

### 上下文

| API | 说明 |
| --- | --- |
| `app.app_context()` | 应用上下文管理器 |
| `app.request_context(path)` | 请求上下文管理器 |
| `app.test_request_context(path)` | 同上（测试用） |
| `app.copy_current_request_context` | 见 `pboot.web.copy_current_request_context` |
| `app.has_app_context()` / `has_request_context()` | 见 `pboot-web` 顶层导出 |

### 资源

| API | 说明 |
| --- | --- |
| `app.static_folder` / `app.static_url_path` | 静态目录与挂载路径 |
| `app.has_static_folder` | 是否有静态目录 |
| `app.send_static_file(filename)` | 发送静态文件 |
| `app.get_send_file_max_age(filename)` | 静态文件缓存时间 |
| `app.open_resource(resource)` | 打开应用目录下的文件 |
| `app.open_instance_resource(resource)` | 打开实例目录下的文件 |
| `app.instance_path` | 实例目录 |
| `app.auto_find_instance_path()` | 自动定位实例目录 |

### 响应

| API | 说明 |
| --- | --- |
| `app.make_response(rv)` | 把返回值转成响应 |
| `app.redirect(location, code=302)` | 重定向响应 |

### 会话

| API | 说明 |
| --- | --- |
| `app.session_interface` | 会话接口 |
| `app.session_interface_class` | 会话接口类，可覆盖 |
| `app.permanent_session_lifetime` | 永久会话有效期 |

### 测试与命令行

| API | 说明 |
| --- | --- |
| `app.test_client(**kwargs)` | 测试客户端 |
| `app.test_cli_runner(**kwargs)` | CLI 测试运行器 |
| `app.cli` | 命令组，扩展可用 `@app.cli.command()` 注册命令 |
| `app.make_shell_context()` | shell 上下文 |

### 运行

| API | 说明 |
| --- | --- |
| `app.run(host, port, **kwargs)` | 用 uvicorn 启动 |
| `app.asgi_app` | ASGI 应用对象本身 |

## 蓝图类

| API | 说明 |
| --- | --- |
| `Blueprint(name, import_name, ...)` | 创建蓝图 |
| `bp.route(rule, **options)` | Flask 风格路由 |
| `bp.get/post/put/patch/delete/head/options/trace/query(path, **kwargs)` | FastAPI 风格路由 |
| `bp.add_url_rule(rule, endpoint, view_func, **options)` | 注册路由 |
| `bp.endpoint(endpoint)` | 指定端点名 |
| `bp.before_request` / `after_request` / `teardown_request` / `teardown_appcontext` | 蓝图级钩子 |
| `bp.before_app_request` / `after_app_request` / `teardown_app_request` | 应用级钩子 |
| `bp.context_processor` / `app_context_processor` | 模板上下文 |
| `bp.url_defaults` / `app_url_defaults` | URL 默认值 |
| `bp.url_value_preprocessor` / `app_url_value_preprocessor` | URL 参数预处理 |
| `bp.errorhandler(code_or_exception)` | 蓝图级错误处理 |
| `bp.app_errorhandler(code_or_exception)` | 应用级错误处理 |
| `bp.record(func)` / `bp.record_once(func)` | 延迟注册 |
| `bp.register_blueprint(bp, **options)` | 嵌套蓝图 |
| `bp.template_folder` / `static_folder` / `static_url_path` | 目录配置；带 `static_folder` 的蓝图会自动挂载静态文件 |
| `bp.open_resource(resource)` / `send_static_file(filename)` | 资源读取 |

## 已移除的 API

以下 API 依赖 Flask/Werkzeug 的内部实现，在 ASGI 架构下没有对应物：

| API | 原因 | 替代 |
| --- | --- | --- |
| `app.wsgi_app` | WSGI 已不适用 | 直接把应用交给 ASGI 服务器 |
| `app.url_map` / `url_map_class` / `url_rule_class` | Werkzeug 路由表 | pboot 路由表，`app.routes` |
| `app.create_url_adapter(request)` | Werkzeug 适配器 | `app.url_path_for(name, **params)` |
| `app.raise_routing_exception` / `inject_url_defaults` / `handle_url_build_error` | Werkzeug 内部 | `app.url_for` 会直接抛 `BuildError` |
| `app.dispatch_request` / `full_dispatch_request` / `finalize_request` | Flask 的分发流水线 | 由 ASGI 中间件与路由处理器接管 |
| `app.preprocess_request` / `process_response` | 同上 | `before_request` / `after_request` |
| `app.do_teardown_request` / `do_teardown_appcontext` | 同上 | `teardown_request` / `teardown_appcontext` |
| `app.make_default_options_response` | Werkzeug 的 OPTIONS 处理 | 路由自动处理 OPTIONS |
| `app.make_aborter` / `aborter_class` | Werkzeug 的异常构造 | `abort()` / `HTTPException` |
| `app.trap_http_exception` | Werkzeug 异常归类 | `errorhandler` 直接按状态码匹配 |
| `app.app_ctx_globals_class` | Werkzeug 的全局对象 | `pboot.web.g` |

## 文件与下载

| API | 说明 |
| --- | --- |
| `send_file(path, mimetype=None, as_attachment=False, download_name=None)` | 发送文件，路径或文件对象；默认内联展示 |
| `send_from_directory(directory, path, ...)` | 发送目录下的文件，**不允许**访问目录之外 |
| `safe_join(directory, *paths)` | 安全拼接路径，越界时抛 404 |

`send_from_directory` 可以直接使用用户输入，不会被 `../` 之类的路径穿越：

```python
from pboot import send_from_directory


@app.route("/download/<name>")
async def download(name):
    return send_from_directory("/var/www/uploads", name)
```

## 文件与下载

| API | 说明 |
| --- | --- |
| `send_file(path, mimetype=None, as_attachment=False, download_name=None)` | 发送文件，路径或文件对象；默认内联展示 |
| `send_from_directory(directory, path, ...)` | 发送目录下的文件，**不允许**访问目录之外 |
| `safe_join(directory, *paths)` | 安全拼接路径，越界时抛 404 |

`send_from_directory` 可以直接使用用户输入，不会被 `../` 之类的路径穿越：

```python
from pboot import send_from_directory


@app.route("/download/<name>")
async def download(name):
    return send_from_directory("/var/www/uploads", name)
```

## 顶层导出

```python
from pboot import (
    Pboot,
    Blueprint,
    APIRouter,
    current_app,
    g,
    request,
    session,
    render_template,
    render_template_string,
    stream_template,
    jsonify,
    make_response,
    redirect,
    abort,
    url_for,
    flash,
    get_flashed_messages,
    send_file,
    send_from_directory,
    has_app_context,
    has_request_context,
    after_this_request,
    copy_current_request_context,
    Depends,
    HTTPException,
    BackgroundTasks,
    UploadFile,
    Body,
    Cookie,
    File,
    Form,
    Header,
    Path,
    Query,
    Security,
    Request,
    Response,
    View,
    MethodView,
    Jinja2Templates,
    EventSourceResponse,
    ServerSentEvent,
)
```

信号在 `pboot.web.signals` 下，类型别名在 `pboot.web.typing` 下。

## SSE 与 WebSocket

```python
from pboot import EventSourceResponse, ServerSentEvent, WebSocket


@app.get("/events", response_class=EventSourceResponse)
async def events():
    yield ServerSentEvent(data={"count": 3})


@app.websocket("/ws")
async def ws(websocket: WebSocket):
    await websocket.accept()
    await websocket.send_text("hello")
```

`ServerSentEvent` 支持 `data` / `event` / `id` / `retry` 四个字段，
`yield` 普通对象（dict、模型）也可以，会自动 JSON 序列化。
