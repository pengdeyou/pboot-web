"""In-process benchmark for the ASGI request hot path.

Drives the application callable directly (no socket, no server) so the numbers
describe framework overhead only. Each iteration hands the app a fresh copy of
the scope dict, which is what a real server does.

    python tools/bench_hot_path.py                 # default suites
    python tools/bench_hot_path.py -n 200000       # more iterations
    python tools/bench_hot_path.py --routes 200    # bigger route table
"""

from __future__ import annotations

import argparse
import asyncio
import gc
import json
import statistics
import sys
import time
from typing import Any

from pboot import Pboot

BODY = b'{"message":"ok","items":[1,2,3,4,5,6,7,8,9,10]}'


def build_app(routes: int) -> Pboot:
    app = Pboot()

    @app.get("/json")
    async def json_endpoint() -> Any:
        return {"message": "ok", "items": [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]}

    @app.get("/items/{item_id}")
    async def item_endpoint(item_id: int) -> Any:
        return {"item_id": item_id, "name": "widget"}

    @app.post("/echo")
    async def echo_endpoint(payload: dict) -> Any:  # noqa: ANN401
        return payload

    for index in range(routes):
        path = f"/gen/section{index}/resource"
        app.add_api_route(
            path,
            _make_handler(index),
            methods=["GET"],
            name=f"gen_{index}",
        )
    return app


def _make_handler(index: int):
    async def handler() -> Any:
        return {"index": index}

    handler.__name__ = f"gen_handler_{index}"
    return handler


def make_scope(path: str, method: str = "GET", body: bytes = b"") -> dict:
    headers = [
        (b"host", b"bench"),
        (b"user-agent", b"bench/1.0"),
        (b"accept", b"*/*"),
    ]
    if body:
        # 少了 content-type 会被当成 text/plain，JSON 接口直接走 422 错误路径，
        # 量到的就不是 body 解析的开销了。
        headers.append((b"content-type", b"application/json"))
        headers.append((b"content-length", str(len(body)).encode()))
    return {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": "1.1",
        "method": method,
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "query_string": b"",
        "root_path": "",
        "headers": headers,
        "client": ("127.0.0.1", 12345),
        "server": ("127.0.0.1", 8000),
    }


async def _drive(app: Any, base_scope: dict, iters: int, body: bytes) -> float:
    async def receive() -> dict:
        return {"type": "http.request", "body": body, "more_body": False}

    async def send(message: dict) -> None:
        return None

    # warm up
    for _ in range(min(2000, iters)):
        await app(dict(base_scope), receive, send)
    gc.collect()
    gc.disable()
    try:
        start = time.perf_counter()
        for _ in range(iters):
            await app(dict(base_scope), receive, send)
        elapsed = time.perf_counter() - start
    finally:
        gc.enable()
    return elapsed / iters * 1e6


def bench(name: str, app: Pboot, scope: dict, iters: int, body: bytes = b"") -> float:
    values = [asyncio.run(_drive(app, scope, iters, body)) for _ in range(3)]
    best = min(values)
    spread = statistics.pstdev(values)
    print(f"  {name:<28} {best:7.2f} µs/req   (±{spread:.2f})")
    return best


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("-n", "--iters", type=int, default=50000)
    parser.add_argument(
        "--routes", type=int, default=0, help="extra parameterless routes"
    )
    parser.add_argument(
        "--json", action="store_true", help="emit machine readable result"
    )
    args = parser.parse_args()

    app = build_app(args.routes)
    # force the middleware stack to be built before timing
    app.middleware_stack  # noqa: B018

    results = {}
    results["json"] = bench("GET /json", app, make_scope("/json"), args.iters)
    results["param"] = bench(
        "GET /items/{id}", app, make_scope("/items/42"), args.iters
    )
    results["echo"] = bench(
        "POST /echo (dict body)",
        app,
        make_scope("/echo", "POST", b'{"a":1,"b":[2,3]}'),
        args.iters,
        b'{"a":1,"b":[2,3]}',
    )
    if args.routes:
        last = f"/gen/section{args.routes - 1}/resource"
        results["tail_route"] = bench(f"GET {last}", app, make_scope(last), args.iters)
    results["404"] = bench("GET /missing", app, make_scope("/missing"), args.iters)

    if args.json:
        print(json.dumps(results))
    return 0


if __name__ == "__main__":
    sys.exit(main())
