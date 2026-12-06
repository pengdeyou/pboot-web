"""CPU-time benchmark: process_time is immune to the machine being busy."""

import asyncio
import gc
import json
import sys
import time

from tools.bench_hot_path import make_scope
from pboot import Pboot


async def plain() -> dict:
    return {"message": "ok"}


async def item(item_id: int) -> dict:
    return {"id": item_id, "name": "widget"}


async def echo(payload: dict) -> dict:
    return payload


def build():
    app = Pboot()
    app.add_api_route("/json", plain, methods=["GET"])
    app.add_api_route("/items/{item_id}", item, methods=["GET"])
    app.add_api_route("/echo", echo, methods=["POST"])
    return app


async def recv():
    return {"type": "http.request", "body": b"", "more_body": False}


async def send(message):
    pass


async def cpu_of(target, factory, n=8000):
    for _ in range(500):
        await target(factory(), recv, send)
    gc.collect()
    gc.disable()
    start = time.process_time()
    for _ in range(n):
        await target(factory(), recv, send)
    value = (time.process_time() - start) / n * 1e6
    gc.enable()
    return value


async def main():
    app = build()
    body = json.dumps({"hello": "world"}).encode()
    cases = [
        ("GET /json", lambda: make_scope("/json")),
        ("GET /items/123", lambda: make_scope("/items/123")),
        ("POST /echo", lambda: make_scope("/echo", "POST", body)),
    ]
    for name, factory in cases:
        values = [await cpu_of(app, factory) for _ in range(3)]
        print(f"{name:18} " + "  ".join(f"{v:6.2f}" for v in values) + "  us CPU")


asyncio.run(main())