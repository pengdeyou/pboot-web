"""Tiny load generator: N concurrent workers for D seconds against one URL."""

from __future__ import annotations

import asyncio
import sys
import time

import httpx


async def worker(
    client: httpx.AsyncClient, url: str, stop: float, counter: list[int]
) -> None:
    n = 0
    while time.perf_counter() < stop:
        r = await client.get(url)
        if r.status_code != 200:
            raise SystemExit(f"bad status {r.status_code}: {r.text[:200]}")
        n += 1
    counter.append(n)


async def main() -> None:
    url = sys.argv[1]
    concurrency = int(sys.argv[2]) if len(sys.argv) > 2 else 50
    duration = float(sys.argv[3]) if len(sys.argv) > 3 else 5.0
    limits = httpx.Limits(
        max_connections=concurrency, max_keepalive_connections=concurrency
    )
    async with httpx.AsyncClient(limits=limits, timeout=30) as client:
        await client.get(url)
        counter: list[int] = []
        stop = time.perf_counter() + duration
        t0 = time.perf_counter()
        await asyncio.gather(
            *(worker(client, url, stop, counter) for _ in range(concurrency))
        )
        elapsed = time.perf_counter() - t0
        total = sum(counter)
    print(
        f"{total / elapsed:,.0f} req/s  ({total} req in {elapsed:.2f}s, c={concurrency})"
    )


asyncio.run(main())
