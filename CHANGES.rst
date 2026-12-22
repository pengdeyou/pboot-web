Version 7.2.5
-------------

-   **修 ASGI 下流式响应把事件循环饿死（线上整站卡死）**：``_buffer_body()`` 换给
    下游的 ``replay()`` 原来**每次都立刻返回**一条 ``http.request``。``StreamingResponse``
    / ``FileResponse`` 在 ``spec_version < 2.4`` 时会起一个 ``listen_for_disconnect``
    协程循环等 ``http.disconnect``；拿到这种"永远立刻返回"的通道后它一轮轮空转，
    ``await`` 不让出事件循环，把 worker 占在 100% CPU 上——同进程其它请求（包括
    ``/docs``）全部超时。现在 ``replay()`` **只交付一次**整份请求体，之后的调用转发给
    真正的 ``receive``，等 disconnect 的协程能正常阻塞。再读请求体走
    ``scope["pboot_buffered_body"]``（配合 pboot-kernel 4.2.1 的 ``Request.stream()``）。
    受影响的只有"有请求体的流式/文件响应"（SSE、``StreamingResponse``、
    ``FileResponse`` + POST），uvicorn 一类 ASGI 服务器上必现；pboot 自带的 RSGI 走
    spec 2.4 快路径，不受影响。
-   新增 ``tests/test_stream_with_body.py``：4 个回归用例（流式响应 + POST 体、SSE +
    POST 体、流式视图内再读 body、流式请求之后同进程仍可服务），用守护线程兜住"卡死就
    挂住测试"的情况。

Version 7.2.4
-------------

-   **修 ASGI 快路径的读取位置**：``fast_response`` 捷径改读 scope 顶层键
    ``scope["pboot.fast_response"]``（pboot.server 7.0.6 起挂在这里），读不到时再回退
    到 ``scope["extensions"]`` 里的同名字段、且要求它是 callable。旧版服务器把 bound
    method 塞进 ``extensions``，违反 ASGI「extensions 只放可序列化能力声明」的约定，
    任何 dump scope 的应用（调试中间件、测试 app）都会因此 500。

Version 7.2.3
-------------

-   清掉服务器运行时的上游名字残留：``pboot.web.rsgi.serve()`` 不再 ``from granian``
    （那个包已经不存在，调用必然抛错），改为按 ``pboot.server.Pboot`` →
    ``pboot_server.Pboot`` 解析后端；模块文档里 "Granian's RSGI interface"
    改成"pboot 服务器的原生接口"，示例命令改回 ``pboot app:app``。
-   顺带修 ``tests/test_telemetry_providers.py`` 末尾缺换行。

Version 7.2.2
-------------

-   **修遥测的「已配置」误判**：``telemetry._api._unconfigured()`` 原来用「模块路径 +
    类名」的写死白名单认 deferred provider，而 opentelemetry-api 1.46 把
    ``ProxyLoggerProvider`` 从 ``opentelemetry._logs._internal`` 搬到了
    ``opentelemetry.logs._internal``，白名单没跟上，于是判成「用户配了日志 provider」，
    ``NativeTelemetry.enabled()`` 返回 True——**一个 provider/exporter 都没配的应用，
    每个请求照样跑完整遥测链路**（取 logger、新建 ``Logger``、contextvars attach/detach、
    包 send）。
-   代价实测（4 核 8G，单路由 ``GET /json``，``oha -z 5s -c 64``）：默认配置下 RSGI
    20,124 req/s → 修好后 59,800（×2.97），ASGI 29,697 → 68,319（×2.30）。
-   触发条件很隐蔽：``opentelemetry-api`` 是 fastapi 0.165 的基础依赖，同一 venv 里装了
    fastapi，pboot 应用的遥测就会被默认打开；纯 pboot 环境不会踩到。
-   改法：按「类名 + 包根（``opentelemetry``）」判定，随 otel 搬家不失效；厂商代理
   （``acme.otel.ProxyLoggerProvider``）与 SDK 实现不会被误判。新增
   ``tests/test_telemetry_providers.py``（8 条，覆盖新旧路径与反例）。

