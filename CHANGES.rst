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
