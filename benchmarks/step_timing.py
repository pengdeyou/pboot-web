"""Monkey-patch timing of individual steps inside the request path (no profiler)."""

from __future__ import annotations

import asyncio
import importlib.util
import time
from collections import defaultdict
from pathlib import Path

here = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("asgi_bench", here / "asgi_bench.py")
bench = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bench)

from pboot.web._internal import flask_compat  # noqa: E402

stats: dict[str, list[int]] = defaultdict(list)


class Timer:
    __slots__ = ("name", "t0")

    def __init__(self, name: str) -> None:
        self.name = name

    def __enter__(self):
        self.t0 = time.perf_counter()
        return self

    def __exit__(self, *exc):
        stats[self.name].append(time.perf_counter() - self.t0)


orig_buffer = flask_compat._buffer_body
orig_request_init = flask_compat.PbootRequest.__init__
orig_ctx_init = flask_compat.AppContext.__init__
orig_push = flask_compat.AppContext.push
orig_teardown = flask_compat.AppContext.run_teardown


async def timed_buffer(receive, scope):
    t0 = time.perf_counter()
    out = await orig_buffer(receive, scope)
    stats["buffer_body"].append(time.perf_counter() - t0)
    return out


def timed_request_init(self, *a, **kw):
    t0 = time.perf_counter()
    orig_request_init(self, *a, **kw)
    stats["PbootRequest.init"].append(time.perf_counter() - t0)


def timed_ctx_init(self, *a, **kw):
    t0 = time.perf_counter()
    orig_ctx_init(self, *a, **kw)
    stats["AppContext.init"].append(time.perf_counter() - t0)


def timed_push(self, *a, **kw):
    t0 = time.perf_counter()
    out = orig_push(self, *a, **kw)
    stats["ctx.push"].append(time.perf_counter() - t0)
    return out


async def timed_teardown(self, *a, **kw):
    t0 = time.perf_counter()
    out = await orig_teardown(self, *a, **kw)
    stats["run_teardown"].append(time.perf_counter() - t0)
    return out


flask_compat._buffer_body = timed_buffer
flask_compat.PbootRequest.__init__ = timed_request_init
flask_compat.AppContext.__init__ = timed_ctx_init
flask_compat.AppContext.push = timed_push
flask_compat.AppContext.run_teardown = timed_teardown


def report(total_us: float, n: int) -> None:
    print(f"{'step':22s} {'us/req':>9s}  {'share':>7s}")
    print("-" * 42)
    acc = 0.0
    for name, xs in stats.items():
        if not xs:
            continue
        avg = sum(xs) / len(xs) * 1e6
        acc += avg
        print(f"{name:22s} {avg:9.2f}  {avg / total_us * 100:6.1f}%")
    print("-" * 42)
    print(f"{'sum of steps':22s} {acc:9.2f}  {acc / total_us * 100:6.1f}%")
    print(f"{'full request':22s} {total_us:9.2f}")


async def main() -> None:
    await bench.lifespan_up()
    scope = bench.make_scope("GET", "/json-async")
    for _ in range(200):
        await bench.call(scope, b"")

    stats.clear()
    n = 2000
    t0 = time.perf_counter()
    for _ in range(n):
        await bench.call(scope, b"")
    total = (time.perf_counter() - t0) / n * 1e6
    report(total, n)


asyncio.run(main())