Version 7.2.0
-------------

-   **新增 WSGI 模式**：``pboot.web.wsgi.WSGIAdapter`` / ``wsgi_app(app)`` 把 pboot 应用
    包成 PEP 3333 可调用对象，gunicorn 的 sync worker、waitress、mod_wsgi 都能加载；
    ``app.wsgi_app`` 直接拿到同一个适配器。``pboot-web run --interface wsgi`` 之前只是
    文档里写了、argparse 的 choices 里没有，现在真的能用。
-   适配器按线程复用事件循环，并加了一条「就绪回调直跑」的快路径：处理器不用等 I/O 时
    不进 ``run_until_complete()`` 的 select。单请求开销从 200µs 降到 65µs（ASGI 直调
    13µs）；端到端 8 worker 3359 req/s，同配置纯 WSGI 空壳是 3449 req/s。
-   行为按 PEP 3333 钉住：响应整体缓冲后补 ``Content-Length``、HEAD 保留头清空 body、
    204/304 去掉 ``Content-Length``、逐跳头丢掉、``receive()`` 在请求体读完后挂起等
    disconnect（不制造假断开）。
-   文档：``docs/deployment.md`` 新增「WSGI 服务器」一节（用法、实测数字、拿不到的
    能力清单），``docs/cli.md`` 补 ``--interface wsgi`` 的真实行为，``docs/reference.md``
    与 ``docs/migration-from-flask.md`` 里「WSGI 已不适用」的说法改掉。
-   新增 ``tests/test_wsgi_adapter.py``（15 条）：状态/头/请求体、HEAD、204、流式缓冲、
    逐跳头、异常与 debug 页、真等 I/O、线程循环复用，以及挂在 ``wsgiref`` 上 4 个线程
    并发请求。

Version 7.1.5
-------------

-   7.1.4 里新增的两个文件（``docs/migration-from-jinja2.md``、
    ``tests/test_template_migration.py``）少了结尾换行，``end-of-file-fixer`` 在 CI 上
    报红。补上。

Version 7.1.4
-------------

-   **补上 ``docs/migration-from-jinja2.md``**：模板引擎换 ``pboot.view`` 的迁移说明。
    import 对照表（含 ``"jinja2.ext.i18n"`` 这类字符串扩展名）、``Markup`` 改从
    ``pboot.view.markup`` 拿（``markupsafe.Markup`` 靠 ``__html__`` 协议仍能混用，
    但 ``isinstance`` 判断要改）、模板文件与过滤器集合一致、字节码缓存前缀
    ``__jinja2_`` → ``__view_``、应用里必须 ``flask_context=True``、流式模板按路由风格
    的两种行为、冷导入 120 ms vs 139 ms。
-   **修 ``docs/templates.md`` 的 ``Jinja2Templates`` 示例**：``TemplateResponse`` 要
    ``(request, name, context)``，原来那个 ``("items.html", {"request": ...})`` 写法实测
    抛 ``TypeError: unhashable type: 'dict'``。
-   新增 ``tests/test_template_migration.py``（6 条）钉住文档里的行为：导出名字齐全、
    ``Markup`` 在 ``pboot.view.markup``、缓存文件名前缀、无上下文时先报上下文、
    流式模板在两种路由风格下的结果、``TemplateResponse`` 的老签名会失败。

Version 7.1.3
-------------

-   **补上 ``docs/upgrade-to-pbatis.md``**：数据库层的升级配置。三件必做的事——
    应用要开 ``flask_context=True``（``Pbatis`` 用 ``teardown_appcontext`` 清会话，
    不开在 ``init_app`` 当场 ``RuntimeError``）、配置键 ``SQLALCHEMY_*`` 换成
    ``PBATIS_*``（没有兼容回退，旧键被静默忽略后报「Either ... must be set」）、
    快通道方法要装 ``pboot-pbatis[fast]``。另含全键表与默认值、binds 分库、引擎选项
    优先级、SQLite 相对路径与 ``:memory:`` 两个坑、``PBATIS_ARROW`` 三态、生效时机
    与版本要求表。
