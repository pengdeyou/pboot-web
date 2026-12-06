Version 7.0.0
-------------

-   The distribution is now ``pboot-web`` and the import package is
    ``pboot``: ``from pboot import Pboot``. The console script follows
    (``pboot-web run``), and the ``pboot`` name on PyPI is now the server
    package , so ``pboot`` and ``pboot-web`` install side by
    side. Bump the sibling packages with this release: ``pboot-kernel`` 4.0,
    ``pboot-typing`` 2.0, ``pboot-view`` 5.0, ``pboot-validator`` 3.0,
    ``pboot-aio`` 5.0, ``pboot-cli`` 2.0.

-   RSGI is now a first-class interface: ``Pboot`` implements Granian's
    ``__rsgi__`` itself, so ``granian --interface rsgi app:app`` serves the
    application with no ASGI wrapper object in between. The request is built
    from the RSGI scope (``pboot.web.rsgi.build_scope``) and the response is a
    single ``proto.response_*`` call: ``response_bytes`` for a normal response,
    ``response_stream`` for streaming bodies, ``response_file`` through the
    ``http.response.pathsend`` extension, ``response_empty`` for bodies the
    server would drop anyway.
-   RSGI has no lifespan protocol, so startup and shutdown ride on Granian's
    ``__rsgi_init__`` / ``__rsgi_del__`` worker hooks. ``lifespan=`` and
    ``on_event`` run once per worker, before the worker accepts connections;
    telemetry is configured and flushed through the same path as ASGI.
-   ``pboot-web run`` now serves over RSGI on Granian by default, with
    ``--interface asgi`` to keep the ASGI path (Granian, or uvicorn when
    Granian is not installed), plus ``--runtime-threads`` and ``--access-log``.
    ``pboot-web[rsgi]`` installs Granian.
-   WebSockets keep working over RSGI by translating RSGI's message objects into
    the ASGI messages pboot-web expects. The ``websocket.http.response`` extension
    is not available in RSGI, so a handshake cannot be rejected with an HTTP
    response; ``close(code=...)`` is unaffected.

Version 6.5.0
-------------

-   ``pydantic-core`` is no longer a dependency of the whole stack. The Rust
    core is now the in-house ``pboot-validator-core`` (fork of pydantic-core
    2.50.5) imported as ``pboot.validator.core``; the three imports in
    ``pboot.web`` moved to the new path, and ``pboot-validator>=2.3.0`` is
    required so the old ``pydantic_core``-based release cannot be resolved
    alongside it.

Version 6.4.3
-------------

-   ``pboot-web --version`` reported the previous release. ``__version__`` was a
    literal that had to be bumped by hand next to ``pyproject.toml``, and 6.4.2
    missed it; it now reads the installed distribution metadata and only falls
    back to a literal for a source checkout.

Version 6.4.2
-------------

-   ``markupsafe`` is replaced by ``pboot.view.markup``: the dependency moves
    from ``pboot-view``'s own requirements to an in-house module, so the only
    third-party runtime dependency left in the whole stack is
    ``pydantic-core``. ``pboot.web.json.tag`` imports ``Markup`` from
    ``pboot.view.markup`` now.
-   ``pboot-view`` floor raised to ``4.1.0``, the first release that ships
    ``pboot.view.markup``.
-   ``docs/templates.md``, ``docs/upgrade-from-flask.md`` and
    ``tools/flask2pboot.py`` recommend ``pboot.view.markup`` instead of
    ``markupsafe`` for manual escaping.

Version 6.4.1
-------------

-   ``pboot-kernel`` floor raised to ``3.3.0``. 6.4.0 was uploaded with
    ``pboot-kernel>=3.2.0``, which would let pip resolve the AnyIO-based kernel
    next to ``pboot-aio>=4.16.1``; 3.3.0 is the first kernel release that
    imports ``pboot.aio``. No code changes.

Version 6.4.0
-------------

-   ``anyio`` is replaced by ``pboot-aio``: concurrency primitives now come from
    ``pboot.aio``, the in-house async I/O layer ``pboot-web`` and
    ``pboot-kernel`` depend on ``pboot-aio>=4.16.1``, so a plain ``pip install
    pboot-web`` no longer pulls upstream AnyIO.
-   ``click`` is replaced by ``pboot-cli``, the argparse rewrite of the CLI.
    ``pboot.cli`` is now the implementation and ``pboot.web.cli`` re-exports it
    for compatibility; ``pboot.cli.testing.CliRunner`` takes the place of
    ``click.testing.CliRunner``.

Version 6.3.0
-------------

-   ``itsdangerous`` is no longer a dependency; its signing primitives are now
    part of ``pboot-kernel`` and session cookies are signed without an extra
    distribution. The wire format is unchanged, so existing session cookies
    remain valid and ``SECRET_KEY_FALLBACKS`` rotation keeps working.
-   ``pboot-kernel`` is now required at ``>=3.2.0``. Installing pboot-web pulls in
    six distributions instead of seven.

Version 6.2.0
-------------

-   ``httpx2`` is no longer a dependency. The test client now runs on the small
    HTTP client that ships with ``pboot-kernel``, so installing pboot-web pulls in
    seven distributions instead of eight, and none of ``httpx2``'s own
    transitive tree (``httpcore2``, ``idna``, ``truststore``).
-   ``pboot-kernel`` is now required at ``>=3.1.0``, the release that dropped
    ``httpx``.

Version 6.1.4
-------------

-   ``create_model_field`` raised ``NameError: core`` instead of its intended
    message when a parameter annotation cannot be turned into a schema — a
    leftover from moving the package under ``pboot-web``. It raises
    ``PbootError`` again.

Version 6.1.3
-------------

-   Same guard as 6.1.2, but decided by ``find_spec("opentelemetry")``: the
    configuration cannot answer the question, because telemetry also switches
    on when an application registers a provider itself while every flag keeps
    its default.

Version 6.1.2
-------------

-   ``import pboot-web`` without the ``[otel]`` extra raised ``ModuleNotFoundError``
    on the first request: the telemetry middleware was consulted before the
    configuration was looked at, and importing it pulls opentelemetry. The
    request path and the lifespan handler now check the configuration first,
    so nothing from opentelemetry is imported unless ``telemetry=`` asks for
    it.

Version 6.1.1
-------------

