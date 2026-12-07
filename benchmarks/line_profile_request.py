"""Line-level profile of one plain-JSON request through pboot."""

from __future__ import annotations

import asyncio
import importlib.util
from pathlib import Path

from line_profiler import LineProfiler

here = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("asgi_bench", here / "asgi_bench.py")
bench = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bench)

from pboot.web import routing  # noqa: E402
from pboot.web._internal import flask_compat  # noqa: E402
from pboot.web.middleware import errors, exceptions  # noqa: E402


async def main() -> None:
    await bench.lifespan_up()
    scope = bench.make_scope("GET", "/json-async")
    for _ in range(100):
        await bench.call(scope, b"")

    prof = LineProfiler()
    prof.add_function(flask_compat.PbootContextMiddleware.__call__)
    prof.add_function(
        errors.__dict__.get("ServerErrorTelemetryMiddleware", errors).__call__
        if hasattr(errors, "ServerErrorTelemetryMiddleware")
        else errors.__dict__[list(errors.__dict__)[0]].__call__
    )
    for name in ("ServerErrorTelemetryMiddleware", "ExceptionExitStackMiddleware"):
        cls = getattr(exceptions, name, None) or getattr(errors, name, None)
        if cls is not None:
            prof.add_function(cls.__call__)
    prof.add_function(routing.APIRoute.handle)

    prof.enable()
    for _ in range(500):
        await bench.call(scope, b"")
    prof.disable()

    prof.print_stats(sort=True)


asyncio.run(main())