-   ``docs/migration-from-flask.md`` 里顺手指到上面这份；``docs/index.md`` 与
    ``mkdocs.yml`` 各加一条。

Version 7.1.2
-------------

-   ``tools/flask2pboot.py``：``REQUEST_METHOD_REWRITES`` 里的
    ``"get_json(silent=True)"`` 永远匹配不上（键必须是纯方法名），删掉；改为在
    ``visit_Call`` 里对 ``silent`` 关键字单独提示——``silent`` 的「解析失败返回
    None」在 Pboot 没有对应项，请求体不合法时会抛异常，需要自己 try。
    配套加了一条测试（``test_get_json_silent_is_reported``）。

Version 7.1.1
-------------

-   **补上两份迁移文档**：``docs/migration-from-flask.md`` 与
    ``docs/migration-from-fastapi.md``。前者按「先跑 ``tools/flask2pboot.py`` →
    开 ``flask_context`` → 请求体加 ``await`` → 删 Werkzeug 专有 API → 换部署」的顺序
    讲，附不兼容 API 对照表与检查清单；后者列了 import 映射、``pboot.validator``
    与 pydantic 的边界（外部模型会报 ``ForeignModelError``，不会静默降级）、
    以及五处字节级行为差异。README 里指向两个不存在的升级说明的链接一并修掉。
-   **把文档里的差异钉成测试**：``tests/test_migration_docs.py`` 锁住六条——
    FastAPI 风格 JSON 无结尾换行、Flask 风格多一个换行、``redirect`` 默认 302、
    未匹配的 404 是 JSON 而 Flask 风格 ``abort`` 是 HTML、``static/`` 自动挂载优先于
    同前缀的 ``mount()``、同步生成器直接返回即分块。
-   顺手去掉 ``docs/index.md`` 里重复的「本地阅读」段与 ``docs/reference.md`` 里
    重复的「文件与下载」段。
-   ``tools/flask2pboot.py`` 清掉一条永远匹配不上的规则（``"get_json(silent=True)"``
    这个键根本不是方法名），并给 ``get_json(silent=True)`` 单独加一条手工提示：
    ``silent`` 的「解析失败返回 None」在 Pboot 里没有对应项，请求体不合法时会抛异常。

Version 7.1.0
-------------

-   **视图返回同步生成器就能分块发**。``make_response`` 新增一条分支：碰到同步
    可迭代（生成器、惰性序列）就转成分块响应；元组 ``(body, status)``、列表与字典
    的原有语义不变，不会被当成可迭代吞掉。
-   转换不用 kernel 的 ``iterate_in_threadpool``：那条路在普通同步视图里没问题，
    放进**流式响应**里会让整个响应卡死（第一块之后再无下文）。改成 ``asyncio``
    的 ``to_thread`` 一块取一次 ``next()``，行为确定。
-   收尾一定关掉底层迭代器：客户端断开时框架在 ``send()`` 上抛 ``ClientDisconnect``，
    异常穿出去时 ``async for`` 里的生成器既不会自然结束、也不会被自动 ``aclose()``，
    底层那条查询就会一直挂在数据库上。新增的流式响应类在 ``finally`` 里补了这一下。

Version 7.0.5
-------------

-   New ``arrow_bytes_response(body)``: hand it an Arrow IPC stream and it emits
    the bytes unchanged with ``content-type: application/vnd.apache.arrow.stream``.
    Same fixed-header trick as ``json_bytes_response``, so no
    ``MutableHeaders`` rebuild per request. Pair it with
    ``pbatis.core.query_arrow()`` and the browser reads it back with
    ``tableFromIPC(await res.arrayBuffer())`` — the JSON encode/decode step drops
    out of the picture entirely.

Version 7.0.4
-------------