-   6.1.0 asked for ``pboot-typing>=1.0.0``, but ``pboot.typing.annotated_types``
    only exists from 1.1.0. The pin is 1.1.0 now, so the dependency resolves to
    a package that actually imports.

Version 6.1.0
-------------

-   Fewer dependencies. ``typing-extensions``, ``typing-inspection``,
    ``annotated-doc`` and ``annotated-types`` now come from
    ``pboot-typing>=1.1.0``, which vendors them as ``pboot.typing``,
    ``pboot.typing.inspection``, ``pboot.typing.doc`` and
    ``pboot.typing.annotated_types``. ``python-multipart`` is gone: the kernel
    parses forms itself. ``blinker`` is gone: ``pboot.web._signals``
    implements the four operations the framework needs. Nothing in the public
    API moved.
-   ``opentelemetry-api`` is now the ``pboot-web[otel]`` extra. Only an application
    that configures ``telemetry=`` needs it, and ``import pboot-web`` no longer
    pays for it.
-   What is left: ``anyio``, ``click``, ``itsdangerous``, ``httpx2`` and
    ``pydantic-core`` (version-pinned, it is a Rust extension).

Version 6.0.0
-------------

-   One namespace. ``core``, ``kernel``, ``validator`` and ``view`` were four
    generic top-level names — three of them are already taken on PyPI — and any
    of them could be shadowed by a local variable of the same name. They now
    live under ``pboot-web``: ``pboot.web`` for the framework body,
    ``pboot.kernel``, ``pboot.validator`` and ``pboot.view`` for the three
    forks, each still shipped by its own distribution
    (``pboot-kernel>=2.0.0``, ``pboot-validator>=2.0.0``,
    ``pboot-view>=4.0.0``). The public import is unchanged from 4.x and is what
    it was before 5.0: ``from pboot-web import Pboot``. 5.0's ``from core import``
    was short lived and never shipped to anyone.

    Only the three forks are affected as separate distributions: their wheels
    ship ``pboot-web/<name>/**`` and deliberately not ``pboot-web/__init__.py``, which
    belongs to the ``pboot-web`` distribution, so installing or removing one cannot
    clobber the others. Inside this package every reference moved with the tree
    (``pboot.web._internal``, ``tools/flask2pboot.py``'s mapping table now
    emits ``from pboot-web import``), and the default ``import_name`` is ``pboot-web``
    again, so template and static lookup resolves from the same place it did
    before. ``pboot.__init__`` re-exports the public surface and forwards the
    two lazy groups (``cli``, the template helpers) to ``pboot.web``; it also
    extends ``__path__`` with ``pkgutil`` so a source checkout plus an installed
    ``pboot.kernel`` work together during development. 394 tests pass, the
    request body and parameter snapshots are byte identical, and both
    ``python -m pboot-web --help`` and ``python -m pboot.web --help`` run.

-   The ``pboot-web`` scope key, ``logging.getLogger("pboot-web")``, the OTel meter name,
    the console script ``pboot-web`` and the ``pboot.tiangolo.com`` documentation
    URLs are unchanged, as they were in 5.0.

-   Import path. The package itself is now ``core``: ``from pboot-web import Pboot``
    becomes ``from core import Pboot``, matching the one word import names the
    other three forks already use (``kernel``, ``validator``, ``view``). Only
    the module name moved. The distribution is still ``pboot-web``, the console
    script is still ``pboot-web`` (``pboot-web run``), the scope key is still
    ``pboot-web``, and ``logging.getLogger("pboot-web")`` is untouched, so a deployed
    app keeps its log names and its ``pip install pboot-web`` line. Inside the
    package the default ``import_name`` follows the module (it is what walks up
    from ``__main__`` to find templates and static files, and it would point at
    the wrong tree otherwise), and ``tools/flask2pboot.py`` now emits
    ``from core import`` so migrated projects import a package that exists.
    Application code has to change its imports — ``python -m core`` replaces
    ``python -m pboot-web`` too — and docs/ and the examples are updated; 394 tests
    pass, the request body and parameter snapshots are byte identical, and
    ``python -m core --help`` works.

-   Performance: trim the per-request hot path. Static routes are looked up
    through a table instead of a linear regex scan (which also skipped the
    four documentation routes), the native telemetry probe is cached while no
    provider is configured, blinker signals are only sent when something
    listens, the ``before_request``/``after_request`` hook chain is flattened
    at registration time, and routes without any parameter or dependency skip
    the dependency solver. Single-core ASGI cost drops from 28.5 to 19.6 µs
    per request, socket throughput on a 4 vCPU box goes from ~30.2k to
    ~37.8k req/s at the same CPU budget.

-   Performance, second pass. Parameterised routes are now indexed by their
    first path segment, so a request only tests the routes that can possibly
    match: with 205 parameterised routes one call drops from 131 to 32 µs and
    the cost stops growing with the size of the route table. Returning a plain
    ``dict`` from a FastAPI style route encodes straight to bytes
    (27.9 → 21.9 µs), parameter specifications are cached per model field, and
    the placeholder response of the dependency free fast path is a shared
    instance instead of a fresh ``Response`` per request. On a 4 vCPU box
    ``/json`` goes from 38.7k to 41.5k req/s and ``/items/{id}`` from 27.3k to
    30.7k at the same CPU budget. Response semantics are unchanged: declared
    status codes, ``allow_nan=False`` and the ``jsonable_encoder`` fallback
    for non native types behave exactly as before, and
    ``tests/test_routing_fastpath.py`` pins the routing precedence rules
    (registration order, mounts, leading parameters, 405 and slash redirects).

-   Performance, third pass. Routes that need no dependency solving, no body
    and no streaming response now get a dedicated handler compiled at
    registration time, so the 450 line generic handler (and the two request
    scoped ``AsyncExitStack`` objects it required) is not entered at all. It
    covers both plain routes and routes with a return annotation: the latter
    still validate and serialize through the response model, but with the
    serializer arguments bound once at registration. A route without
    parameters drops from 70 to 35 µs of CPU per request, and one annotated
    with ``-> dict`` from 57.5 to 39 µs. The JSON body is written by a
    pre-built C encoder instead of a fresh ``json.dumps`` call per response,
    and the fixed JSON response headers are written directly. The
    ``"METHOD /path"`` label used in error messages is now built only when an
    error is actually raised (it was also being written into the shared
    per-endpoint context on every request), and the parameter/dependency
    predicates are evaluated once at registration. The Flask context
    middleware no longer stores the ``PbootRequest`` in the ASGI scope (the
    reference cycle made every scope wait for the collector; Flask views read
    it from the app context instead), skips the ``appcontext`` signals when
    nothing listens, and no longer builds two empty teardown lists per
    request. Body detection reads the raw header list instead of decoding
    every header. Verified by ``tests/`` (354 tests) plus
    ``tools/bench_ab.py`` and ``tools/bench_cpu.py``; response bytes, status
    codes and hook order are unchanged.

-   Performance, fourth pass. The compiled handler now also covers routes with
    ``path``/``query`` parameters and routes that take a JSON body. Parameter
    extraction is precompiled at registration (field, alias and ``loc`` are
    resolved once instead of per request), so a route with one path parameter
    goes from 98 to 55 µs while keeping the exact 422 payloads — the state
    helpers ``_get_multidict_value()`` and ``_validate_value_with_model_field()``
    are still the ones used. JSON bodies are read through the bytes the context
    middleware already buffered (skipping a second ``Request.body()``, which
    builds an async generator), the content type is matched without building an
    ``email.message.Message``, and the parse feeds
    ``request_body_to_args()`` exactly as before; ``POST /echo`` drops from 136
    to 79 µs. Errors raised while parsing the body (400) and by validation
    (422, including ``json_invalid`` with the byte offset) are unchanged —
    ``/tmp``-verified byte for byte across 24 request shapes. ``make_scope()``
    in the benchmark tools now sends ``content-type`` as well, which previously
    made the ``POST`` target measure a 422 path instead of a parsed body.

-   New ``Pboot(flask_context=False)`` for applications that only use the
    Pboot / FastAPI style API. The Flask request context is what ``core.ctx``,
    ``g``, the ``request`` proxy, the request hooks and sessions are built on,
    and it costs about 15 µs of CPU per request; an application that does not
    need it can skip the middleware entirely. Registering a Flask-style route
    or a request hook on such an app raises ``RuntimeError`` instead of
    silently doing nothing. Measured on one core with the middleware off:
    ``/json`` 42.0 → 26.8 µs, ``-> dict`` 41.8 → 29.9 µs,
    ``/items/{id}`` 57.4 → 46.1 µs, ``POST /echo`` 74.3 → 67.8 µs. The default
    is unchanged. Reading the body no longer goes through
    ``Request.body()`` when the context middleware already buffered the bytes,
    and ``Request.stream()`` state is kept consistent either way.

-   Performance, fifth pass. Routes on the compiled handler no longer go
    through ``request_response()``'s exception wrapper on the happy path: the
    scope lookup and the two closures it builds per request are gone, and the
    handler is called from a single frame. Exceptions still reach
    ``wrap_app_handling_exceptions()`` — the handler is re-raised into it, so
    the handler lookup, the response it sends and the traceback cleanup are
    byte for byte the same, just only on the error path. Routes without
    parameters and without a body also stop paying for the two
    ``AsyncExitStack`` objects (the file stack still exists, nothing reads the
    two request stacks unless ``solve_dependencies()`` runs), ``_operation()``
    is skipped when no telemetry is attached instead of returning an empty
    context manager, the static route hit path writes its three scope keys
    directly, and ``AsyncExitStackMiddleware`` drops the ``__aenter__``
    round-trip while keeping ``__aexit__`` semantics. Single core, against the
    previous commit: ``/json`` 42.0 → 33.0 µs, ``-> dict`` 41.8 → 36.0 µs,
    ``/items/{id}`` 57.4 → 50.4 µs, ``POST /echo`` 74.3 → 66.8 µs; with
    ``flask_context=False``: 26.8 → 21.0, 29.9 → 24.5, 46.1 → 38.7,
    67.8 → 58.2 µs. ``tests/`` is 358 green and the 24 body shapes plus the 29
    parameter shapes still match the recorded baseline byte for byte.

-   Performance, sixth pass, aimed at ``POST``. Reading the content type no
    longer builds a ``Headers`` object per request — the handler scans the raw
    header list and matches the JSON media type on bytes, which is the same
    first-match rule ``Headers.__getitem__`` uses (the ``email.message``
    fallback for RFC comments is still there for the odd shapes). Routes with
    exactly one body field and no embedding decision now resolve that branch at
    registration and call ``_validate_value_with_model_field()`` directly, so
    ``request_body_to_args()`` is not entered at all; multi-field and embedded
    bodies keep using it unchanged. Single core: ``POST /echo`` 66.8 → 61.5 µs
    with the Flask context, 58.2 → 51.2 µs without it; ``/json``,
    ``-> dict`` and ``/items/{id}`` are unchanged. ``tests/`` is 358 green and
    the 24 body shapes plus the 29 parameter shapes still match the baseline
    byte for byte.

-   Performance, seventh pass, aimed at the miss path. A request that matches
    no route used to walk the entire route table twice: once in the trailing
    slash redirect probe, and again in ``_match_low_priority()`` looking for
    included routers. The redirect probe now narrows candidates by first path
    segment like the normal lookup does, and whether the application has any
    low priority route at all is cached next to the route index (invalidated by
    ``_mark_routes_changed()``), so a plain 404 skips that scan entirely. With
    200 routes a 404 goes from 44.7 to 34.0 µs and stops growing with the size
    of the route table (7 routes: 33.9 → 31.4 µs); the success path is
    unaffected (19.6 µs with 7 routes, 20.2 µs with 200).

-   Performance, eighth pass. ``ExceptionMiddleware`` now builds its ``Request``
    and the ``send`` tracking wrapper only when an exception is actually
    handled, instead of on every call: the normal path keeps one
    ``await self.app(...)`` and nothing else. Handler lookup order, status code
    handlers, thread-pool dispatch for synchronous handlers, the
    "response already started" error and traceback clearing are unchanged and
    pinned by ``tests/test_fast_exception_middleware.py``. A request to a plain
    route drops from 21.0 to 19.3 µs, ``/items/{id}`` from 37.4 to 34.6 µs and
    ``POST /echo`` from 50.7 to 45.3 µs (single core, ``flask_context=False``);
    with the Flask context enabled ``/json`` goes from 33.5 to 31.8 µs.

-   Performance, ninth pass. ``AsyncExitStackMiddleware`` no longer allocates an
    ``AsyncExitStack`` on every request: it leaves a ``None`` placeholder in the
    scope and the route handler builds the stack only when it has an uploaded
    file to close, so an ordinary request costs two dictionary operations
    instead of an allocation plus an always empty ``__aexit__`` call. The
    handler also no longer asserts on the scope entry, which the compiled fast
    path never read anyway. Files are still closed after the response body is
    sent, and also when the endpoint raises, pinned by
    ``tests/test_lazy_exit_stack.py``. Together with the previous item a plain
    route goes from 21.0 to 18.6 µs (``flask_context=False``; 33.5 → 29.0 µs
    with it), ``/items/{id}`` from 37.4 to 31.9 µs and ``POST /echo`` from 50.7
    to 44.9 µs.

-   Performance, tenth pass, aimed at the two per-request lookups that happened
    even on the fastest route. The Flask hook wrapper on every route resolved
    and flattened the ``before_request``/``after_request``/
    ``url_value_preprocessor`` lists at request time; it now first checks
    whether the application registered any hook at all (three dictionary
    truthiness tests) and skips the flattening entirely when none exist, which
    is the common case — hooks registered after the routes are built still take
    effect, the check simply runs per request. Route handlers also read their
    telemetry object from ``scope["core.telemetry"]`` instead of running an
    OpenTelemetry context lookup per request (that value is written to both
    places by the same middleware, so the object is identical). A plain route
    drops from 16.8 to 14.5 µs, ``-> dict`` from 20.1 to 17.6 µs,
    ``/items/{id}`` from 32.1 to 28.9 µs and ``POST /echo`` from 43.7 to
    43.1 µs with ``flask_context=False``; with the Flask context enabled
    ``/json`` goes from 28.5 to 26.0 µs and ``-> dict`` from 31.0 to 28.1 µs.
    ``tests/test_hot_path_reads.py`` pins both behaviours, including hooks
    registered after the routes.

-   Performance, eleventh pass. With ``flask_context=False`` the per-route hook
    wrapper now returns straight into the compiled handler: the mode cannot
    register ``before_request``/``after_request`` hooks, blueprints or
    ``after_this_request`` callbacks, and nothing reads the
    ``pboot_after_request`` marker because the middleware that consumes it is
    not installed either. ``/items/{id}`` goes from 31.9 to 29.3 µs and
    ``POST /echo`` from 43.1 to 42.5 µs on a single core; applications running
    with the Flask context enabled are unaffected.

-   Performance, twelfth pass. The compiled handler's JSON response has a fixed
    header set and no background task, so the ASGI app now writes the two
    ``http.response.*`` messages itself instead of going through
    ``Response.__call__`` (which recomputes the websocket prefix and re-checks
    the background on every call), and the response is built with positional
    arguments to skip unpacking the keyword dict. Both messages are byte for
    byte what ``JSONResponse`` produces, including the ``content-length`` a
    status without a body still carries, pinned by
    ``tests/test_inline_send.py``. A plain route goes from 14.5 to 13.8 µs,
    ``-> dict`` from 17.1 to 17.0 µs, ``/items/{id}`` from 28.9 to 28.0 µs and
    ``POST /echo`` from 42.0 to 40.8 µs with ``flask_context=False``; with the
    Flask context enabled ``/json`` goes from 26.0 to 24.8 µs.

-   ``flask_context`` now defaults to ``False``. The Flask request context is
    what ``core.ctx``, ``g``, the ``request`` proxy, the request hooks and the
    sessions are built on, and it costs about 11 µs of CPU per request; an
    application that only uses the Pboot / FastAPI style API should not pay for
    it by default. **This changes behaviour** for a project that relies on the
    Flask API without passing the flag: create the application with
    ``Pboot(flask_context=True)`` (``tools/flask2pboot.py`` now adds the flag to
    every ``Flask(...)``/``Pboot(...)`` call it rewrites, and the generated
    note says the flag can be dropped again once the Flask style API is gone).
    A Flask style route or a request hook registered on such an app raises
    ``RuntimeError`` instead of silently doing nothing. Same-machine,
    alternating A/B on one core: ``/json`` 20.4 → 8.8 µs, ``-> dict``
    25.4 → 13.2 µs, ``/items/{id}`` 37.5 → 23.2 µs, ``POST /echo`` 79.0 →
    68.8 µs, a plain 404 33.9 → 22.2 µs. ``tests/`` is 381 green after the
    flag was flipped everywhere it was implicitly relied on.

-   Performance, thirteenth pass. The middleware stack had four built-in
    layers, each of which only wrapped one ``send`` callable and one
    ``try``/``except``. The two adjacent outer layers (``ServerErrorMiddleware``
    and the telemetry recorder) are now a single
    ``ServerErrorTelemetryMiddleware``, and the two adjacent inner layers
    (``ExceptionMiddleware`` and ``AsyncExitStackMiddleware``) are a single
    ``ExceptionExitStackMiddleware``: two fewer coroutine frames, two fewer
    ``send`` wrappers and two fewer awaits per request. The layering they
    straddle is kept on purpose — an exception raised by a *user* middleware
    still reaches the 500 branch and not the exception handlers, which is what
    ``tests/test_core_middleware.py`` pins, together with the handler lookup,
    the thread-pool dispatch for synchronous handlers, the "response already
    started" error, the traceback cleanup and the file stack being closed after
    the response body was sent (also in ``tests/test_lazy_exit_stack.py``).
    Single core, alternating A/B at the same load: ``/json`` 11.2 → 9.6 µs,
    ``/items/{id}`` 26.8 → 24.8 µs. ``tests/`` is 389 green, and the 24 body
    shapes plus the 29 parameter shapes still match the recorded baseline byte
    for byte.

-   Performance, fourteenth pass. With ``flask_context=False`` the per-route
    compat wrapper had nothing left to do (eleventh pass made it return
    straight into the compiled handler), but it still cost one coroutine
    creation and one await per request. The route now keeps the unwrapped
    handler at registration and swaps its ASGI app for one built directly on
    it, so the wrapper is not entered at all; the swap happens when the route
    is registered and, for routes pulled in through ``include_router()``, on
    the first middleware stack build, and it is skipped for
    ``flask_context=True`` where the wrapper is what runs the Flask hooks.
    Single core: ``/json`` 9.9 → 9.3 µs, ``POST /echo`` 67.8 → 66.3 µs.
    ``tests/test_core_middleware.py`` pins both modes.

-   Performance, fifteenth pass, aimed at what was left of the request path
    once the framework's own layers were down to two. Spans used to be started
    through ``_operation()``, which looks the request up in the OpenTelemetry
    context on every call — even when the application has no telemetry at all,
    which was the case for most requests; the handler now reads
    ``scope["core.telemetry"]`` first and skips the lookup when it is empty
    (``_operation_for()``). The effective-route lookup that both ``matches()``
    and ``handle()`` run allocated an empty dict per call when no included
    router was in play. A static route hit no longer goes through
    ``handle()``, whose only remaining job there is a method check the index
    has already done, so that call is skipped too; the exception middleware
    publishes "response started" through the scope instead of wrapping
    ``send`` a second time, and the handler for routes with no parameter, no
    body and no response model is compiled as a straight line instead of
    branching on the same registration-time constants on every request.
    Single core, alternating A/B: ``/json`` 14.8 → 11.7 µs on the first four
    items, another 1.3 µs from the straight-line handler and 0.9 µs from the
    single ``send`` wrapper. ``tests/`` is 391 green, and the 24 body shapes
    plus the 29 parameter shapes still match the recorded baseline byte for
    byte.

-   Performance, sixteenth pass, on the parameterised routes. A route whose
    parameters are all path/query/header/cookie, with no body and no response
    model, now gets the same registration-time straight-line handler the
    parameterless routes already had, so it no longer enters the generic handler
    and its two request scoped ``AsyncExitStack`` objects (about 5 µs in a same
    process A/B). Everything the solver decided per request but that only
    depends on the signature moved to registration time: whether the annotation
    is a sequence, whether it is ``Json``, whether the parameter is required,
    ``validate_default``, and the default value itself — the default used to be
    reached through ``ModelField.default`` and ``FieldInfo.get_default`` on every
    call, and an immutable scalar default was deep-copied before use. An empty
    query string no longer builds a ``QueryParams`` (3.9 µs to parse nothing) but
    uses a shared empty instance, and ``field_annotation_is_sequence()``, a
    recursive ``get_origin`` walk whose answer the request cannot change, is
    memoised per annotation. The machine was at load 15–28 while this landed,
    which doubles even measured CPU time, so this pass is quoted by the work
    removed rather than by a wall clock figure: ``tests/`` is 391 green, the 24
    body shapes and the 29 parameter shapes still match the baseline byte for
    byte, and so does a 22 case differential of parameter edge cases (list
    parameters, empty values, aliases, ``Optional``, ``bool`` and ``float``
    defaults) against the previous implementation.

-   Performance, seventeenth pass, taking pydantic out of the path of the plain
    scalar parameters. ``field.validate()`` routes through a ``TypeAdapter`` and
    costs 1.8–2.1 µs CPU per parameter, of which the conversion itself is a
    fraction. A parameter whose annotation is exactly ``str``, ``int``,
    ``float``, ``bool`` (or ``Optional`` of one of them, having no constraints,
    description or validator) is now converted directly at request time: a
    length-and-digits check plus ``int()``, an identity for ``str``, a small
    table for ``bool``, ``float()`` for ``float``. Anything the direct path is
    not certain about — signs, whitespace, underscores, ``inf``/``nan``,
    non-ASCII digits, empty values — falls back to ``field.validate()``, so the
    accepted inputs *and* the error bodies are exactly what pydantic produced
    before. Per parameter, in a same process A/B: an ``int`` path parameter
    1.8 → 1.1 µs, ``Optional[str]`` 2.0 → 1.1 µs, ``bool`` 2.1 → 1.4 µs; the
    solver for one path parameter plus a defaulted query parameter goes from
    3.2 to 2.35 µs. ``FieldInfo.metadata`` is the guard that keeps constraints
    (``Annotated[int, Query(gt=0)]``, ``conint``, custom validators) on the
    pydantic path. Verified against ``request_params_to_args()``, the untouched
    generic implementation, on 710 input/style combinations — including invalid
    values whose error dicts must match key for key — with zero differences, on
    top of 391 green tests and byte identical body and parameter snapshots.

-   Performance, eighteenth pass, on route dispatch. Two things were computed
    and then thrown away on every request. ``_route_selected()`` was called with
    freshly built arguments — ``getattr(route, "path_format", None)``, an
    ``isinstance`` and a keyword dict, 0.58 µs — even when the application has
    no telemetry at all, in which case the function returns on its first line;
    the call is now guarded the way the static route branch already guarded it.
    ``Router.app`` computed ``get_route_path(scope)`` for the static route
    lookup and ``_candidate_routes()`` computed it again (0.23 µs a call); the
    value is passed down instead. Matching itself no longer goes through
    starlette's ``Route.matches`` when the caller already knows the two things
    that function exists to work out: ``APIRoute.matches_path()`` takes the path
    as an argument, skips the included-router context lookup, and skips the
    per-parameter ``convert()`` loop when every placeholder is a
    ``StringConvertor`` (whose ``convert`` is the identity). Each parameterised
    route match drops from 3.6–4.0 to 2.47 µs in a same process tight loop, so
    about 2 µs comes off every such request together with the two smaller
    items. Semantics are unchanged: 391 tests green, the body and parameter
    snapshots byte identical, and an 18 case routing differential — static and
    parameterised routes, a wrong path type, 405 with its ``Allow`` header,
    slash redirects, HEAD, OPTIONS, an included router prefix and an unknown
    path — matching the previous build line for line.

-   Performance, nineteenth pass, on start-up time. ``import pboot-web`` used to
    load four things nothing needs before the first request. ``openapi.models``
    builds forty pydantic models the moment it is imported (157 ms of the
    profile, plus ``email_validator`` for ``EmailStr``); only four cheap names
    in it — ``Example``, ``ParameterInType``, ``SecuritySchemeType`` and
    ``APIKeyIn`` — were actually imported eagerly, so those moved to a new
    ``core.openapi._types`` module, the security classes import the models
    inside ``__init__``, and ``OAuth2``'s ``flows`` default became ``None``
    instead of an ``OAuthFlowsModel()`` instance built at class creation.
    ``openapi.utils`` and ``openapi.docs`` are imported from ``Pboot.openapi()``
    and the documentation routes now. ``core.templating`` became a facade over
    ``core._internal.jinja`` so jinja2 (40 ms) is loaded on first use, with
    ``jinja_environment`` a lazy descriptor; ``jinja2`` is not in
    ``sys.modules`` after ``import pboot-web`` any more. ``telemetry._api`` keeps
    its OpenTelemetry annotations as strings and creates the context key on
    first use, ``NativeTelemetry`` is built on first request, and the CLI's
    ``click`` dependency is behind the package ``__getattr__``, as are
    ``itsdangerous`` (sessions) and the template helpers. Import of
    ``Pboot`` costs 794–895 ms before and 468–516 ms after in the same
    process A/B on a 16 core box under load 9–12 (four interleaved pairs of
    ten runs each, ``-41%`` to ``-42%``); what is left is pydantic 190 ms,
    starlette and its dependencies 90 ms, and Pboot's own 31k lines. Nothing
    is deferred that changes behaviour: 391 tests green, the body and
    parameter snapshots byte identical, and ``/openapi.json``, ``/docs``,
    ``/redoc``, every security scheme, the template helpers and
    ``python -m core --help`` all checked by hand.

-   Templates now run on ``pboot-view`` (``from view import``), pboot-web's own fork of Jinja2, instead of
    the third-party ``jinja2`` package. Jinja2 was the dependency pboot-web called
    through five entry points and could not move without upstream; the fork is
    Jinja2 3.1.6 with the import package renamed to ``view``, upstream's
    test suite carried over (909 tests, all passing) and nothing else touched,
    so the template language, the filters, the sandbox and the extensions are
    exactly what they were. ``Jinja2Templates`` used to be re-exported from
    ``starlette.templating``, which imports ``jinja2`` on import and therefore
    kept the dependency alive by itself; the class is ninety lines, so it is
    vendored in ``core._internal.jinja`` on top of ``pboot_view`` — same
    constructor (``directory=``/``env=``/``context_processors=``), same
    ``TemplateResponse`` signature, same ``url_for`` global, same
    ``http.response.debug`` extension point. Every import in the framework and
    in the test suite points at ``pboot_view``; ``jinja2`` is no longer in
    ``install_requires``, and the only place it survives in a development
    checkout is Flask itself, which the Flask parity tests import. Verified by
    blocking ``jinja2`` at the import machinery and running the suite: 377
    tests pass with the module unimportable (the 14 skipped are the two Flask
    parity files, which need Flask). Template imports are still lazy —
    ``pboot_view`` is not in ``sys.modules`` after ``import pboot-web``, and the
    import cost is unchanged at 490 ms.

-   Performance, twentieth pass, on the parts of a response that both the
    router and the error handlers were re-doing. ``-> Any`` is not a response
    model in any meaningful sense — ``TypeAdapter(Any)`` validates by identity
    and its ``dump_json`` output is byte for byte what the pre-built C encoder
    already produces — yet every route declared that way paid for pydantic's
    validation and Rust serializer on the way out. Such a field is now called
    transparent at registration time and encoded directly, falling back to the
    old pydantic path whenever the value is not JSON native (``datetime``,
    ``Decimal``, sets, ORM objects), so nothing observable changes. The default
    error handlers had the same problem from the other side: 404, 405 and 422
    built a stock ``JSONResponse``, which re-runs ``json.dumps`` and rebuilds
    the two static headers through ``init_headers``, for a body that is always
    one ``detail`` key; they now use the fast encoder and the header-shortcut
    response, and only fall back when the exception carries extra headers
    (405's ``Allow``). The exception middleware also stops asking ``inspect``
    whether each registered handler is a coroutine function on every request —
    the handler table is fixed when the middleware is built, so that answer is
    computed once. The encoder and the fast response moved to
    ``core._internal.json_fast`` so the error handlers can use them without
    importing the router. Interleaved A/B against the previous commit, same
    process, five alternating rounds of 40k requests each, min of the rounds:
    ``GET /json`` 23.44 → 19.38 µs, ``GET /items/{id}`` 43.71 → 37.50 µs,
    ``POST /echo`` 68.62 → 61.57 µs, ``GET /missing`` 48.78 → 27.53 µs. The
    byte level guarantees hold: 391 tests green, the body and parameter
    snapshots identical, and a new comparison over eighteen responses
    (``-> Any`` payloads including ``datetime``/``Decimal``/NaN/sets,
    ``response_model_include``/``exclude_none``, 204, 405 with ``Allow``,
    Flask style 404, 422 from query and body validation) is byte identical to
    the previous commit.

-   Dependencies. Starlette is no longer a dependency: the ASGI layer it used to
    provide now comes from ``pboot-kernel``, a the ASGI kernel whose
    import package is named ``kernel``. Every ``from starlette`` in the package
    and the test suite became ``from kernel``, and ``pyproject.toml`` asks for
    ``pboot-kernel>=1.10.0`` instead of ``starlette>=1.6.0``. Class names are
    unchanged — ``Starlette``, ``Request``, ``Response``, ``Route``,
    ``TestClient`` — so this is a rename, not an API change. Four
    ``scope`` keys keep their ``starlette.`` prefix on purpose
    (``starlette.exception_handlers`` and friends): that is a contract with
    third party ASGI middleware, not a self reference. Verified by running the
    suite with the upstream ``starlette`` package blocked in ``sys.meta_path``:
    391 tests still pass, and the request body and parameter snapshots stay
    byte identical.

-   Dependencies. Pydantic is no longer a dependency either: validation now comes
    from ``pboot-validator``, a the validation layer whose import package is
    named ``validator`` (``pboot-validator>=1.0.2``). ``Field``, ``BaseModel``, the validator
    decorators, JSON Schema generation and the error format are all upstream
    code — only the import path moved — and ``pyproject.toml`` asks for
    ``pboot-validator>=1.0.2`` instead of ``pydantic>=2.9.0``.

    This one has a migration cost the Starlette swap did not: application code
    that says ``from pydantic import BaseModel`` has to say
    ``from validator import BaseModel``, because a model built by the real
    pydantic is not recognised by this engine. That failure used to be silent
    and badly misleading — the model was classified as a scalar and promoted to
    a query parameter, so a ``POST`` with a perfectly good JSON body answered
    ``422 {"loc": ["query", "item"], "type": "missing"}``. It now raises
    ``ForeignModelError`` at route registration and names the fix.
    ``_compat/shared.py`` reads ``UPSTREAM_VERSION`` rather than ``VERSION`` for
    feature gates, since the fork's own version line is ``1.0.x`` and says
    nothing about the upstream feature set.

    Verified the same way as the Starlette swap: 394 tests pass, with both
    upstream ``starlette`` and ``pydantic`` blocked in ``sys.meta_path`` 391
    pass (the three that need the real pydantic to build a control-case model
    skip), and the request body and parameter snapshots stay byte identical.
    ``import pboot-web`` comes in at 248-320 ms.

-   Layout. The package now has one boundary instead of forty-three flat modules:
    the package root is the public surface, ``_internal/`` is everything else.
    Twelve modules that nothing outside Pboot imports moved there under clearer
    names — ``compat.py`` became ``_internal/flask_compat.py`` (it was one letter
    away from the unrelated ``_compat/`` pydantic shims), ``applications.py``
    became ``_internal/applications.py`` so ``app.py`` is the single module that
    defines the public ``Pboot``, ``_templating_impl.py`` became
    ``_internal/jinja.py``, and the Werkzeug stand-ins lost their underscores now
    that the package says it: ``_local`` → ``local``, ``_import`` → ``importer``,
    ``_datastructures`` → ``structures``. The 3.x ``sansio`` aliases moved with
    them. Every remaining root module is now a name somebody writes in their own
    code, either Flask's (``config``, ``globals``, ``blueprints``, ``sessions``,
    ``signals``, ``templating``, ``views``, ``wrappers``, ``helpers``,
    ``debughelpers``) or FastAPI/Starlette's (``routing``, ``responses``,
    ``requests``, ``datastructures``, ``websockets``, ``sse``, ``staticfiles``,
    ``testclient``, ``types``, ``typing``, ``concurrency``, ``background``,
    ``encoders``, ``exceptions``, ``params``, ``param_functions``); the rule and
    the old-to-new table live in ``docs/module-layout.md``. Import paths in the
    table are the only break, no behaviour changed: 391 tests green, the body and
    parameter snapshots byte identical, all 83 modules import cleanly, and
    ``import pboot-web`` still costs the same 468–527 ms measured after the previous
    pass.

Version 4.3.2
-------------

Released 2026-12-04

-   Fix a security relevant bug: the ``before_request`` and
    ``after_request`` hooks did not run for the FastAPI style routes of a
    blueprint, because the blueprint's router used the default route
    class. An application level hook (authentication, for example) was
    silently skipped on those routes. The blueprint's own hooks now run
    there as well.

Version 4.3.1
-------------

Released 2026-12-04

-   The test client's response object gains the Flask-style ``get_json()``,
    ``mimetype`` and ``is_json`` attributes, so code written against
    Flask's test client keeps working.

Version 4.3.0
-------------

Released 2026-12-04

-   Add an upgrade guide for Flask projects under
    ``docs/upgrade-from-flask.md``, with a migration checklist and a
    recipe for comparing the responses before and after the upgrade.

-   Add ``tests/test_flask_migration.py``. It migrates a realistic Flask
    application with ``tools/flask2pboot.py`` and asserts that the
    responses are byte for byte the same as the ones of the original
    Flask application.

-   ``python-multipart`` is now a required dependency, so form parsing
    and file uploads work out of the box, the same way they do in Flask.

-   Routes registered with the Flask style now answer with the HTML error
    page Flask uses, instead of a JSON body. Routes registered with the
    FastAPI style keep the JSON error body.

-   The JSON output of ``jsonify`` follows Flask exactly: a compact
    representation, an indented one in debug mode, and a trailing
    newline.

Version 4.2.1
-------------

Released 2026-12-04

-   Add an upgrade guide for FastAPI projects under
    ``docs/upgrade-from-fastapi.md``. It lists what stays the same, the
    five observable behaviour differences, and a migration checklist.

-   ``app.add_event_handler()`` is available again, the same way FastAPI
    exposes it.

-   ``template_folder=None`` and ``static_folder=None`` now disable the
    folder instead of falling back to the default, the same way Flask
    does it. The defaults are unchanged: ``templates`` and ``static``.

Version 4.2.0
-------------

Released 2026-12-03

-   The Flask compatibility is now verified against the real Flask.
    ``tools/check_flask_api.py`` compares the public API of Pboot with
    Flask, and ``tests/test_flask_parity.py`` runs the same application
    on both frameworks and compares the responses. Both run in CI.

-   ``redirect`` uses the status code 302 by default, the same way
    Flask does it. Pass ``code=303`` for the "see other" behaviour.

-   The JSON output uses compact separators and ends with a newline,
    the same way Flask's ``jsonify`` does it.

-   The ``Content-Disposition`` header of ``send_file`` follows the
    format Werkzeug uses.

-   The test client does not follow redirects by default, the same way
    Flask's test client does it. Pass ``follow_redirects=True`` to
    follow them.

-   ``core.globals`` gains ``request_ctx``, and ``core.templating``
    re-exports ``stream_with_context``.

-   The modules ``core.app``, ``core.cli``, ``core.logging`` and
    ``core.sansio`` are importable from the top level package.

Version 4.1.2
-------------

Released 2026-12-03

Security
~~~~~~~~

-   ``send_from_directory`` no longer allows a path to point outside of
    the given directory. A request for ``../../etc/passwd`` now results in
    a 404 error instead of serving the file.

-   The static folder of a blueprint is protected the same way, so a
    percent-encoded ``..`` in the URL cannot be used to read files
    outside of the folder.

-   ``send_file`` raises a 404 error for a missing file, the same way
    Flask does it, instead of failing with a 500 error.

-   The ``MAX_CONTENT_LENGTH`` setting is honoured and limits the size
    of a request body. The ``max_body_size`` argument of the application
    takes precedence over it.

Other changes
~~~~~~~~~~~~~

-   ``url_for`` supports the Flask-style ``_external``, ``_anchor``,
    ``_method`` and ``_scheme`` arguments.

-   The ``DEBUG`` setting is honoured, and ``app.debug`` and
    ``app.config["DEBUG"]`` stay in sync, the same way Flask does it.

-   Add a ``safe_join`` helper.

-   Add a security guide under ``docs/security.md``.

Version 4.1.1
-------------

Released 2026-12-03

-   A blueprint with a ``static_folder`` now serves its files, the same
    way Flask does: the files are available under
    ``{url_prefix}/{static_url_path}/<filename>`` and the endpoint is
    named ``{blueprint}.static``.

-   ``url_for("static", filename="...")`` now also works when the static
    folder is not mounted, for example when the directory does not exist
    yet.

Version 4.1.0
-------------

Released 2026-12-03

-   Add a full example application under ``examples/blog/``, showing
    blueprints, sessions, templates, static files, form uploads, SSE,
    WebSocket and a JSON API in one application. The example is covered
    by a test module, so it cannot rot.

-   Add ``tools/flask2pboot.py``, a migration tool that rewrites Flask
    applications to Pboot: imports, ``Flask`` to ``Pboot``, request body
    access and the ``async def`` conversion. The rewrite is based on AST
    positions, so comments and formatting are preserved. APIs without a
    Pboot equivalent are reported instead of being rewritten.

-   ``url_for("static", filename="style.css")`` now works like in Flask
    and returns ``/static/style.css``.

-   ``send_file`` now accepts a file-like object, which makes it
    possible to export data that is generated on the fly, and serves
    files inline by default instead of always as an attachment.

-   Uploaded files are closed at the end of the request, so temporary
    files are no longer leaked.

-   ``request.files()`` no longer raises a ``NameError``.

-   ``Pboot`` accepts the ``template_folder``, ``static_folder`` and
    ``static_url_path`` arguments, like Flask does.

-   ``app.register_blueprint()`` accepts a FastAPI-style ``APIRouter``.

-   The command line interface adds the current working directory to the
    module search path, so ``pboot-web --app app run`` finds ``app.py`` in
    the current directory.

-   ``EventSourceResponse`` and ``ServerSentEvent`` are exported from the
    top level package.

Version 4.0.5
-------------

Released 2026-12-03

-   The command line interface now forces UTF-8 output, so that commands
    with non-ASCII help text can be listed and run on Windows consoles,
    which default to a legacy code page.

Version 4.0.4
-------------

Released 2026-12-03

-   Complete the Flask 3.x compatible API surface. The application class
    gains ``default_config``, ``testing``, ``has_static_folder``,
    ``add_template_filter`` / ``add_template_test`` / ``add_template_global``,
    ``query``, ``request_context``, ``handle_exception``, ``log_exception``,
    ``should_ignore_error``, ``async_to_sync``, ``asgi_app``,
    ``get_send_file_max_age``, ``auto_find_instance_path``,
    ``request_class``, ``response_class``, ``jinja_environment``,
    ``jinja_options``, ``test_client_class`` and ``test_cli_runner_class``.

-   Complete the blueprint API surface with ``endpoint``,
    ``register_error_handler``, ``add_app_template_filter`` /
    ``add_app_template_test`` / ``add_app_template_global``, ``query``,
    ``make_setup_state``, ``has_static_folder``, ``get_send_file_max_age``,
    ``open_resource`` and ``send_static_file``.

-   ``after_request`` now also runs for responses that did not match a
    route, such as 404 responses, the same way Flask does.

-   The test client supports ``websocket_connect``.

-   Add a full documentation set under ``docs/``, and a test module that
    runs every documented example so the docs cannot drift from the code.

Version 4.0.3
-------------

Released 2026-12-02

-   The version reported in the OpenAPI schema now follows the package
    version instead of being hard coded.

-   Add a regression test for a route registration order that could return
    404 for the Flask style routes.

Version 4.0.2
-------------

Released 2026-12-02

-   Fix the endpoint names of the FastAPI style routes registered on a
    blueprint. They are now prefixed with the blueprint name, so that
    ``url_for("api.item")`` works the same way as for the Flask style
    routes.

Version 4.0.1
-------------

Released 2026-12-02

-   Fix ``Response.status`` raising ``AttributeError``. Starlette's response
    has no ``reason_phrase``, the standard HTTP reason phrase is used
    instead.

-   Fix ``Blueprint.url_defaults`` being shadowed by the instance attribute
    of the same name, which made calling it raise ``TypeError``.

-   Fix JSON serialization of ``datetime.date`` values, which raised
    ``AttributeError`` in ``http_date``.

-   Fix the default logging handler, which was given the error stream
    function instead of the stream itself, so every log record failed.

-   Fix ``pboot-web run --reload``, which required the ``--app`` value to be
    given as ``module:attribute``. A plain module name is resolved
    automatically now, and application factories are supported.

-   Add ``pboot-web --version``.

-   Type check the Pboot specific code with mypy in strict mode, and keep
    the public API of Pboot 3.x importable from ``core.app``,
    ``core.typing``, ``core.debughelpers`` and ``core.sansio``.

Version 4.0.0
-------------

Released 2026-12-02

-   The framework core is rebuilt on FastAPI, Starlette and Pydantic.
    The WSGI layer, Werkzeug dependency and Flask compatibility shim of
    Pboot 3.x are replaced by an ASGI stack.

-   The application class keeps the Flask style API, and adds the FastAPI
    features: type driven validation, dependency injection, automatic
    OpenAPI schema and interactive documentation.

-   Two routing styles can be mixed in one application. Paths that use the
    Flask syntax, such as ``/users/<int:user_id>``, are registered as
    Flask style routes. Paths that use the FastAPI syntax, such as
    ``/users/{user_id}``, are registered as API routes.

-   The request body is read asynchronously. ``await request.form()``,
    ``await request.json()`` and ``await request.values()`` replace the
    synchronous attributes of Pboot 3.x.

-   The development server is uvicorn. ``pboot-web run`` accepts ``--host``,
    ``--port``, ``--reload``, ``--workers`` and ``--root-path``.

-   The test client is backed by Starlette's ``TestClient`` and keeps the
    Flask style ``data``, ``status_code``, ``headers`` and ``json()``
    attributes.

-   Werkzeug is no longer a dependency. The few helpers that were used
    from it live in ``core._internal.structures`` now.
