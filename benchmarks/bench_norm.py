"""Noise-normalised benchmark: measure a no-op ASGI app alongside pboot.

The sandbox's absolute timings swing by 40% between runs, so every number here
is reported as a multiple of the no-op app measured in the same process.
"""

from __future__ import annotations

import asyncio
import importlib.util
import time
from pathlib import Path

here = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("asgi_bench", here / "asgi_bench.py")
bench = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bench)

N = 2000
ROUNDS = 5


async def call_noop(scope) -> None:
    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(_):
        return None

    await noop(scope, receive, send)


async def noop(scope, receive, send):
    await send(
        {
            "type": "http.response.start",
            "status": 200,
            "headers": [(b"content-length", b"0")],
        }
    )
    await send({"type": "http.response.body", "body": b""})


async def timed(fn, scope) -> float:
    for _ in range(200):
        await fn(scope)
    samples = []
    for _ in range(ROUNDS):
        t0 = time.perf_counter()
        for _ in range(N):
            await fn(scope)
        samples.append((time.perf_counter() - t0) / N)
    return min(samples)


async def main() -> None:
    await bench.lifespan_up()
    scope = bench.make_scope("GET", "/json-async")

    n_op = await timed(call_noop, scope)
    n_pb = await timed(lambda s: bench.call(s, b""), scope)

    async def empty():
        return None

    t0 = time.perf_counter()
    for _ in range(200_000):
        empty()
    c = time.perf_counter() - t0
    await empty()

    print(f"no-op coroutine call   {c / 200_000 * 1e9:8.1f} ns")
    print(f"no-op ASGI app         {n_op * 1e6:8.2f} us/op")
    print(f"pboot GET /json-async  {n_pb * 1e6:8.2f} us/op")
    print(f"pboot / no-op          {n_pb / n_op:8.2f}x")


asyncio.run(main())