-   ``opentelemetry._logs`` is gone from the import path: 1.46 renamed it to
    ``opentelemetry.logs`` and the old module warns on import, which under
    ``filterwarnings = error`` broke collection of the telemetry tests on every
    CI job. ``telemetry/_otel_logs.py`` prefers the new module and falls back to
    the old one with the warning suppressed, so 1.44–1.46 all work.

Version 7.0.3
-------------

-   ``mypy`` is clean again (was 31 errors in 6 files), so the ``Type check``
    step in CI passes for the first time:

    -   ``pboot.web.templating`` is a lazy facade; under ``TYPE_CHECKING`` it now
        forwards the real classes from ``pboot.web._internal.jinja`` so mypy stops
        reading ``Environment`` as an untyped variable.
    -   ``flask_compat`` annotates the hook cache, imports ``wrap_app_with_body_limit``
        from its defining module, and types the route wrapper against the kernel
        ``Request`` so the override stays compatible with ``APIRoute``.
    -   ``pboot-cli`` 2.0.2 ships ``py.typed`` and ``pboot-typing`` 2.0.1 turns
        ``Self`` / ``Never`` into real aliases; both floors are bumped here.

-   ``tools/check_flask_api.py`` resolves submodules as ``pboot.web.X`` and probes
    lazy names with ``getattr``; it no longer reports a screenful of false
    differences. ``pboot.web.sessions`` re-exports ``BadSignature`` and
    ``URLSafeTimedSerializer``, ``pboot.web.templating`` re-exports ``Template``,
    ``TemplateNotFound``, ``BaseLoader``, ``BaseEnvironment`` and the two render
    signals, matching Flask.

-   ``[rsgi]`` extra asks for ``pboot>=7.0.2``: 7.0.1 published no Windows wheel,
    so ``pip install pboot[rsgi]`` on Windows fell back to the sdist and tried to
    compile the unix-only server code.

-   ``pre-commit`` is green: ruff/isort fixes, ``codespell`` learns ``convertor``
    (a routing identifier, not prose), and the benchmark scripts stop tripping
    ``E402``.

Version 7.0.2
-------------

-   ``[rsgi]`` extra now asks for ``pboot>=7.0.1``: the 7.0.0 upload still
    carried the pre-fork ``pboot.server`` module layout, so its ``pboot``
    command could not start the RSGI server.

Version 7.0.1
-------------

-   Dependency floors follow the first releases that actually ship the ``pboot``
    layout: ``pboot-aio>=5.0.1``, ``pboot-cli>=2.0.1``, ``pboot-validator>=3.0.2``
    (which in turn needs ``pboot-validator-core>=3.0.1``). The 5.0.0 / 2.0.0 /
    3.0.0 uploads still installed into ``pboot_web.`` and could not be imported.

Version 7.0.0
-------------

-   Distribution ``pboot-web``, import package ``pboot``: ``from pboot import
    Pboot``. The console script is ``pboot-web run``; the ``pboot`` name on PyPI
    belongs to the server package, so the two install side by side.

-   RSGI is a first-class interface alongside ASGI: ``Pboot`` implements the
    native ``__rsgi__`` entry point, and the request/response objects expose
    byte-level accessors that skip the str<->bytes round trip when the server
    offers them.

-   The stack is entirely in-house: ``pboot-kernel`` 4.0, ``pboot-typing`` 2.0,
    ``pboot-view`` 5.0, ``pboot-validator`` 3.0, ``pboot-aio`` 5.0 and
    ``pboot-cli`` 2.0.

-   ``json_bytes_response()``: turn an already-serialized JSON ``bytes`` body
    into a response without re-encoding it. The result is the same
    ``_FastJSONResponse`` the router's JSON shortcut uses, so on RSGI it still
    goes out through the single ``response_json`` FFI call. Meant for native
    fast paths (``pbatis.core``) that produce JSON bytes in Rust.

-   Test suite: 427 passed, 3 skipped on Python 3.13.

_This changelog starts at the current major release; earlier numbering is retired._
