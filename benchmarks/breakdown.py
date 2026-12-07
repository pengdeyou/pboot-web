"""Break a single plain-JSON request down stage by stage."""

from __future__ import annotations

import asyncio
import importlib.util
import time
from pathlib import Path

import pboot.kernel.concurrency as kc

here = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("asgi_bench", here / "asgi_bench.py")
bench = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bench)

calls: list[tuple[str, float]] = []
real = kc.run_in_threadpool


async def counted(func, *args, **kwargs):
    name = getattr(func, "__qualname__", repr(func))
    t0 = time.perf_counter()
    try:
        return await real(func, *args, **kwargs)
    finally:
        calls.append((name, (time.perf_counter() - t0) * 1e6))


kc.run_in_threadpool = counted
# routing imported the name at import time, patch that binding too
import pboot.web.routing as routing  # noqa: E402

routing.run_in_threadpool = counted


async def main() -> None:
    await bench.lifespan_up()
    scope = bench.make_scope("GET", "/json")
    for _ in range(20):
        await bench.call(scope, b"")
    calls.clear()
    n = 300
    t0 = time.perf_counter()
    for _ in range(n):
        await bench.call(scope, b"")
    total = (time.perf_counter() - t0) / n * 1e6
    print(
        f"total {total:.1f} us/request, threadpool calls {len(calls) / n:.2f}/request"
    )
    agg: dict[str, list[float]] = {}
    for name, us in calls:
        agg.setdefault(name, []).append(us)
    for name, us in sorted(agg.items(), key=lambda kv: -sum(kv[1])):
        print(f"  {sum(us) / n:7.1f} us/req over {len(us)} calls  {name}")


asyncio.run(main())
