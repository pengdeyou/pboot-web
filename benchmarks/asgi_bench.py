"""ASGI-level throughput baseline for pboot.

Calls the application directly with a hand-built ASGI scope so the numbers
measure the framework, not a socket stack.
"""

from __future__ import annotations

import asyncio
import json
import statistics
import sys
import time
from typing import Any

from pboot.validator import BaseModel

from pboot import Pboot

app = Pboot(flask_context=True)


class Item(BaseModel):
    name: str
    qty: int


class User(BaseModel):
    uid: int
    name: str


@app.get("/json")
def json_ep():
    return {"ok": True, "n": 1, "items": [1, 2, 3], "nested": {"a": "b"}}


@app.get("/json-async")
async def json_async_ep():
    return {"ok": True, "n": 1, "items": [1, 2, 3], "nested": {"a": "b"}}


@app.get("/users/<int:uid>")
def user_ep(uid: int):
    return {"uid": uid}


@app.post("/items")
def create_item(item: Item):
    return {"name": item.name, "qty": item.qty}


@app.get("/model")
def model_ep():
    return User(uid=7, name="x")


def make_scope(method: str, path: str, body: bytes = b"") -> dict[str, Any]:
    return {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": "1.1",
        "method": method,
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "root_path": "",
        "query_string": b"",
        "headers": [
            (b"host", b"bench"),
            (b"content-type", b"application/json"),
            (b"content-length", str(len(body)).encode()),
        ],
        "server": ("bench", 80),
        "client": ("127.0.0.1", 12345),
    }


async def call(scope: dict[str, Any], body: bytes) -> tuple[int, bytes]:
    state = {"status": 0, "body": b""}
    sent = False

    async def receive():
        nonlocal sent
        if sent:
            return {"type": "http.disconnect"}
        sent = True
        return {"type": "http.request", "body": body, "more_body": False}

    async def send(message):
        if message["type"] == "http.response.start":
            state["status"] = message["status"]
        elif message["type"] == "http.response.body":
            state["body"] += message.get("body", b"")

    await app(scope, receive, send)
    return state["status"], state["body"]


async def bench(name: str, method: str, path: str, body: bytes, n: int) -> None:
    scope = make_scope(method, path, body)
    status, payload = await call(scope, body)
    if status != 200:
        raise SystemExit(f"{name}: status {status} {payload[:200]!r}")
    for _ in range(200):
        await call(scope, body)
    samples = []
    for _ in range(5):
        t0 = time.perf_counter()
        for _ in range(n):
            await call(scope, body)
        samples.append((time.perf_counter() - t0) / n)
    best = min(samples)
    print(
        f"{name:<22} {best * 1e6:8.2f} us/op  {1 / best:>10,.0f} op/s  median {statistics.median(samples) * 1e6:8.2f}"
    )


async def lifespan_up() -> None:
    queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
    await queue.put({"type": "lifespan.startup"})

    async def receive():
        return await queue.get()

    async def send(message):
        if message["type"] == "lifespan.startup.failed":
            raise RuntimeError(message)
        await queue.put({"type": "lifespan.shutdown"})

    await app({"type": "lifespan", "asgi": {"version": "3.0"}}, receive, send)


async def main() -> None:
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 5000
    await lifespan_up()
    item = json.dumps({"name": "abc", "qty": 3}).encode()
    await bench("get plain json", "GET", "/json", b"", n)
    await bench("get json async", "GET", "/json-async", b"", n)
    await bench("get path param", "GET", "/users/123", b"", n)
    await bench("post body -> model", "POST", "/items", item, n)
    await bench("return model", "GET", "/model", b"", n)


asyncio.run(main())
