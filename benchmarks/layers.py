"""Measure each layer of a request so the optimisations can be aimed."""

from __future__ import annotations

import asyncio
import importlib.util
import time
from pathlib import Path

here = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("asgi_bench", here / "asgi_bench.py")
bench = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bench)


async def run(name, fn, n=2000):
    for _ in range(300):
        await fn()
    samples = []
    for _ in range(5):
        t0 = time.perf_counter()
        for _ in range(n):
            await fn()
        samples.append((time.perf_counter() - t0) / n)
    best = min(samples)
    print(f"{name:<38} {best * 1e6:7.2f} us/op")
    return best


async def main() -> None:
    await bench.lifespan_up()
    app = bench.app
    scope = bench.make_scope("GET", "/json-async")

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message):
        pass

    async def call_router():
        s = dict(scope)
        s["app"] = app
        await app.router.app(s, receive, send)

    async def call_stack():
        s = dict(scope)
        s["app"] = app
        await app.middleware_stack(s, receive, send)

    async def call_full():
        await app(dict(scope), receive, send)

    total = await run("full app(scope)", call_full)
    stack = await run("middleware_stack(scope)", call_stack)
    router = await run("router.app(scope)", call_router)
    print(f"{'context/middleware overhead':<38} {(stack - router) * 1e6:7.2f} us/op")
    print(f"{'outer __call__ overhead':<38} {(total - stack) * 1e6:7.2f} us/op")


asyncio.run(main())
